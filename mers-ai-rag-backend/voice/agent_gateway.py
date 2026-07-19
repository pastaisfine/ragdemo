import asyncio
import json
import struct
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect

from conversation.registry import ConversationNotFoundError, ConversationRegistry
from conversation.runtime_models import End, Listen, Speak
from conversation.templates import get_template
from observability import log_event
from voice.audio_cache import AudioCache, AudioCacheKey, is_immutable_cache_template
from voice.config import VoiceProviderConfig, frontend_origins
from voice.models import VoiceReadinessResponse
from voice.providers.assemblyai import AssemblyAIStreamingClient
from voice.providers.cartesia import CartesiaStreamingClient
from voice.providers.lifecycle import connect_provider_pair


MAX_AUDIO_FRAME_BYTES = 32000
AUDIO_FRAME_HEADER = struct.Struct("!4sII")
AUDIO_FRAME_MAGIC = b"MERS"
OUTBOUND_QUEUE_FRAMES = 64
TTS_GENERATION_TIMEOUT_SECONDS = 20
PLAYBACK_DRAIN_TIMEOUT_SECONDS = 15
PROVIDER_CLOSE_TIMEOUT_SECONDS = 3
CLEANUP_TIMEOUT_SECONDS = 3
WRITER_DELIVERY_TIMEOUT_SECONDS = 3

AssemblyFactory = Callable[[VoiceProviderConfig], Any]
CartesiaFactory = Callable[[VoiceProviderConfig], Any]


class _Phase(Enum):
    CONNECTING = "connecting"
    SPEAKING = "speaking"
    WAITING_FOR_DRAIN = "waiting_for_drain"
    LISTENING = "listening"
    PROCESSING = "processing"
    ENDED = "ended"


@dataclass
class _ConnectionControl:
    stop: asyncio.Event
    done: asyncio.Event


@dataclass
class _ConnectionState:
    phase: _Phase = _Phase.CONNECTING
    listening_epoch: int | None = None
    pending_playback_id: str | None = None
    last_audio_sequence: int = -1


@dataclass
class _OutboundFrame:
    kind: str
    payload: dict[str, Any] | bytes
    delivered: asyncio.Future[None] | None = None


@dataclass(frozen=True)
class _PlaybackAck:
    playback_id: str


