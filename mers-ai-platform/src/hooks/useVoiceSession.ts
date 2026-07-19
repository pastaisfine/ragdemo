"use client";

import { useEffect, useRef, useState } from "react";

import type {
  CreateSessionRequest,
  CreateSessionResponse,
  SocketTicketResponse,
  VoiceLanguage,
  VoiceReadinessResponse,
  VoiceServerMessage,
} from "@/types/voice";

const INPUT_SAMPLE_RATE = 16000;
const OUTPUT_SAMPLE_RATE = 24000;
const CAPTURE_CHUNK_SAMPLES = 1600;
const CONSENT_VERSION = "training-v1";
const SETUP_REQUEST_TIMEOUT_MS = 10000;
const MAX_BUFFERED_AUDIO_BYTES = 32000;
const AUDIO_FRAME_HEADER_BYTES = 12;

export type VoicePhase =
  | "checking"
  | "ready"
  | "requesting"
  | "connecting"
  | "speaking"
  | "processing"
  | "listening"
  | "ending"
  | "ended"
  | "unavailable"
  | "error";

interface AudioResources {
  stream: MediaStream;
  captureContext: AudioContext;
  playbackContext: AudioContext;
  source: MediaStreamAudioSourceNode;
  captureNode: AudioWorkletNode;
  playbackNode: AudioWorkletNode;
  silentGain: GainNode;
}

interface ActivePlayback {
  id: string;
  ended: boolean;
  drained: boolean;
}

class StaleVoiceSetup extends Error {}

let sharedPlaybackContext: AudioContext | null = null;
const captureWorkletPromises = new WeakMap<AudioContext, Promise<void>>();
const playbackWorkletPromises = new WeakMap<AudioContext, Promise<void>>();

async function getSharedPlaybackContext(sampleRate: number): Promise<AudioContext> {
  if (!sharedPlaybackContext) {
    sharedPlaybackContext = new AudioContext({ sampleRate });
  }
  if (sharedPlaybackContext.state === "suspended") {
    await sharedPlaybackContext.resume();
  }
  return sharedPlaybackContext;
}

async function loadVoiceCaptureWorklet(context: AudioContext): Promise<void> {
  let promise = captureWorkletPromises.get(context);
  if (!promise) {
    promise = context.audioWorklet.addModule("/voice-capture-worklet.js");
    captureWorkletPromises.set(context, promise);
  }
  return promise;
}

async function loadVoicePlaybackWorklet(context: AudioContext): Promise<void> {
  let promise = playbackWorkletPromises.get(context);
  if (!promise) {
    promise = context.audioWorklet.addModule("/voice-playback-worklet.js");
    playbackWorkletPromises.set(context, promise);
  }
  return promise;
}

async function readError(response: Response, fallback: string): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown; message?: string };
    return typeof body.detail === "string" ? body.detail : body.message ?? fallback;
  } catch {
    return fallback;
  }
}

