import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from observability import log_event
from conversation.models import Language
from voice.config import VoiceProviderConfig, frontend_origins
from voice.models import (
    RetrievalStatus,
    SessionStatus,
    TranscriptPurpose,
    TranscriptRequest,
    VoiceReadinessResponse,
)
from voice.providers.assemblyai import AssemblyAIStreamingClient
from voice.providers.cartesia import CartesiaStreamingClient
from voice.providers.lifecycle import connect_provider_pair
from voice.session_manager import (
    GREETING,
    InvalidSessionStateError,
    SessionNotFoundError,
    VoiceSessionManager,
)


MAX_AUDIO_FRAME_BYTES = 32000
PLAYBACK_DRAIN_TIMEOUT_SECONDS = 15
PROVIDER_CLOSE_TIMEOUT_SECONDS = 2

AssemblyFactory = Callable[[VoiceProviderConfig], Any]
CartesiaFactory = Callable[[VoiceProviderConfig], Any]


@dataclass
class _ConnectionControl:
    stop: asyncio.Event
    done: asyncio.Event


class VoiceGateway:
    def __init__(
        self,
        session_manager: VoiceSessionManager,
        config_factory: Callable[[], VoiceProviderConfig] = VoiceProviderConfig.from_env,
        assembly_factory: AssemblyFactory = AssemblyAIStreamingClient,
        cartesia_factory: CartesiaFactory = CartesiaStreamingClient,
    ) -> None:
        self._session_manager = session_manager
        self._config_factory = config_factory
        self._assembly_factory = assembly_factory
        self._cartesia_factory = cartesia_factory
        self._connections: dict[str, _ConnectionControl] = {}
        self._connections_lock = asyncio.Lock()

    def readiness(self) -> VoiceReadinessResponse:
        config = self._config_factory()
        missing = config.missing_fields()
        return VoiceReadinessResponse(
            ready=not missing,
            missing=missing,
            assemblyai_model=config.assemblyai_model,
            cartesia_model=config.cartesia_model,
        )

    async def handle(self, websocket: WebSocket, session_id: str) -> None:
        config = self._config_factory()
        if not config.ready:
            await websocket.accept()
            await websocket.send_json(
                {
                    "type": "voice.error",
                    "code": "provider_configuration_missing",
                    "message": "Voice providers are not configured.",
                }
            )
            await websocket.close(code=1013)
            return

        origin = websocket.headers.get("origin")
        if origin not in frontend_origins():
            await websocket.accept()
            await websocket.close(code=1008, reason="Origin is not allowed")
            return

        try:
            snapshot = await self._session_manager.get_snapshot(session_id)
        except SessionNotFoundError:
            snapshot = None
        if not snapshot or snapshot.status != SessionStatus.CONNECTED:
            await websocket.accept()
            await websocket.close(code=1008, reason="Voice session is not active")
            return

        control = _ConnectionControl(stop=asyncio.Event(), done=asyncio.Event())
        async with self._connections_lock:
            if session_id in self._connections:
                await websocket.accept()
                await websocket.close(code=1008, reason="Voice socket already connected")
                return
            self._connections[session_id] = control

        assembly = self._assembly_factory(config)
        cartesia = self._cartesia_factory(config)
        send_lock = asyncio.Lock()
        accepted_at = perf_counter()
        websocket_open = False

        async def send_json(payload: dict) -> None:
            async with send_lock:
                await websocket.send_json(payload)

        async def send_audio(audio: bytes) -> None:
            async with send_lock:
                await websocket.send_bytes(audio)

        try:
            await websocket.accept()
            websocket_open = True
            await send_json({"type": "voice.connecting"})
            await connect_provider_pair(
                assembly.connect(Language.ENGLISH), cartesia.connect()
            )
            await send_json(
                {
                    "type": "voice.connected",
                    "input_sample_rate": config.input_sample_rate,
                    "output_sample_rate": config.output_sample_rate,
                    "max_call_seconds": config.max_call_seconds,
                }
            )

            await send_json({"type": "tts.started", "text": GREETING})
            first_audio = True
            context_id = f"greeting-{session_id}"
            async for chunk in cartesia.synthesize(GREETING, context_id):
                if first_audio:
                    first_audio = False
                    log_event(
                        "voice_greeting_first_audio",
                        session_id=session_id,
                        total_ms=round((perf_counter() - accepted_at) * 1000, 2),
                        provider_ms=chunk.first_audio_ms,
                    )
                await send_audio(chunk.audio)
            await send_json({"type": "tts.ended"})
            await asyncio.wait_for(
                self._wait_for_playback_drained(websocket, send_json),
                timeout=PLAYBACK_DRAIN_TIMEOUT_SECONDS,
            )
            await send_json({"type": "voice.listening"})

            tasks = {
                asyncio.create_task(
                    self._browser_to_assembly(websocket, assembly, send_json)
                ),
                asyncio.create_task(
                    self._assembly_to_session(
                        session_id, assembly, send_json
                    )
                ),
                asyncio.create_task(asyncio.sleep(config.max_call_seconds)),
                asyncio.create_task(control.stop.wait()),
            }
            done, pending = await asyncio.wait(
                tasks, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

            if any(
                task in done
                and not task.cancelled()
                and task.exception() is not None
                for task in done
            ):
                for task in done:
                    if not task.cancelled() and task.exception() is not None:
                        raise task.exception()
            if not control.stop.is_set() and websocket_open:
                await send_json({"type": "session.ended"})
        except WebSocketDisconnect:
            pass
        except asyncio.TimeoutError:
            if websocket_open:
                await self._safe_send_error(
                    websocket,
                    send_lock,
                    "playback_timeout",
                    "Greeting playback did not complete.",
                )
        except Exception as exc:
            log_event(
                "voice_gateway_failed",
                session_id=session_id,
                error_type=type(exc).__name__,
            )
            if websocket_open:
                await self._safe_send_error(
                    websocket,
                    send_lock,
                    "provider_error",
                    "The voice service became unavailable.",
                )
        finally:
            try:
                await asyncio.wait_for(
                    asyncio.gather(assembly.close(), cartesia.close()),
                    timeout=PROVIDER_CLOSE_TIMEOUT_SECONDS,
                )
            except Exception:
                pass
            try:
                current = await self._session_manager.get_snapshot(session_id)
                if current and current.status == SessionStatus.CONNECTED:
                    await self._session_manager.end_session(session_id)
            except (SessionNotFoundError, InvalidSessionStateError):
                pass
            if websocket_open:
                try:
                    await websocket.close(code=1000)
                except Exception:
                    pass
            async with self._connections_lock:
                self._connections.pop(session_id, None)
            control.done.set()

    async def shutdown(self) -> None:
        async with self._connections_lock:
            controls = list(self._connections.values())
            for control in controls:
                control.stop.set()
        if controls:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*(control.done.wait() for control in controls)),
                    timeout=3,
                )
            except asyncio.TimeoutError:
                pass

    async def _browser_to_assembly(
        self, websocket: WebSocket, assembly: Any, send_json: Callable
    ) -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            audio = message.get("bytes")
            if audio is not None:
                if not audio:
                    continue
                if len(audio) > MAX_AUDIO_FRAME_BYTES:
                    await websocket.close(code=1009, reason="Audio frame is too large")
                    return
                await assembly.send_audio(audio)
                continue

            text = message.get("text")
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                await websocket.close(code=1003, reason="Invalid control message")
                return
            message_type = payload.get("type")
            if message_type == "stop":
                return
            if message_type == "ping":
                await send_json({"type": "pong"})

    async def _assembly_to_session(
        self, session_id: str, assembly: Any, send_json: Callable
    ) -> None:
        async for event in assembly.receive_events():
            if event.type == "connected":
                await send_json({"type": "stt.connected"})
                continue
            if event.type == "terminated":
                return
            if event.type not in {"partial", "final"} or not event.text:
                continue

            snapshot = await self._session_manager.get_snapshot(session_id)
            if not snapshot or snapshot.status != SessionStatus.CONNECTED:
                return
            purpose = self._purpose_for_snapshot(snapshot)
            await self._session_manager.submit_transcript(
                session_id,
                TranscriptRequest(
                    text=event.text,
                    final=event.type == "final",
                    purpose=purpose,
                    turn_id=event.turn_id,
                ),
            )
            await send_json(
                {
                    "type": f"stt.{event.type}",
                    "turn_id": event.turn_id,
                    "text": event.text,
                }
            )

    @staticmethod
    def _purpose_for_snapshot(snapshot) -> TranscriptPurpose:
        if snapshot.retrieval_attempts == 0:
            return TranscriptPurpose.EMERGENCY
        if (
            snapshot.retrieval_attempts == 1
            and snapshot.retrieval_status == RetrievalStatus.WEAK
        ):
            return TranscriptPurpose.EMERGENCY_CLARIFICATION
        return TranscriptPurpose.OTHER

    @staticmethod
    async def _wait_for_playback_drained(
        websocket: WebSocket, send_json: Callable
    ) -> None:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                raise WebSocketDisconnect()
            if message.get("bytes") is not None:
                continue
            text = message.get("text")
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                await websocket.close(code=1003, reason="Invalid control message")
                raise WebSocketDisconnect()
            if payload.get("type") == "playback.drained":
                return
            if payload.get("type") == "ping":
                await send_json({"type": "pong"})
            if payload.get("type") == "stop":
                raise WebSocketDisconnect()

    @staticmethod
    async def _safe_send_error(
        websocket: WebSocket,
        send_lock: asyncio.Lock,
        code: str,
        message: str,
    ) -> None:
        try:
            async with send_lock:
                await websocket.send_json(
                    {"type": "voice.error", "code": code, "message": message}
                )
        except Exception:
            pass
