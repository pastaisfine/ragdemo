"use client";

import { BookOpen, Radio, Save, ShieldAlert, Square } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { ArchiveStatus, StreamStatus } from "@/hooks/useDispatchStream";
import type { DispatcherIncidentDetail } from "@/types/voice";

function formatTime(timestamp: string) {
  return new Date(timestamp).toLocaleTimeString("en-MY", {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

interface IntelligencePanelProps {
  detail: DispatcherIncidentDetail | null;
  streamStatus: StreamStatus;
  stopping: boolean;
  onStop: () => Promise<void>;
  archiveStatus: ArchiveStatus;
  onArchive: () => Promise<void>;
}

export function IntelligencePanel({
  detail,
  streamStatus,
  stopping,
  onStop,
  archiveStatus,
  onArchive,
}: IntelligencePanelProps) {
  const latestRetrieval = detail?.retrieval_attempts.at(-1) ?? null;
  const isActive = detail?.incident.status === "active";

  function confirmStop() {
    if (window.confirm("Stop the AI agent for this incident? This cannot be resumed.")) {
      void onStop();
    }
  }

  function confirmArchive() {
    if (window.confirm("Save this terminal incident's structured fields to Supabase?")) {
      void onArchive();
    }
  }

  const archiveLabel =
    archiveStatus === "archiving"
      ? "Saving to Supabase"
      : archiveStatus === "archived"
        ? "Saved to Supabase"
        : archiveStatus === "error"
          ? "Save failed - retry"
          : "Save to Supabase";

  return (
    <aside className="z-10 flex min-h-[620px] flex-col border-t border-black bg-white xl:h-full xl:min-h-0 xl:border-l xl:border-t-0">
      <section className="shrink-0 border-b border-black p-5 sm:p-6">
        <div className="mb-5 flex items-center justify-between">
          <h2 className="text-xs font-bold uppercase tracking-widest">Incident Intelligence</h2>
          <span role="status" aria-live="polite" className="flex items-center gap-2 font-mono text-[10px] uppercase">
            <span className={cn("size-2", streamStatus === "live" ? "bg-emerald-500" : "animate-pulse bg-amber-400")} />
            {streamStatus}
          </span>
        </div>
        <div className="flex items-end justify-between gap-4">
          <div className="min-w-0">
            <p className="truncate text-2xl font-bold tracking-tighter uppercase">
              {latestRetrieval?.status ?? "No retrieval"}
            </p>
            <p className="mt-2 font-mono text-[10px] uppercase text-gray-500">
              {latestRetrieval
                ? `Attempt ${latestRetrieval.attempt} / ${latestRetrieval.selected_sop_id ?? "No SOP selected"}`
                : "Select an incident to inspect"}
            </p>
          </div>
          <Badge variant="outline" className="rounded-none border-black text-[10px] font-bold uppercase">
            {detail?.incident.status ?? "none"}
          </Badge>
        </div>
        {isActive && (
          <Button
            variant="outline"
            disabled={stopping}
            onClick={confirmStop}
            className="mt-5 h-10 w-full rounded-none border-red-600 text-xs font-bold uppercase tracking-widest text-red-700 hover:bg-red-600 hover:text-white"
          >
            <Square className="size-3" /> {stopping ? "Stopping agent" : "Stop agent"}
          </Button>
        )}
        {detail && !isActive && (
          <Button
            variant="outline"
            disabled={archiveStatus === "archiving" || archiveStatus === "archived"}
            onClick={confirmArchive}
            className="mt-5 h-10 w-full rounded-none border-black text-xs font-bold uppercase tracking-widest"
          >
            <Save className="size-3" /> {archiveLabel}
          </Button>
        )}
      </section>

      <section className="flex min-h-0 flex-1 flex-col">
        <div className="flex shrink-0 items-center justify-between border-b border-black bg-gray-100 px-5 py-3 sm:px-6">
          <h3 className="text-[11px] font-bold uppercase tracking-widest">Final turns</h3>
          <span className="flex items-center gap-2 font-mono text-[10px] uppercase text-gray-500">
            <Radio className="size-3" /> {detail?.incident.id.slice(0, 8) ?? "No incident"}
          </span>
        </div>
        <div className="flex max-h-80 min-h-48 flex-1 flex-col gap-5 overflow-y-auto bg-[#fcfcfc] p-5 font-mono text-xs leading-relaxed sm:p-6 xl:max-h-none">
          {!detail?.final_turns.length && (
            <p className="my-auto text-center text-gray-400">No finalized turns recorded.</p>
          )}
          {detail?.final_turns.map((turn) => (
            <div className="grid grid-cols-[68px_1fr] gap-3" key={turn.id}>
              <div>
                <span className="block font-bold uppercase text-black">[{turn.role}]</span>
                <span className="text-[9px] text-gray-400">{formatTime(turn.created_at)}</span>
              </div>
              <span className="break-words text-gray-700">{turn.content}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="shrink-0 border-t border-black p-5 sm:p-6">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-widest">Recorded Actions</h3>
          <ShieldAlert className="size-4" />
        </div>
        {!detail?.actions.length ? (
          <p className="text-xs text-gray-500">No actions recorded for this incident.</p>
        ) : (
          <div className="max-h-36 space-y-2 overflow-y-auto">
            {detail.actions.map((action) => (
              <div key={action.id} className="flex justify-between gap-3 border border-black p-2 font-mono text-[10px] uppercase">
                <span className="truncate">{action.action_type}</span>
                <span className="font-bold">{action.status}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="shrink-0 border-t border-black bg-black p-5 text-white sm:p-6">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-widest">Selected SOP</h3>
          <BookOpen className="size-4" />
        </div>
        <p className="text-xl font-bold tracking-tight">
          {detail?.incident.sop_id ?? "No SOP selected"}
        </p>
      </section>
    </aside>
  );
}