export function useVoiceSession() {
  const [phase, setPhase] = useState<VoicePhase>("checking");
  const [error, setError] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [maxCallSeconds, setMaxCallSeconds] = useState(600);
  const [networkWarning, setNetworkWarning] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const phaseRef = useRef<VoicePhase>("checking");
  const errorRef = useRef<string | null>(null);
  const socketRef = useRef<WebSocket | null>(null);
  const incidentIdRef = useRef<string | null>(null);
  const audioRef = useRef<AudioResources | null>(null);
  const captureEnabledRef = useRef(false);
  const captureEpochRef = useRef(0);
  const audioSequenceRef = useRef(0);
  const manualEndRef = useRef(false);
  const setupGenerationRef = useRef(0);
  const setupAbortRef = useRef<AbortController | null>(null);
  const setupPromiseRef = useRef<Promise<void> | null>(null);
  const activePlaybackRef = useRef<ActivePlayback | null>(null);

  function updatePhase(nextPhase: VoicePhase) {
    phaseRef.current = nextPhase;
    if (mountedRef.current) setPhase(nextPhase);
  }

  function updateError(message: string | null) {
    errorRef.current = message;
    if (mountedRef.current) setError(message);
  }

  function cancelPlayback() {
    const playback = activePlaybackRef.current;
    activePlaybackRef.current = null;
    audioRef.current?.playbackNode.port.postMessage({ type: "cancel" });
    if (!playback) return;
  }

  function closeAudio(audio: AudioResources) {
    audio.captureNode.port.onmessage = null;
    audio.stream.getTracks().forEach((track) => track.stop());
    audio.source.disconnect();
    audio.captureNode.disconnect();
    audio.playbackNode.port.onmessage = null;
    audio.playbackNode.disconnect();
    audio.silentGain.disconnect();
    void audio.captureContext.close();
  }

  function setCaptureEnabled(enabled: boolean, epoch = captureEpochRef.current + 1) {
    captureEnabledRef.current = enabled;
    captureEpochRef.current = epoch;
    audioSequenceRef.current = 0;
    audioRef.current?.captureNode.port.postMessage({
      type: enabled ? "enable" : "disable",
      epoch,
    });
  }

  function stopAudio() {
    captureEnabledRef.current = false;
    cancelPlayback();
    const audio = audioRef.current;
    audioRef.current = null;
    if (!audio) return;
    audio.captureNode.port.postMessage({ type: "reset", epoch: ++captureEpochRef.current });
    closeAudio(audio);
  }

  async function endBackendSession(id: string | null) {
    if (!id) return;
    try {
      await fetch(`/api/voice/sessions/${encodeURIComponent(id)}/end`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
        keepalive: true,
      });
    } catch {
      // Expiry and socket disconnect provide server-side cleanup as a fallback.
    }
  }

  function clearSession(expectedId?: string) {
    if (expectedId && incidentIdRef.current !== expectedId) return;
    incidentIdRef.current = null;
  }

  function sendPlaybackDrained(playback: ActivePlayback) {
    if (
      activePlaybackRef.current !== playback ||
      playback.drained ||
      !playback.ended
    ) {
      return;
    }
    const socket = socketRef.current;
    if (socket?.readyState !== WebSocket.OPEN) return;
    playback.drained = true;
    socket.send(
      JSON.stringify({ type: "playback.drained", playback_id: playback.id })
    );
  }

  function beginPlayback(playbackId: string) {
    setCaptureEnabled(false);
    cancelPlayback();
    const playback: ActivePlayback = {
      id: playbackId,
      ended: false,
      drained: false,
    };
    activePlaybackRef.current = playback;
    audioRef.current?.playbackNode.port.postMessage({
      type: "start",
      playbackId,
    });
    updatePhase("speaking");
  }

  function schedulePlayback(data: ArrayBuffer) {
    const playback = activePlaybackRef.current;
    const playbackNode = audioRef.current?.playbackNode;
    if (!playbackNode || !playback || playback.ended || data.byteLength < 2) return;
    playbackNode.port.postMessage({ type: "audio", buffer: data }, [data]);
  }

  function handleServerMessage(message: VoiceServerMessage) {
    switch (message.type) {
      case "voice.connecting":
        setCaptureEnabled(false);
        updatePhase("connecting");
        break;
      case "voice.connected":
        setMaxCallSeconds(message.max_call_seconds);
        audioRef.current?.captureNode.port.postMessage({
          type: "configure",
          targetSampleRate: message.input_sample_rate,
        });
        break;
      case "tts.started":
        beginPlayback(message.playback_id);
        break;
      case "tts.ended": {
        const playback = activePlaybackRef.current;
        if (!playback || playback.id !== message.playback_id) break;
        playback.ended = true;
        audioRef.current?.playbackNode.port.postMessage({
          type: "end",
          playbackId: playback.id,
        });
        break;
      }
      case "voice.processing":
        setCaptureEnabled(false, message.listening_epoch);
        updatePhase("processing");
        break;
      case "voice.listening":
        cancelPlayback();
        setCaptureEnabled(true, message.listening_epoch);
        updatePhase("listening");
        break;
      case "voice.error":
        setCaptureEnabled(false);
        cancelPlayback();
        updateError(message.message);
        updatePhase("error");
        break;
      case "session.ended":
        setCaptureEnabled(false);
        cancelPlayback();
        break;
      default:
        break;
    }
  }

  function setupIsCurrent(generation: number) {
    return mountedRef.current && setupGenerationRef.current === generation;
  }

  function assertSetupCurrent(generation: number) {
    if (!setupIsCurrent(generation)) throw new StaleVoiceSetup();
  }

  async function setupFetch(
    input: RequestInfo | URL,
    init: RequestInit,
    timeoutMessage: string
  ): Promise<Response> {
    const controller = new AbortController();
    let timedOut = false;
    setupAbortRef.current = controller;
    const timeout = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, SETUP_REQUEST_TIMEOUT_MS);
    try {
      return await fetch(input, { ...init, signal: controller.signal });
    } catch (cause) {
      if (timedOut) throw new Error(timeoutMessage);
      throw cause;
    } finally {
      window.clearTimeout(timeout);
      if (setupAbortRef.current === controller) setupAbortRef.current = null;
    }
  }

  async function createAudioResources(generation: number): Promise<AudioResources> {
    const captureContext = new AudioContext();
    let stream: MediaStream | null = null;
    try {
      await captureContext.resume();
      assertSetupCurrent(generation);
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });
      assertSetupCurrent(generation);
      const playbackContext = await getSharedPlaybackContext(OUTPUT_SAMPLE_RATE);
      assertSetupCurrent(generation);
      await Promise.all([
        loadVoiceCaptureWorklet(captureContext),
        loadVoicePlaybackWorklet(playbackContext),
      ]);
      assertSetupCurrent(generation);
      const source = captureContext.createMediaStreamSource(stream);
      const captureNode = new AudioWorkletNode(captureContext, "voice-capture", {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        outputChannelCount: [1],
        processorOptions: {
          targetSampleRate: INPUT_SAMPLE_RATE,
          chunkSamples: CAPTURE_CHUNK_SAMPLES,
        },
      });
      const playbackNode = new AudioWorkletNode(playbackContext, "voice-playback", {
        numberOfInputs: 0,
        numberOfOutputs: 1,
        outputChannelCount: [1],
      });
      playbackNode.connect(playbackContext.destination);
      const silentGain = captureContext.createGain();
      silentGain.gain.value = 0;
      source.connect(captureNode);
      captureNode.connect(silentGain);
      silentGain.connect(captureContext.destination);
      const audio = {
        stream,
        captureContext,
        playbackContext,
        source,
        captureNode,
        playbackNode,
        silentGain,
      };
      assertSetupCurrent(generation);
      return audio;
    } catch (cause) {
      stream?.getTracks().forEach((track) => track.stop());
      await captureContext.close();
      throw cause;
    }
  }

  async function runSessionSetup(language: VoiceLanguage, generation: number) {
    let createdIncidentId: string | null = null;
    try {
      const audio = await createAudioResources(generation);
      if (!setupIsCurrent(generation)) {
        closeAudio(audio);
        throw new StaleVoiceSetup();
      }
      audioRef.current = audio;
      audio.playbackNode.port.onmessage = (
        event: MessageEvent<{ type: string; playbackId?: string }>
      ) => {
        if (event.data?.type !== "drained") return;
        const playback = activePlaybackRef.current;
        if (!playback || playback.id !== event.data.playbackId) return;
        sendPlaybackDrained(playback);
      };
      audio.captureNode.port.postMessage({ type: "reset", epoch: captureEpochRef.current });
      updatePhase("connecting");

      const payload: CreateSessionRequest = {
        language,
        consent: { accepted: true, version: CONSENT_VERSION },
      };
      const response = await setupFetch(
        "/api/voice/sessions",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
        "The voice service did not respond while creating the simulation."
      );
      if (!setupIsCurrent(generation)) {
        stopAudio();
        if (response.ok) {
          const staleSession = (await response.json()) as CreateSessionResponse;
          createdIncidentId = staleSession.incident_id;
          await endBackendSession(createdIncidentId);
        }
        throw new StaleVoiceSetup();
      }
      if (!response.ok) {
        const message = await readError(response, "The simulation voice service could not start.");
        assertSetupCurrent(generation);
        throw new Error(message);
      }
      const session = (await response.json()) as CreateSessionResponse;
      createdIncidentId = session.incident_id;
      if (!setupIsCurrent(generation)) {
        stopAudio();
        await endBackendSession(createdIncidentId);
        throw new StaleVoiceSetup();
      }
      incidentIdRef.current = session.incident_id;

      const ticketResponse = await setupFetch(
        `/api/voice/sessions/${encodeURIComponent(session.incident_id)}/socket-ticket`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        },
        "The voice service did not respond while opening the secure channel."
      );
      assertSetupCurrent(generation);
      if (!ticketResponse.ok) {
        const message = await readError(ticketResponse, "The secure voice channel could not open.");
        assertSetupCurrent(generation);
        throw new Error(message);
      }
      const ticket = (await ticketResponse.json()) as SocketTicketResponse;
      assertSetupCurrent(generation);
      setStartedAt(Date.now());

      const socket = new WebSocket(ticket.url);
      socket.binaryType = "arraybuffer";
      socketRef.current = socket;
      audio.captureNode.port.onmessage = (
        event: MessageEvent<{ type: string; epoch: number; buffer: ArrayBuffer }>
      ) => {
        if (
          event.data?.type === "audio" &&
          event.data.epoch === captureEpochRef.current &&
          captureEnabledRef.current &&
          socket.readyState === WebSocket.OPEN
        ) {
          if (socket.bufferedAmount > MAX_BUFFERED_AUDIO_BYTES) {
            if (mountedRef.current) {
              setNetworkWarning(
                "Network is congested. Some delayed microphone audio was dropped; please repeat if asked."
              );
            }
            return;
          }
          setNetworkWarning(null);
          const sequence = audioSequenceRef.current++;
          const frame = new ArrayBuffer(
            AUDIO_FRAME_HEADER_BYTES + event.data.buffer.byteLength
          );
          const header = new DataView(frame, 0, AUDIO_FRAME_HEADER_BYTES);
          header.setUint8(0, 0x4d);
          header.setUint8(1, 0x45);
          header.setUint8(2, 0x52);
          header.setUint8(3, 0x53);
          header.setUint32(4, event.data.epoch, false);
          header.setUint32(8, sequence, false);
          new Uint8Array(frame, AUDIO_FRAME_HEADER_BYTES).set(
            new Uint8Array(event.data.buffer)
          );
          socket.send(frame);
        }
      };

      async function finalizeSocket(event?: CloseEvent) {
        if (socketRef.current !== socket) return;
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        socketRef.current = null;
        setCaptureEnabled(false);
        stopAudio();
        await endBackendSession(session.incident_id);
        clearSession(session.incident_id);
        setStartedAt(null);
        if (!manualEndRef.current) {
          if (event && event.code !== 1000 && !errorRef.current) {
            updateError("The voice connection closed unexpectedly.");
          }
          updatePhase(errorRef.current ? "error" : "ended");
        }
      }

      socket.onmessage = (event: MessageEvent<ArrayBuffer | string>) => {
        if (socketRef.current !== socket || !setupIsCurrent(generation)) return;
        if (event.data instanceof ArrayBuffer) {
          schedulePlayback(event.data);
          return;
        }
        try {
          const message = JSON.parse(event.data) as VoiceServerMessage;
          handleServerMessage(message);
          if (message.type === "session.ended") {
            updatePhase("ending");
            socket.close(1000, "Session ended");
            void finalizeSocket();
          }
        } catch {
          updateError("The voice service returned an invalid message.");
          updatePhase("error");
          socket.close(1003, "Invalid server message");
        }
      };
      socket.onerror = () => {
        if (!manualEndRef.current) updateError("The voice connection was interrupted.");
      };
      socket.onclose = (event) => void finalizeSocket(event);
      assertSetupCurrent(generation);
      updatePhase("connecting");
    } catch (cause) {
      setupAbortRef.current = null;
      if (socketRef.current && !setupIsCurrent(generation)) {
        socketRef.current.close(1000, "Cancelled setup");
        socketRef.current = null;
      }
      await endBackendSession(createdIncidentId);
      stopAudio();
      clearSession(createdIncidentId ?? undefined);
      setStartedAt(null);
      if (cause instanceof StaleVoiceSetup || !setupIsCurrent(generation)) return;
      const message =
        cause instanceof DOMException && cause.name === "NotAllowedError"
          ? "Microphone permission is required to start the simulation."
          : cause instanceof Error
            ? cause.message
            : "The simulation voice service could not start.";
      updateError(message);
      updatePhase("error");
    }
  }

  async function startSession(language: VoiceLanguage, consentAccepted: boolean) {
    if (
      !consentAccepted ||
      (phaseRef.current !== "ready" && phaseRef.current !== "ended") ||
      setupPromiseRef.current ||
      socketRef.current ||
      audioRef.current ||
      incidentIdRef.current
    ) {
      return;
    }
    if (!window.isSecureContext && window.location.hostname !== "localhost") {
      updateError("Microphone access requires a secure HTTPS connection.");
      updatePhase("error");
      return;
    }

    manualEndRef.current = false;
    updateError(null);
    setElapsedSeconds(0);
    updatePhase("requesting");
    const generation = ++setupGenerationRef.current;
    const setup = runSessionSetup(language, generation);
    setupPromiseRef.current = setup;
    await setup;
    if (setupPromiseRef.current === setup) setupPromiseRef.current = null;
  }

  async function endSession() {
    if (
      phaseRef.current === "ending" ||
      phaseRef.current === "ended" ||
      (!setupPromiseRef.current && !incidentIdRef.current && !socketRef.current && !audioRef.current)
    ) {
      return;
    }
    manualEndRef.current = true;
    setupGenerationRef.current += 1;
    setupAbortRef.current?.abort();
    setupAbortRef.current = null;
    setCaptureEnabled(false);
    updatePhase("ending");
    const setup = setupPromiseRef.current;
    const id = incidentIdRef.current;
    const socket = socketRef.current;
    if (socket) {
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      socket.close(1000, "Simulation ended by caller");
    }
    socketRef.current = null;
    stopAudio();
    await endBackendSession(id);
    clearSession(id ?? undefined);
    await setup;
    const lateId = incidentIdRef.current;
    stopAudio();
    await endBackendSession(lateId);
    clearSession(lateId ?? undefined);
    setStartedAt(null);
    updatePhase("ended");
  }

  async function checkReadiness() {
    updatePhase("checking");
    updateError(null);
    try {
      const response = await fetch("/api/voice/readiness", { cache: "no-store" });
      const readiness = (await response.json()) as VoiceReadinessResponse;
      if (!response.ok || !readiness.ready) {
        updateError(
          readiness.issues?.includes("persistence_unavailable")
            ? "The simulation incident database is unavailable."
            : "The simulation voice service is not configured yet."
        );
        updatePhase("unavailable");
        return;
      }
      updatePhase("ready");
    } catch {
      updateError("The simulation voice service is unreachable.");
      updatePhase("unavailable");
    }
  }

  useEffect(() => {
    mountedRef.current = true;
    void checkReadiness();
    return () => {
      mountedRef.current = false;
      manualEndRef.current = true;
      setupGenerationRef.current += 1;
      setupAbortRef.current?.abort();
      setCaptureEnabled(false);
      const id = incidentIdRef.current;
      const socket = socketRef.current;
      if (socket) {
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        socket.close(1000, "Voice page closed");
      }
      socketRef.current = null;
      stopAudio();
      void endBackendSession(id);
    };
  }, []);

  useEffect(() => {
    if (startedAt === null) return;
    const updateElapsed = () => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    };
    updateElapsed();
    const interval = window.setInterval(updateElapsed, 1000);
    return () => window.clearInterval(interval);
  }, [startedAt]);

  return {
    phase,
    error,
    networkWarning,
    elapsedSeconds,
    maxCallSeconds,
    startSession,
    endSession,
    retryReadiness: checkReadiness,
  };
}