class AgentVoiceGateway:
    """Half-duplex browser/provider bridge for ConversationOrchestrator."""

    def __init__(
        self,
        registry: ConversationRegistry,
        config_factory: Callable[[], VoiceProviderConfig] = VoiceProviderConfig.from_env,
        assembly_factory: AssemblyFactory = AssemblyAIStreamingClient,
        cartesia_factory: CartesiaFactory = CartesiaStreamingClient,
        audio_cache: AudioCache | None = None,
    ) -> None:
        self._registry = registry
        self._config_factory = config_factory
        self._assembly_factory = assembly_factory
        self._cartesia_factory = cartesia_factory
        self._audio_cache = (
            audio_cache if audio_cache is not None else AudioCache.from_env()
        )
        self._connections: dict[UUID, _ConnectionControl] = {}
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

    async def handle(self, websocket: WebSocket, incident_id: str | UUID) -> None:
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

        if websocket.headers.get("origin") not in frontend_origins():
            await websocket.accept()
            await websocket.close(code=1008, reason="Origin is not allowed")
            return

        try:
            incident_uuid = UUID(str(incident_id))
            orchestrator = await self._registry.mark_connected(incident_uuid)
        except (ValueError, ConversationNotFoundError):
            await websocket.accept()
            await websocket.close(code=1008, reason="Conversation is not active")
            return

        control = _ConnectionControl(stop=asyncio.Event(), done=asyncio.Event())
        async with self._connections_lock:
            if incident_uuid in self._connections:
                await websocket.accept()
                await websocket.close(code=1008, reason="Voice socket already connected")
                return
            self._connections[incident_uuid] = control

        assembly = self._assembly_factory(config)
        cartesia = self._cartesia_factory(config)
        outbound: asyncio.Queue[_OutboundFrame | None] = asyncio.Queue(
            maxsize=OUTBOUND_QUEUE_FRAMES
        )
        playback_acks: asyncio.Queue[_PlaybackAck] = asyncio.Queue()
        state = _ConnectionState()
        state_lock = asyncio.Lock()
        terminate = asyncio.Event()
        terminal_sent = asyncio.Event()
        disconnected = asyncio.Event()
        websocket_open = False
        tasks: set[asyncio.Task[Any]] = set()
        all_tasks: set[asyncio.Task[Any]] = set()
        writer: asyncio.Task[Any] | None = None
        consumed_provider_turns: set[str] = set()
        providers_ready = asyncio.Event()

        async def send_json(payload: dict[str, Any], *, wait: bool = False) -> None:
            delivered = None
            if wait:
                delivered = asyncio.get_running_loop().create_future()
            await outbound.put(_OutboundFrame("json", payload, delivered))
            if delivered is not None:
                if writer is None or writer.done():
                    raise WebSocketDisconnect()
                done, _ = await asyncio.wait(
                    {delivered, writer},
                    timeout=WRITER_DELIVERY_TIMEOUT_SECONDS,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if delivered in done:
                    delivered.result()
                    return
                if not delivered.done():
                    delivered.cancel()
                if writer in done:
                    writer.result()
                raise asyncio.TimeoutError("WebSocket writer did not deliver a frame")

        async def send_audio(payload: bytes) -> None:
            await outbound.put(_OutboundFrame("bytes", payload))

        try:
            await websocket.accept()
            websocket_open = True
            writer = asyncio.create_task(
                self._writer(websocket, outbound), name=f"voice-writer:{incident_uuid}"
            )
            tasks.add(writer)
            all_tasks.add(writer)
            await send_json({"type": "voice.connecting"})
            snapshot = await orchestrator.snapshot()

            async def connect_providers() -> None:
                await connect_provider_pair(
                    assembly.connect(snapshot.language), cartesia.connect()
                )
                await send_json(
                    {
                        "type": "voice.connected",
                        "input_sample_rate": config.input_sample_rate,
                        "output_sample_rate": config.output_sample_rate,
                        "max_call_seconds": config.max_call_seconds,
                    }
                )
                providers_ready.set()

            async def receive_stt_after_connect() -> None:
                await providers_ready.wait()
                await self._assembly_receive_loop(
                    assembly,
                    orchestrator,
                    state,
                    state_lock,
                    send_json,
                    consumed_provider_turns,
                )

            receiver = asyncio.create_task(
                self._browser_receive_loop(
                    websocket,
                    assembly,
                    orchestrator,
                    state,
                    state_lock,
                    playback_acks,
                    send_json,
                    terminate,
                    terminal_sent,
                    disconnected,
                ),
                name=f"voice-browser:{incident_uuid}",
            )
            provider_connection = asyncio.create_task(
                connect_providers(), name=f"voice-providers:{incident_uuid}"
            )
            stt = asyncio.create_task(
                receive_stt_after_connect(),
                name=f"voice-stt:{incident_uuid}",
            )
            commands = asyncio.create_task(
                self._orchestrator_command_loop(
                    orchestrator,
                    assembly,
                    cartesia,
                    config,
                    state,
                    state_lock,
                    playback_acks,
                    send_json,
                    send_audio,
                    terminate,
                    terminal_sent,
                    providers_ready,
                ),
                name=f"voice-commands:{incident_uuid}",
            )
            call_limit = asyncio.create_task(
                self._end_on_signal(
                    orchestrator,
                    asyncio.sleep(config.max_call_seconds),
                    terminate,
                    terminal_sent,
                ),
                name=f"voice-timeout:{incident_uuid}",
            )
            shutdown = asyncio.create_task(
                self._end_on_signal(
                    orchestrator, control.stop.wait(), terminate, terminal_sent
                ),
                name=f"voice-shutdown:{incident_uuid}",
            )
            tasks.update(
                {receiver, provider_connection, stt, commands, call_limit, shutdown}
            )
            all_tasks.update(
                {receiver, provider_connection, stt, commands, call_limit, shutdown}
            )

            while tasks:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                tasks.difference_update(done)
                failure = next(
                    (
                        task.exception()
                        for task in done
                        if not task.cancelled() and task.exception() is not None
                    ),
                    None,
                )
                if failure is not None:
                    raise failure
                if commands in done or disconnected.is_set() or writer in done:
                    break
                if stt in done:
                    raise RuntimeError("AssemblyAI stream ended unexpectedly")
        except WebSocketDisconnect:
            disconnected.set()
        except Exception as exc:
            log_event(
                "agent_voice_gateway_failed",
                incident_id=str(incident_uuid),
                error_type=type(exc).__name__,
            )
            if websocket_open and not disconnected.is_set():
                try:
                    await send_json(
                        {
                            "type": "voice.error",
                            "code": "provider_error",
                            "message": "The voice service became unavailable.",
                        },
                        wait=True,
                    )
                except Exception:
                    pass
        finally:
            terminate.set()
            background = {task for task in all_tasks if task is not writer and not task.done()}
            for task in background:
                task.cancel()
            if background:
                await asyncio.wait(background, timeout=CLEANUP_TIMEOUT_SECONDS)
            if writer is not None and not writer.done():
                await outbound.put(None)
                _, pending_writer = await asyncio.wait(
                    {writer}, timeout=CLEANUP_TIMEOUT_SECONDS
                )
                if pending_writer:
                    writer.cancel()
            try:
                await asyncio.wait_for(
                    asyncio.gather(assembly.close(), cartesia.close()),
                    timeout=PROVIDER_CLOSE_TIMEOUT_SECONDS,
                )
            except Exception:
                pass
            try:
                await asyncio.wait_for(
                    orchestrator.caller_end(), timeout=CLEANUP_TIMEOUT_SECONDS
                )
            except Exception:
                pass
            if websocket_open:
                try:
                    await asyncio.wait_for(
                        websocket.close(code=1000), timeout=CLEANUP_TIMEOUT_SECONDS
                    )
                except Exception:
                    pass
            async with self._connections_lock:
                self._connections.pop(incident_uuid, None)
            control.done.set()

    async def shutdown(self) -> None:
        async with self._connections_lock:
            controls = tuple(self._connections.values())
            for control in controls:
                control.stop.set()
        if not controls:
            return
        try:
            await asyncio.wait_for(
                asyncio.gather(*(control.done.wait() for control in controls)), timeout=3
            )
        except asyncio.TimeoutError:
            pass

    @staticmethod
    async def _writer(
        websocket: WebSocket, queue: asyncio.Queue[_OutboundFrame | None]
    ) -> None:
        failure: Exception | None = None
        try:
            while True:
                frame = await queue.get()
                if frame is None:
                    return
                if frame.kind == "json":
                    await websocket.send_json(frame.payload)
                else:
                    await websocket.send_bytes(frame.payload)
                if frame.delivered is not None and not frame.delivered.done():
                    frame.delivered.set_result(None)
        except Exception as exc:
            failure = exc
            raise
        finally:
            while not queue.empty():
                frame = queue.get_nowait()
                if (
                    frame is not None
                    and frame.delivered is not None
                    and not frame.delivered.done()
                ):
                    frame.delivered.set_exception(
                        failure or WebSocketDisconnect()
                    )

    @staticmethod
    async def _browser_receive_loop(
        websocket: WebSocket,
        assembly: Any,
        orchestrator: Any,
        state: _ConnectionState,
        state_lock: asyncio.Lock,
        playback_acks: asyncio.Queue[_PlaybackAck],
        send_json: Callable[..., Any],
        terminate: asyncio.Event,
        terminal_sent: asyncio.Event,
        disconnected: asyncio.Event,
    ) -> None:
        while not terminate.is_set():
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                disconnected.set()
                terminate.set()
                await orchestrator.caller_end()
                return

            audio = message.get("bytes")
            if audio is not None:
                if not audio:
                    continue
                async with state_lock:
                    listening = state.phase is _Phase.LISTENING
                if not listening:
                    continue
                if len(audio) > MAX_AUDIO_FRAME_BYTES:
                    disconnected.set()
                    terminate.set()
                    await websocket.close(code=1009, reason="Audio frame is too large")
                    await orchestrator.caller_end()
                    return
                if len(audio) <= AUDIO_FRAME_HEADER.size:
                    continue
                magic, epoch, sequence = AUDIO_FRAME_HEADER.unpack_from(audio)
                if magic != AUDIO_FRAME_MAGIC:
                    disconnected.set()
                    terminate.set()
                    await websocket.close(code=1003, reason="Invalid audio frame")
                    await orchestrator.caller_end()
                    return
                pcm = audio[AUDIO_FRAME_HEADER.size :]
                async with state_lock:
                    accepted = (
                        state.phase is _Phase.LISTENING
                        and state.listening_epoch == epoch
                        and sequence > state.last_audio_sequence
                    )
                    if accepted:
                        state.last_audio_sequence = sequence
                if accepted:
                    await assembly.send_audio(pcm)
                continue

            text = message.get("text")
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                disconnected.set()
                terminate.set()
                await websocket.close(code=1003, reason="Invalid control message")
                await orchestrator.caller_end()
                return
            if not isinstance(payload, dict):
                continue
            message_type = payload.get("type")
            if message_type == "ping":
                await send_json({"type": "pong"})
            elif message_type == "playback.drained":
                playback_id = payload.get("playback_id")
                if isinstance(playback_id, str) and playback_id:
                    await playback_acks.put(_PlaybackAck(playback_id))
            elif message_type == "caller.stop":
                terminate.set()
                await orchestrator.caller_end()
                await terminal_sent.wait()
                return

    @staticmethod
    async def _assembly_receive_loop(
        assembly: Any,
        orchestrator: Any,
        state: _ConnectionState,
        state_lock: asyncio.Lock,
        send_json: Callable[..., Any],
        consumed_provider_turns: set[str],
    ) -> None:
        partial_hypotheses: list[str] = []
        async for event in assembly.receive_events():
            if event.type == "connected":
                await send_json({"type": "stt.connected"})
                continue
            if event.type == "terminated":
                return
            if not event.text:
                continue
            if event.type == "partial":
                async with state_lock:
                    accepting_partial = state.phase is _Phase.LISTENING
                if accepting_partial and (
                    not partial_hypotheses or partial_hypotheses[-1] != event.text
                ):
                    partial_hypotheses.append(event.text)
                    del partial_hypotheses[:-3]
                continue
            if event.type != "final":
                continue

            provider_turn = event.turn_id or "assemblyai-unknown"
            turn_partials = tuple(partial_hypotheses)
            partial_hypotheses.clear()
            async with state_lock:
                if provider_turn in consumed_provider_turns:
                    continue
                consumed_provider_turns.add(provider_turn)
                if state.phase is not _Phase.LISTENING:
                    continue
                epoch = state.listening_epoch
                state.phase = _Phase.PROCESSING
                state.listening_epoch = None
            if epoch is None:
                continue
            await send_json(
                {"type": "voice.processing", "listening_epoch": epoch}
            )
            started = asyncio.get_running_loop().time()
            await orchestrator.submit_finalized_stt(
                f"listen-{epoch}:{provider_turn}",
                event.text,
                partial_transcripts=turn_partials,
            )
            log_event(
                "voice_stt_processed",
                listening_epoch=epoch,
                orchestrator_ms=round(
                    (asyncio.get_running_loop().time() - started) * 1000, 2
                ),
                partial_count=len(turn_partials),
            )

    async def _orchestrator_command_loop(
        self,
        orchestrator: Any,
        assembly: Any,
        cartesia: Any,
        config: VoiceProviderConfig,
        state: _ConnectionState,
        state_lock: asyncio.Lock,
        playback_acks: asyncio.Queue[_PlaybackAck],
        send_json: Callable[..., Any],
        send_audio: Callable[[bytes], Any],
        terminate: asyncio.Event,
        terminal_sent: asyncio.Event,
        providers_ready: asyncio.Event,
    ) -> None:
        while True:
            command = await orchestrator.next_outbound_command()
            if isinstance(command, Speak):
                async with state_lock:
                    state.phase = _Phase.SPEAKING
                    state.listening_epoch = None
                    state.pending_playback_id = command.playback_id
                await send_json(
                    {"type": "tts.started", "playback_id": command.playback_id}
                )
                if not await self._run_until_terminated(
                    asyncio.wait_for(
                        self._stream_speech(
                            command,
                            cartesia,
                            config,
                            send_audio,
                            providers_ready=providers_ready,
                        ),
                        timeout=TTS_GENERATION_TIMEOUT_SECONDS,
                    ),
                    terminate,
                ):
                    continue
                async with state_lock:
                    state.phase = _Phase.WAITING_FOR_DRAIN
                await send_json(
                    {"type": "tts.ended", "playback_id": command.playback_id},
                    wait=True,
                )
                if not await self._wait_for_drain(
                    orchestrator, playback_acks, terminate
                ):
                    continue
                async with state_lock:
                    state.pending_playback_id = None
                continue

            if isinstance(command, Listen):
                await providers_ready.wait()
                update_configuration = getattr(assembly, "update_configuration", None)
                if update_configuration is not None:
                    await update_configuration(
                        expected_input=command.expected_input,
                        agent_context=command.agent_context,
                    )
                async with state_lock:
                    state.listening_epoch = command.listening_epoch
                    state.pending_playback_id = None
                    state.last_audio_sequence = -1
                    state.phase = _Phase.LISTENING
                await send_json(
                    {
                        "type": "voice.listening",
                        "listening_epoch": command.listening_epoch,
                    }
                )
                continue

            if isinstance(command, End):
                async with state_lock:
                    state.phase = _Phase.ENDED
                    state.listening_epoch = None
                    state.pending_playback_id = None
                await send_json(
                    {
                        "type": "session.ended",
                        "reason": self._redact_reason(command.reason),
                    },
                    wait=True,
                )
                terminal_sent.set()
                return

            raise TypeError(f"Unsupported orchestrator command: {type(command).__name__}")

    async def _stream_speech(
        self,
        command: Speak,
        cartesia: Any,
        config: VoiceProviderConfig,
        send_audio: Callable[[bytes], Any],
        *,
        providers_ready: asyncio.Event | None = None,
    ) -> None:
        cache_key = self._cache_key(command, config)
        cached = self._audio_cache.get(cache_key) if cache_key is not None else None
        if cached is not None:
            for audio in cached:
                await send_audio(audio)
            return

        if providers_ready is not None:
            await providers_ready.wait()
        chunks: list[bytes] = []
        first_audio_ms: float | None = None
        async for chunk in cartesia.synthesize(
            command.text,
            command.playback_id,
            language=command.language,
        ):
            if not chunk.audio:
                continue
            if chunk.first_audio_ms is not None:
                first_audio_ms = chunk.first_audio_ms
            chunks.append(chunk.audio)
            await send_audio(chunk.audio)
        log_event(
            "voice_tts_generated",
            playback_id=command.playback_id,
            first_audio_ms=first_audio_ms,
            chunk_count=len(chunks),
            audio_bytes=sum(len(chunk) for chunk in chunks),
        )
        if cache_key is not None:
            self._audio_cache.put(cache_key, tuple(chunks))

    @staticmethod
    async def _wait_for_drain(
        orchestrator: Any,
        playback_acks: asyncio.Queue[_PlaybackAck],
        terminate: asyncio.Event,
    ) -> bool:
        deadline = asyncio.get_running_loop().time() + PLAYBACK_DRAIN_TIMEOUT_SECONDS
        while not terminate.is_set():
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise asyncio.TimeoutError("playback did not drain")
            ack_task = asyncio.create_task(playback_acks.get())
            terminate_task = asyncio.create_task(terminate.wait())
            done, pending = await asyncio.wait(
                {ack_task, terminate_task},
                timeout=remaining,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            if not done:
                raise asyncio.TimeoutError("playback did not drain")
            if terminate_task in done and terminate_task.result():
                return False
            ack = ack_task.result()
            if await orchestrator.playback_drained(ack.playback_id):
                return True
        return False

    @staticmethod
    async def _run_until_terminated(operation: Any, terminate: asyncio.Event) -> bool:
        operation_task = asyncio.create_task(operation)
        terminate_task = asyncio.create_task(terminate.wait())
        done, pending = await asyncio.wait(
            {operation_task, terminate_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        if terminate_task in done and terminate_task.result():
            if operation_task in done:
                operation_task.result()
            return False
        operation_task.result()
        return True

    @staticmethod
    async def _end_on_signal(
        orchestrator: Any,
        signal: Any,
        terminate: asyncio.Event,
        terminal_sent: asyncio.Event,
    ) -> None:
        await signal
        terminate.set()
        await orchestrator.caller_end()
        await terminal_sent.wait()

    @staticmethod
    def _cache_key(
        command: Speak, config: VoiceProviderConfig
    ) -> AudioCacheKey | None:
        if command.source != "critical_template" or command.terminal:
            return None
        try:
            template = get_template(command.template, command.language)
        except KeyError:
            return None
        if not is_immutable_cache_template(template):
            return None
        if command.version != template.version or command.text != template.text:
            return None
        return AudioCacheKey(
            template=command.template,
            version=command.version,
            language=command.language,
            voice=config.cartesia_voice_id or "",
            model=config.cartesia_model,
            format=f"raw/pcm_s16le/{config.output_sample_rate}",
            speed=config.cartesia_speed,
        )

    @staticmethod
    def _redact_reason(reason: str) -> str:
        if reason == "assignment_complete":
            return "completed"
        if reason == "caller_ended":
            return "caller_ended"
        if reason in {"retrieval_failed", "retrieval_weak"}:
            return "unavailable"
        return "ended"


VoiceAgentGateway = AgentVoiceGateway
VoiceGateway = AgentVoiceGateway
