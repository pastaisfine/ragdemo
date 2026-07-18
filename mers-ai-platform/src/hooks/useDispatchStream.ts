"use client";

import { useEffect, useRef, useState } from "react";

import type {
  DispatchEvent,
  ArchiveIncidentResponse,
  DispatcherIncidentDetail,
  IncidentSummary,
} from "@/types/voice";

export type StreamStatus = "connecting" | "live" | "reconnecting" | "unauthorized";
export type ArchiveStatus = "idle" | "archiving" | "archived" | "error";
const CURSOR_STORAGE_KEY = "mers.dispatch.cursor";

async function responseError(response: Response, fallback: string) {
  try {
    const body = (await response.json()) as { detail?: string };
    return body.detail ?? fallback;
  } catch {
    return fallback;
  }
}

export function useDispatchStream() {
  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  const [detail, setDetail] = useState<DispatcherIncidentDetail | null>(null);
  const [streamStatus, setStreamStatus] = useState<StreamStatus>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [archiveStates, setArchiveStates] = useState<Record<string, ArchiveStatus>>({});
  const selectedIdRef = useRef<string | null>(null);
  const incidentsGenerationRef = useRef(0);
  const detailGenerationRef = useRef(0);

  selectedIdRef.current = selectedIncidentId;

  async function loadIncidents(signal?: AbortSignal) {
    const generation = ++incidentsGenerationRef.current;
    const response = await fetch("/api/dispatch/incidents?limit=100", {
      cache: "no-store",
      signal,
    });
    if (!response.ok) {
      if (generation !== incidentsGenerationRef.current) return;
      const message = await responseError(response, "Incidents unavailable.");
      if (generation !== incidentsGenerationRef.current) return;
      throw new Error(message);
    }
    const nextIncidents = (await response.json()) as IncidentSummary[];
    if (signal?.aborted || generation !== incidentsGenerationRef.current) return;
    setIncidents(nextIncidents);
    setSelectedIncidentId((current) => {
      if (current && nextIncidents.some((incident) => incident.id === current)) return current;
      return nextIncidents[0]?.id ?? null;
    });
  }

  async function loadDetail(id: string, signal?: AbortSignal) {
    const generation = ++detailGenerationRef.current;
    const response = await fetch(`/api/dispatch/incidents/${encodeURIComponent(id)}`, {
      cache: "no-store",
      signal,
    });
    if (!response.ok) {
      if (generation !== detailGenerationRef.current) return;
      const message = await responseError(response, "Incident detail unavailable.");
      if (generation !== detailGenerationRef.current) return;
      throw new Error(message);
    }
    const nextDetail = (await response.json()) as DispatcherIncidentDetail;
    if (
      !signal?.aborted &&
      generation === detailGenerationRef.current &&
      selectedIdRef.current === id &&
      nextDetail.incident.id === id
    ) {
      setDetail(nextDetail);
    }
  }

  useEffect(() => {
    if (!selectedIncidentId) {
      setDetail(null);
      return;
    }
    const controller = new AbortController();
    detailGenerationRef.current += 1;
    setDetail(null);
    void loadDetail(selectedIncidentId, controller.signal).catch((cause) => {
      if (!(cause instanceof DOMException && cause.name === "AbortError")) {
        setError(cause instanceof Error ? cause.message : "Incident detail unavailable.");
      }
    });
    return () => controller.abort();
  }, [selectedIncidentId]);

  useEffect(() => {
    const controller = new AbortController();
    const seen = new Set<number>();
    const pendingIncidentIds = new Set<string>();
    let cursor = 0;
    try {
      const storedCursor = Number.parseInt(sessionStorage.getItem(CURSOR_STORAGE_KEY) ?? "0", 10);
      if (Number.isInteger(storedCursor) && storedCursor >= 0) cursor = storedCursor;
    } catch {
      // Storage can be unavailable in privacy-restricted browser contexts.
    }
    let refreshPromise: Promise<void> | null = null;

    function updateCursor(id: number) {
      cursor = Math.max(cursor, id);
      try {
        sessionStorage.setItem(CURSOR_STORAGE_KEY, String(cursor));
      } catch {
        // The in-memory cursor still protects this connection from replay.
      }
    }

    function queueRefresh(incidentId: string) {
      pendingIncidentIds.add(incidentId);
      if (refreshPromise) return;
      refreshPromise = (async () => {
        while (pendingIncidentIds.size && !controller.signal.aborted) {
          const affected = new Set(pendingIncidentIds);
          pendingIncidentIds.clear();
          await loadIncidents(controller.signal);
          const selected = selectedIdRef.current;
          if (selected && affected.has(selected)) {
            await loadDetail(selected, controller.signal);
          }
        }
      })()
        .catch((cause) => {
          if (!(cause instanceof DOMException && cause.name === "AbortError")) {
            setError(cause instanceof Error ? cause.message : "Incident refresh failed.");
          }
        })
        .finally(() => {
          refreshPromise = null;
          if (pendingIncidentIds.size && !controller.signal.aborted) {
            queueRefresh(pendingIncidentIds.values().next().value as string);
          }
        });
    }

    function parseEventId(block: string) {
      const idLine = block.split("\n").find((line) => line.startsWith("id:"));
      const id = Number.parseInt(idLine?.slice(3).trim() ?? "", 10);
      if (Number.isInteger(id) && id >= 0) {
        updateCursor(id);
      }
    }

    function consumeBlock(block: string) {
      const data = block
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      if (!data || data === "{}") return;
      parseEventId(block);
      let event: DispatchEvent;
      try {
        event = JSON.parse(data) as DispatchEvent;
      } catch {
        return;
      }
      if (!Number.isInteger(event.id) || seen.has(event.id)) return;
      seen.add(event.id);
      updateCursor(event.id);
      if (seen.size > 1000) {
        const oldest = seen.values().next().value;
        if (typeof oldest === "number") seen.delete(oldest);
      }
      queueRefresh(event.incident_id);
    }

    async function connect() {
      let retryDelay = 1000;
      const jitter = 0.85 + Math.random() * 0.3;
      while (!controller.signal.aborted) {
        try {
          const response = await fetch(`/api/dispatch/events?cursor=${cursor}`, {
            cache: "no-store",
            signal: controller.signal,
            headers: { Accept: "text/event-stream" },
          });
          if (response.status === 401 || response.status === 403) {
            setStreamStatus("unauthorized");
            setError(await responseError(response, "Dispatcher authorization expired."));
            return;
          }
          if (!response.ok || !response.body) {
            throw new Error(await responseError(response, "Live incident stream unavailable."));
          }
          const connectedAt = Date.now();
          setStreamStatus("live");
          setError(null);
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (!controller.signal.aborted) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer = (buffer + decoder.decode(value, { stream: true })).replace(
              /\r\n/g,
              "\n"
            );
            let boundary = buffer.indexOf("\n\n");
            while (boundary >= 0) {
              consumeBlock(buffer.slice(0, boundary));
              buffer = buffer.slice(boundary + 2);
              boundary = buffer.indexOf("\n\n");
            }
          }
          if (Date.now() - connectedAt >= 30000) retryDelay = 1000;
          if (!controller.signal.aborted) setStreamStatus("reconnecting");
        } catch (cause) {
          if (controller.signal.aborted) return;
          setStreamStatus("reconnecting");
          setError(cause instanceof Error ? cause.message : "Live incident stream unavailable.");
        }
        await new Promise<void>((resolve) => {
          const timeout = window.setTimeout(resolve, Math.round(retryDelay * jitter));
          controller.signal.addEventListener(
            "abort",
            () => {
              window.clearTimeout(timeout);
              resolve();
            },
            { once: true }
          );
        });
        retryDelay = Math.min(retryDelay * 2, 10000);
      }
    }

    void loadIncidents(controller.signal).catch((cause) => {
      if (!(cause instanceof DOMException && cause.name === "AbortError")) {
        setError(cause instanceof Error ? cause.message : "Incidents unavailable.");
      }
    });
    void connect();
    return () => controller.abort();
  }, []);

  async function stopAgent() {
    const id = selectedIdRef.current;
    if (!id || stopping) return;
    setStopping(true);
    setError(null);
    try {
      const response = await fetch(
        `/api/dispatch/incidents/${encodeURIComponent(id)}/stop-agent`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        }
      );
      if (!response.ok) throw new Error(await responseError(response, "Agent could not be stopped."));
      await Promise.all([loadIncidents(), loadDetail(id)]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Agent could not be stopped.");
    } finally {
      setStopping(false);
    }
  }

  async function archiveIncident() {
    const id = selectedIdRef.current;
    if (!id || archiveStates[id] === "archiving" || archiveStates[id] === "archived") {
      return;
    }
    setArchiveStates((current) => ({ ...current, [id]: "archiving" }));
    setError(null);
    try {
      const response = await fetch(
        `/api/dispatch/incidents/${encodeURIComponent(id)}/archive`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        }
      );
      if (!response.ok) {
        throw new Error(await responseError(response, "Incident could not be archived."));
      }
      const archived = (await response.json()) as ArchiveIncidentResponse;
      if (archived.incident_id !== id || !archived.archived) {
        throw new Error("The archive service returned an invalid response.");
      }
      setArchiveStates((current) => ({ ...current, [id]: "archived" }));
    } catch (cause) {
      setArchiveStates((current) => ({ ...current, [id]: "error" }));
      setError(cause instanceof Error ? cause.message : "Incident could not be archived.");
    }
  }

  return {
    incidents,
    selectedIncidentId,
    selectIncident: setSelectedIncidentId,
    detail: detail?.incident.id === selectedIncidentId ? detail : null,
    streamStatus,
    error,
    stopping,
    stopAgent,
    archiveStatus: selectedIncidentId
      ? (archiveStates[selectedIncidentId] ?? "idle")
      : "idle",
    archiveIncident,
  };
}
