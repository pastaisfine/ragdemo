"use client";

import {
  Activity,
  Headphones,
  Mic,
  PhoneCall,
  PhoneOff,
  RefreshCw,
  ShieldCheck,
  Volume2,
} from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { useVoiceSession, type VoicePhase } from "@/hooks/useVoiceSession";
import type { VoiceLanguage } from "@/types/voice";

const PHASE_COPY: Record<VoicePhase, { label: string; detail: string }> = {
  checking: {
    label: "System check",
    detail: "Confirming emergency voice availability",
  },
  ready: {
    label: "Ready",
    detail: "Press start when you are ready to speak",
  },
  requesting: {
    label: "Microphone",
    detail: "Waiting for microphone access",
  },
  connecting: {
    label: "Connecting",
    detail: "Opening a secure voice channel",
  },
  speaking: {
    label: "MERS speaking",
    detail: "Listen to the opening prompt",
  },
  processing: {
    label: "Processing",
    detail: "Microphone paused while the training agent prepares a response",
  },
  listening: {
    label: "Listening",
    detail: "State the emergency clearly",
  },
  ending: {
    label: "Ending call",
    detail: "Closing the voice channel",
  },
  ended: {
    label: "Call ended",
    detail: "The emergency voice channel is closed",
  },
  unavailable: {
    label: "Unavailable",
    detail: "The voice service cannot accept a call",
  },
  error: {
    label: "Connection issue",
    detail: "The voice channel could not continue",
  },
};

function formatDuration(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
    .toString()
    .padStart(2, "0");
  const remainingSeconds = (seconds % 60).toString().padStart(2, "0");
  return `${minutes}:${remainingSeconds}`;
}

