"use client";

import { useEffect, useRef, useState } from "react";
import mapboxgl from "mapbox-gl";

import { LoaderCircle, MapPin, Search } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type {
  DispatcherIncident,
  DispatcherLocationCandidate,
  DispatcherLocationSearchResponse,
} from "@/types/voice";
import { cn } from "@/lib/utils";

const MAPBOX_TOKEN = process.env.NEXT_PUBLIC_MAPBOX_TOKEN ?? "";
const STREETS_STYLE = "mapbox://styles/mapbox/standard";
const SATELLITE_STYLE = "mapbox://styles/mapbox/standard-satellite";

type MapMode = "streets" | "satellite";

function isDaytime(date = new Date()): boolean {
  const hour = date.getHours();
  return hour >= 6 && hour < 18;
}

interface MapViewProps {
  incident: DispatcherIncident | null;
}

export function MapView({ incident }: MapViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<mapboxgl.Map | null>(null);
  const markerRef = useRef<mapboxgl.Marker | null>(null);
  const [mode, setMode] = useState<MapMode>("streets");
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [candidates, setCandidates] = useState<DispatcherLocationCandidate[]>([]);
  const [searching, setSearching] = useState(false);
  const [selectingId, setSelectingId] = useState<string | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const appliedStyleRef = useRef<string>(STREETS_STYLE);

  const hasCoords =
    incident != null &&
    typeof incident.latitude === "number" &&
    typeof incident.longitude === "number";
  const latitude = incident?.latitude ?? null;
  const longitude = incident?.longitude ?? null;
  const confirmedAddress = incident?.geocoded_address ?? null;

  useEffect(() => {
    setQuery(incident?.caller_reported_location ?? "");
    setCandidates([]);
    setSearchError(null);
  }, [incident?.id]);

  // Initialize the map once.
  useEffect(() => {
    if (!MAPBOX_TOKEN || !containerRef.current || mapRef.current) return;

    const container = containerRef.current;
    let map: mapboxgl.Map | null = null;
    let frameId: number | null = null;
    let loadTimer: number | null = null;
    let disposed = false;

    const onLoad = () => {
      if (disposed || !map) return;
      if (loadTimer !== null) window.clearTimeout(loadTimer);
      map.resize();
      setLoadError(null);
      setReady(true);
    };
    const onError = (event: mapboxgl.ErrorEvent) => {
      if (disposed) return;
      const message =
        typeof event.error?.message === "string"
          ? event.error.message
          : "Map failed to load.";
      setLoadError(message);
    };

    const initialize = () => {
      frameId = null;
      if (disposed || map || mapRef.current) return;
      const bounds = container.getBoundingClientRect();
      if (bounds.width <= 0 || bounds.height <= 0) return;

      try {
        if (!mapboxgl.supported()) {
          setLoadError(
            "WebGL is unavailable. Enable browser hardware acceleration to display the map."
          );
          return;
        }
        mapboxgl.accessToken = MAPBOX_TOKEN;
        map = new mapboxgl.Map({
          container,
          style: STREETS_STYLE,
          center: [101.6921, 3.1388],
          zoom: 4,
          attributionControl: false,
        });
        mapRef.current = map;
        appliedStyleRef.current = STREETS_STYLE;
        map.once("load", onLoad);
        map.on("error", onError);
        loadTimer = window.setTimeout(() => {
          if (!disposed && !map?.loaded()) {
            setLoadError(
              "Map style did not finish loading. Check browser network or content-blocking settings."
            );
          }
        }, 12_000);
      } catch (cause) {
        setLoadError(
          cause instanceof Error ? cause.message : "Map initialization failed."
        );
      }
    };

    const resizeObserver = new ResizeObserver(() => {
      if (map) {
        map.resize();
      } else if (frameId === null) {
        frameId = window.requestAnimationFrame(initialize);
      }
    });
    resizeObserver.observe(container);
    frameId = window.requestAnimationFrame(initialize);

    return () => {
      disposed = true;
      resizeObserver.disconnect();
      if (frameId !== null) window.cancelAnimationFrame(frameId);
      if (loadTimer !== null) window.clearTimeout(loadTimer);
      if (map) {
        map.off("error", onError);
        map.remove();
      }
      if (mapRef.current === map) mapRef.current = null;
    };
  }, []);

  // Apply day/night light preset on the streets style.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || mode !== "streets") return;
    try {
      map.setConfigProperty("basemap", "lightPreset", isDaytime() ? "day" : "night");
    } catch {
      // Older GL versions ignore config before style fully loads.
    }
  }, [ready, mode]);

  // Switch between streets and satellite styles.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready) return;
    const target = mode === "satellite" ? SATELLITE_STYLE : STREETS_STYLE;
    if (appliedStyleRef.current !== target) {
      appliedStyleRef.current = target;
      map.setStyle(target);
    }
  }, [mode, ready]);

  // Fly to confirmed coordinates and drop a marker.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !hasCoords || latitude == null || longitude == null) return;
    map.flyTo({ center: [longitude, latitude], zoom: 16, speed: 1.2, essential: true });
    if (markerRef.current) markerRef.current.remove();
    const popup = new mapboxgl.Popup({ offset: 24 }).setText(
      confirmedAddress ?? incident?.caller_reported_location ?? "Caller location"
    );
    markerRef.current = new mapboxgl.Marker({ color: "#dc2626" })
      .setLngLat([longitude, latitude])
      .setPopup(popup)
      .addTo(map);
  }, [ready, hasCoords, latitude, longitude, confirmedAddress, incident?.caller_reported_location]);

  const warning =
    incident?.location_status === "normalizing"
      ? "Normalizing location"
      : incident?.location_status === "needs_confirmation"
        ? "Awaiting caller confirmation"
        : incident?.location_status === "needs_repeat"
          ? "Location repeat required"
          : incident?.location_status === "provider_unavailable"
            ? "Location service unavailable"
            : incident?.location_status === "unresolved"
              ? "Location unresolved"
              : !hasCoords
                ? incident?.caller_reported_location
                  ? "Location unverified"
                  : "No location reported"
                : null;

  async function searchLocations() {
    if (!incident || query.trim().length < 2 || searching) return;
    setSearching(true);
    setSearchError(null);
    try {
      const response = await fetch(
        `/api/dispatch/incidents/${encodeURIComponent(incident.id)}/locations/search?q=${encodeURIComponent(query.trim())}`,
        { cache: "no-store" }
      );
      const body = (await response.json()) as DispatcherLocationSearchResponse & {
        detail?: string;
      };
      if (!response.ok) throw new Error(body.detail ?? "Location search failed.");
      setCandidates(body.candidates);
      if (!body.candidates.length) setSearchError("No Malaysian locations found.");
    } catch (cause) {
      setCandidates([]);
      setSearchError(cause instanceof Error ? cause.message : "Location search failed.");
    } finally {
      setSearching(false);
    }
  }

  async function selectCandidate(candidate: DispatcherLocationCandidate) {
    if (!incident || selectingId) return;
    setSelectingId(candidate.mapbox_id);
    setSearchError(null);
    try {
      const response = await fetch(
        `/api/dispatch/incidents/${encodeURIComponent(incident.id)}/locations/select`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            query: query.trim(),
            mapbox_id: candidate.mapbox_id,
            idempotency_key: crypto.randomUUID(),
          }),
        }
      );
      if (!response.ok) {
        const body = (await response.json()) as { detail?: string };
        throw new Error(body.detail ?? "Location selection failed.");
      }
      setCandidates([]);
    } catch (cause) {
      setSearchError(cause instanceof Error ? cause.message : "Location selection failed.");
    } finally {
      setSelectingId(null);
    }
  }

  return (
    <section className="relative min-h-[440px] min-w-0 overflow-hidden bg-[#deded8] xl:h-full">
      <div ref={containerRef} className="absolute inset-0 h-full w-full" aria-hidden="true" />

      {!MAPBOX_TOKEN && (
        <div className="absolute inset-0 grid place-items-center p-6 text-center">
          <div className="max-w-md border border-black bg-white p-7 shadow-sm">
            <MapPin className="mx-auto size-10" strokeWidth={1.25} />
            <p className="mt-5 font-mono text-[10px] font-bold uppercase tracking-[0.22em] text-gray-500">
              Map unavailable
            </p>
            <h2 className="mt-2 text-3xl font-black uppercase tracking-[-0.04em]">
              Token missing
            </h2>
            <p className="mt-4 text-sm leading-relaxed text-gray-600">
              Set NEXT_PUBLIC_MAPBOX_TOKEN in .env.local to enable the live map.
            </p>
          </div>
        </div>
      )}

      {MAPBOX_TOKEN && loadError && (
        <div className="absolute inset-x-0 bottom-0 z-30 bg-red-600 px-4 py-2 text-center font-mono text-[10px] uppercase text-white">
          {loadError}
        </div>
      )}

      {MAPBOX_TOKEN && !ready && !loadError && (
        <div className="pointer-events-none absolute inset-0 z-10 grid place-items-center">
          <div className="flex items-center gap-2 border border-black bg-white px-4 py-2 font-mono text-[10px] font-bold uppercase tracking-widest shadow-sm">
            <LoaderCircle className="size-3.5 animate-spin" />
            Loading map
          </div>
        </div>
      )}

      <div className="absolute left-4 top-4 max-w-[min(480px,calc(100%-2rem))] border border-black bg-white p-3 shadow-sm">
        <span className="flex items-center gap-2 font-mono text-xs font-bold uppercase">
          <MapPin className="size-3.5" />
          {hasCoords
            ? (incident?.geocoded_address ?? incident?.caller_reported_location ?? "Located")
            : "Coordinates unavailable"}
        </span>
        <dl className="mt-2 grid gap-1 font-mono text-[10px]">
          <div><dt className="inline text-gray-500">Caller: </dt><dd className="inline">{incident?.caller_reported_location ?? "-"}</dd></div>
          <div><dt className="inline text-gray-500">Normalized: </dt><dd className="inline">{incident?.normalized_location ?? "-"}</dd></div>
          <div><dt className="inline text-gray-500">Confirmed: </dt><dd className="inline">{incident?.geocoded_address ?? "-"}</dd></div>
          <div><dt className="inline text-gray-500">Source: </dt><dd className="inline uppercase">{incident?.location_source ?? "-"}</dd></div>
        </dl>
      </div>

      {warning && (
        <div className="absolute right-4 top-4 border border-amber-500 bg-amber-50 px-3 py-1.5 shadow-sm">
          <span className="font-mono text-[10px] font-bold uppercase tracking-widest text-amber-700">
            {warning}
          </span>
        </div>
      )}

      {MAPBOX_TOKEN && (
        <div className="absolute bottom-4 left-4 flex border border-black bg-white shadow-sm">
          <button
            type="button"
            onClick={() => setMode("streets")}
            className={cn(
              "px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-widest transition-colors",
              mode === "streets" ? "bg-black text-white" : "text-black hover:bg-gray-100"
            )}
          >
            Streets
          </button>
          <button
            type="button"
            onClick={() => setMode("satellite")}
            className={cn(
              "border-l border-black px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-widest transition-colors",
              mode === "satellite" ? "bg-black text-white" : "text-black hover:bg-gray-100"
            )}
          >
            Satellite
          </button>
        </div>
      )}

      {incident?.status === "active" && (
        <div className="absolute bottom-4 right-4 w-[min(360px,calc(100%-2rem))] border border-black bg-white p-3 shadow-sm">
          <p className="font-mono text-[10px] font-bold uppercase tracking-widest">
            Dispatcher location search
          </p>
          <div className="mt-2 flex gap-2">
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") void searchLocations();
              }}
              placeholder="Search Malaysian POI or address"
              className="h-9 rounded-none border-black text-xs"
            />
            <Button
              type="button"
              onClick={() => void searchLocations()}
              disabled={searching || query.trim().length < 2}
              className="h-9 rounded-none bg-black px-3 text-white"
            >
              {searching ? <LoaderCircle className="size-4 animate-spin" /> : <Search className="size-4" />}
            </Button>
          </div>
          {searchError && <p className="mt-2 text-xs text-red-700">{searchError}</p>}
          {!!candidates.length && (
            <div className="mt-2 max-h-44 overflow-y-auto border border-black">
              {candidates.map((candidate) => (
                <button
                  type="button"
                  key={candidate.mapbox_id}
                  disabled={selectingId !== null}
                  onClick={() => void selectCandidate(candidate)}
                  className="block w-full border-b border-black/20 p-2 text-left last:border-b-0 hover:bg-gray-100 disabled:opacity-60"
                >
                  <span className="block text-xs font-bold">{candidate.name}</span>
                  <span className="block font-mono text-[9px] text-gray-500">
                    {selectingId === candidate.mapbox_id ? "Confirming..." : candidate.full_address}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
