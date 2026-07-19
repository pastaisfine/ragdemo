"use client";

import { Clock, MapPin } from "lucide-react";
import { useEffect, useState } from "react";

import { IntelligencePanel } from "@/components/dashboard/IntelligencePanel";
import { MapView } from "@/components/dashboard/MapView";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useDispatchStream } from "@/hooks/useDispatchStream";
import { cn } from "@/lib/utils";

function age(timestamp: string, now: number) {
  const seconds = Math.max(0, Math.floor((now - new Date(timestamp).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

export function Dashboard() {
  const {
    incidents,
    selectedIncidentId,
    selectIncident,
    detail,
    streamStatus,
    error,
    stopping,
    stopAgent,
    archiveStatus,
    archiveIncident,
  } = useDispatchStream();
  const [now, setNow] = useState(() => Date.now());
  const selectedDetail = detail?.incident.id === selectedIncidentId ? detail : null;

  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(interval);
  }, []);

  const reportedLocation = selectedDetail?.incident.caller_reported_location;
  const activeCount = incidents.filter((incident) => incident.status === "active").length;

  return (
    <div className="grid min-h-[calc(100vh-64px)] grid-cols-1 xl:h-[calc(100vh-64px)] xl:grid-cols-[320px_minmax(320px,1fr)_380px]">
      <aside className="z-10 flex max-h-[520px] flex-col overflow-hidden border-b border-black bg-white xl:h-full xl:max-h-none xl:border-b-0 xl:border-r">
        <div className="flex shrink-0 items-center justify-between border-b border-black bg-black p-4 text-white">
          <h2 className="text-sm font-bold uppercase tracking-widest">Incident Queue</h2>
          <span className="bg-white px-2 py-0.5 text-[10px] font-bold text-black">
            {activeCount} ACTIVE
          </span>
        </div>

        {error && (
          <div className="border-b border-black bg-amber-50 p-3 text-xs">{error}</div>
        )}

        <ScrollArea className="flex-1">
          <div className="divide-y divide-black/10">
            {!incidents.length && (
              <p className="p-8 text-center font-mono text-xs uppercase text-gray-400">
                No recent incidents
              </p>
            )}
            {incidents.map((incident) => {
              const selected = selectedIncidentId === incident.id;
              const selectedLocation = selected ? reportedLocation : null;
              return (
                <button
                  type="button"
                  key={incident.id}
                  onClick={() => selectIncident(incident.id)}
                  className={cn(
                    "block w-full p-5 text-left transition-colors",
                    selected ? "bg-black text-white" : "bg-white text-black hover:bg-gray-100"
                  )}
                >
                  <div className="mb-3 flex items-start justify-between gap-3">
                    <span className={cn("break-all font-mono text-[10px]", selected ? "opacity-70" : "text-gray-500")}>
                      {incident.id}
                    </span>
                    <Badge
                      variant={selected ? "secondary" : "outline"}
                      className={cn("shrink-0 rounded-none font-bold uppercase", selected ? "bg-white text-black" : "border-black")}
                    >
                      {incident.status}
                    </Badge>
                  </div>
                  <h3 className="text-sm font-bold uppercase">
                    {incident.sop_id ? `SOP ${incident.sop_id}` : "Classification pending"}
                  </h3>
                  <div className={cn("mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 font-mono text-[10px]", selected ? "opacity-90" : "text-gray-500")}>
                    <span className="flex items-center gap-1.5"><Clock className="size-3.5" /> {age(incident.created_at, now)}</span>
                    <span className="flex min-w-0 items-center gap-1.5"><MapPin className="size-3.5 shrink-0" /> <span className="truncate">{selectedLocation || "Location unknown"}</span></span>
                  </div>
                </button>
              );
            })}
          </div>
        </ScrollArea>
        <div className="shrink-0 border-t border-black bg-gray-100 p-3 font-mono text-[10px] uppercase tracking-widest text-gray-500">
          Showing {incidents.length} recent incident{incidents.length === 1 ? "" : "s"}
        </div>
      </aside>

      <MapView incident={selectedDetail?.incident ?? null} />

      <IntelligencePanel
        detail={selectedDetail}
        streamStatus={streamStatus}
        stopping={stopping}
        onStop={stopAgent}
        archiveStatus={archiveStatus}
        onArchive={archiveIncident}
      />
    </div>
  );
}