export function VoiceConsole() {
  const [consentAccepted, setConsentAccepted] = useState(false);
  const [language, setLanguage] = useState<VoiceLanguage>("en");
  const consentDialogRef = useRef<HTMLElement>(null);
  const consentTitleRef = useRef<HTMLHeadingElement>(null);
  const sessionWasActiveRef = useRef(false);
  const {
    phase,
    error,
    networkWarning,
    elapsedSeconds,
    maxCallSeconds,
    startSession,
    endSession,
    retryReadiness,
  } = useVoiceSession();
  const copy = PHASE_COPY[phase];
  const isActive = [
    "requesting",
    "connecting",
    "speaking",
    "processing",
    "listening",
    "ending",
  ].includes(phase);
  const canStart = phase === "ready" || phase === "ended";
  const canRetry = phase === "unavailable" || phase === "error";

  useEffect(() => {
    if (isActive) sessionWasActiveRef.current = true;
    if (sessionWasActiveRef.current && (phase === "ended" || phase === "error")) {
      sessionWasActiveRef.current = false;
      setConsentAccepted(false);
    }
  }, [isActive, phase]);

  useEffect(() => {
    if (!consentAccepted) consentTitleRef.current?.focus();
  }, [consentAccepted]);

  function keepFocusInConsent(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "Tab") return;
    const focusable = consentDialogRef.current?.querySelectorAll<HTMLElement>(
      "button:not([disabled]), select:not([disabled]), [href], [tabindex]:not([tabindex='-1'])"
    );
    if (!focusable?.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (
      document.activeElement === consentTitleRef.current ||
      !consentDialogRef.current?.contains(document.activeElement)
    ) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    } else if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  return (
    <main className="min-h-dvh bg-[#f1f1ed] text-black">
      <div className="grid min-h-dvh lg:grid-cols-[minmax(260px,0.42fr)_1fr]">
        <aside className="relative hidden overflow-hidden border-r border-black bg-[#d92121] p-8 text-white lg:flex lg:flex-col lg:justify-between">
          <div>
            <p className="font-mono text-xs font-semibold uppercase tracking-[0.28em]">
              Malaysia Emergency Response
            </p>
            <div className="mt-8 h-px bg-white/60" />
          </div>
          <div className="select-none font-sans text-[clamp(10rem,20vw,19rem)] font-black leading-[0.72] tracking-[-0.1em]">
            999
          </div>
          <div className="grid grid-cols-2 gap-6 border-t border-white/60 pt-6 font-mono text-[10px] uppercase tracking-[0.2em]">
            <span>Voice channel</span>
            <span className="text-right">Training only</span>
          </div>
        </aside>

        <section className="flex min-h-dvh flex-col">
          <header className="flex h-20 items-center justify-between border-b border-black bg-white px-5 sm:px-8">
            <div className="flex items-center gap-3">
              <div className="grid size-10 place-items-center bg-black text-white">
                <span className="font-sans text-sm font-black">M</span>
              </div>
              <div>
                <p className="text-lg font-bold uppercase tracking-tight">MERS 999</p>
                <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-500">
                  Voice simulation access
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.16em]">
              <span
                className={`size-2 ${isActive ? "animate-pulse bg-red-600" : "bg-black"}`}
              />
              {isActive ? "Channel active" : "Standby"}
            </div>
          </header>

          <div className="flex flex-1 items-center justify-center px-5 py-10 sm:px-8">
            <div className="w-full max-w-3xl">
              <div className="grid border border-black bg-white md:grid-cols-[1fr_220px]">
                <div className="relative flex min-h-[420px] flex-col items-center justify-center overflow-hidden p-8 text-center sm:min-h-[500px]">
                  <div className="absolute left-0 top-0 border-b border-r border-black bg-[#f1f1ed] px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em]">
                    Training voice terminal
                  </div>

                  <div
                    className={`relative grid size-44 place-items-center border border-black sm:size-56 ${
                      phase === "listening" ? "bg-black text-white" : "bg-[#f1f1ed]"
                    }`}
                  >
                    {phase === "speaking" ? (
                      <Volume2 className="size-16" strokeWidth={1.25} />
                    ) : phase === "listening" ? (
                      <Mic className="size-16" strokeWidth={1.25} />
                    ) : isActive ? (
                      <Activity className="size-16 animate-pulse" strokeWidth={1.25} />
                    ) : (
                      <Headphones className="size-16" strokeWidth={1.25} />
                    )}
                    {isActive && (
                      <span className="absolute -inset-3 border border-black/20" />
                    )}
                  </div>

                  <p className="mt-10 font-mono text-[10px] font-semibold uppercase tracking-[0.28em] text-neutral-500">
                    Current state
                  </p>
                  <h1 className="mt-2 text-4xl font-black uppercase tracking-[-0.04em] sm:text-5xl">
                    {copy.label}
                  </h1>
                  <p
                    role={error ? "alert" : "status"}
                    aria-live={error ? "assertive" : "polite"}
                    aria-atomic="true"
                    className="mt-3 max-w-sm text-sm text-neutral-600"
                  >
                    {error ?? copy.detail}
                  </p>
                  {networkWarning && !error && (
                    <p
                      role="status"
                      aria-live="polite"
                      className="mt-3 max-w-sm border border-amber-500 bg-amber-50 px-3 py-2 font-mono text-[10px] uppercase text-amber-800"
                    >
                      {networkWarning}
                    </p>
                  )}

                  <div className="mt-9 flex w-full max-w-sm flex-col gap-3 sm:flex-row">
                    {canStart && (
                      <Button
                        onClick={() => void startSession(language, consentAccepted)}
                        className="h-14 flex-1 rounded-none bg-black px-6 text-xs font-bold uppercase tracking-[0.16em] text-white hover:bg-red-600"
                      >
                        <PhoneCall className="size-4" />
                        Start simulation
                      </Button>
                    )}
                    {isActive && phase !== "ending" && (
                      <Button
                        onClick={() => void endSession()}
                        className="h-14 flex-1 rounded-none bg-red-600 px-6 text-xs font-bold uppercase tracking-[0.16em] text-white hover:bg-black"
                      >
                        <PhoneOff className="size-4" />
                        End call
                      </Button>
                    )}
                    {canRetry && (
                      <Button
                        onClick={() => void retryReadiness()}
                        variant="outline"
                        className="h-14 flex-1 rounded-none border-black px-6 text-xs font-bold uppercase tracking-[0.16em]"
                      >
                        <RefreshCw className="size-4" />
                        Check again
                      </Button>
                    )}
                  </div>
                </div>

                <div className="grid border-t border-black bg-[#f1f1ed] md:border-l md:border-t-0">
                  <div className="flex flex-col justify-between border-b border-black p-5">
                    <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-500">
                      Call duration
                    </span>
                    <span className="mt-4 font-mono text-3xl font-semibold tabular-nums">
                      {formatDuration(elapsedSeconds)}
                    </span>
                    <span className="mt-1 font-mono text-[10px] text-neutral-500">
                      LIMIT {formatDuration(maxCallSeconds)}
                    </span>
                  </div>
                  <div className="flex flex-col justify-between border-b border-black p-5">
                    <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-neutral-500">
                      Language
                    </span>
                    <span className="mt-4 break-all font-mono text-xs font-medium">
                      {language === "en" ? "ENGLISH" : "BAHASA MELAYU"}
                    </span>
                  </div>
                  <div className="flex items-end p-5">
                    <div>
                      <ShieldCheck className="size-6" strokeWidth={1.5} />
                      <p className="mt-3 text-xs font-semibold uppercase tracking-[0.1em]">
                        Simulation data
                      </p>
                      <p className="mt-2 text-xs leading-relaxed text-neutral-600">
                        Voice providers process audio and generated speech. Finalized simulation records may be retained for up to 24 hours.
                      </p>
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-start gap-3 border border-black bg-white p-4">
                <div className="mt-0.5 size-2 shrink-0 bg-red-600" />
                <p className="font-mono text-[10px] uppercase leading-relaxed tracking-[0.12em] text-neutral-600">
                  Training simulation only. This is not an official emergency channel. For a real emergency, call 999 immediately.
                </p>
              </div>
            </div>
          </div>
        </section>
      </div>

      {!consentAccepted && (
        <div className="fixed inset-0 z-[100] grid place-items-center overflow-y-auto bg-black/80 p-4 sm:p-8">
          <section
            ref={consentDialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="simulation-consent-title"
            onKeyDown={keepFocusInConsent}
            className="w-full max-w-2xl border border-black bg-white"
          >
            <div className="bg-red-600 px-6 py-4 text-white">
              <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.22em]">
                Required acknowledgement
              </p>
            </div>
            <div className="p-6 sm:p-9">
              <h1
                ref={consentTitleRef}
                id="simulation-consent-title"
                tabIndex={-1}
                className="text-3xl font-black uppercase tracking-[-0.04em] sm:text-4xl"
              >
                Voice training simulation
              </h1>
              <p className="mt-4 border-l-4 border-red-600 pl-4 text-sm font-semibold leading-relaxed">
                This prototype is for training and evaluation only. It is not an official emergency service and must not be used for a real emergency.
              </p>
              <div className="mt-6 space-y-3 text-sm leading-relaxed text-neutral-600">
                <p>
                  By continuing, you consent to microphone audio being processed by third-party speech and voice providers during this simulation.
                </p>
                <p>
                  Finalized simulation call records may be retained for up to 24 hours. Provider-side processing is governed by each provider&apos;s data-handling terms.
                </p>
              </div>
              <label className="mt-7 block">
                <span className="font-mono text-[10px] font-bold uppercase tracking-[0.18em]">
                  Simulation language
                </span>
                <select
                  value={language}
                  onChange={(event) => setLanguage(event.target.value as VoiceLanguage)}
                  className="mt-2 h-12 w-full border border-black bg-white px-3 text-sm font-bold uppercase outline-none focus:ring-2 focus:ring-black"
                >
                  <option value="en">English</option>
                  <option value="ms">Bahasa Melayu</option>
                </select>
              </label>
              <div className="mt-7 grid gap-3 sm:grid-cols-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => window.location.assign("/login")}
                  className="h-14 rounded-none border-black text-xs font-bold uppercase tracking-[0.16em]"
                >
                  Decline and leave
                </Button>
                <Button
                  type="button"
                  onClick={() => setConsentAccepted(true)}
                  className="h-14 rounded-none bg-black text-xs font-bold uppercase tracking-[0.16em] hover:bg-red-600"
                >
                  <ShieldCheck className="size-4" />
                  I understand and consent
                </Button>
              </div>
              <p className="mt-4 text-center font-mono text-[9px] uppercase tracking-[0.12em] text-neutral-500">
                No microphone permission or session is requested before acceptance.
              </p>
            </div>
          </section>
        </div>
      )}
    </main>
  );
}
