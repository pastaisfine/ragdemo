export type VoiceLanguage = "en" | "ms";

export interface CreateSessionRequest {
  language: VoiceLanguage;
  consent: {
    accepted: true;
    version: "training-v1";
  };
}

export interface CreateSessionResponse {
  incident_id: string;
  session_id: string;
  expires_at: string;
  status: string;
}

export interface CallerSessionStatus {
  session_id: string;
  status: string;
  created_at: string;
  updated_at: string;
  expires_at: string;
}

export interface SocketTicketResponse {
  url: string;
  expires_at: string;
}

export interface VoiceReadinessResponse {
  ready: boolean;
  missing: string[];
  persistence_ready: boolean;
  issues: string[];
  assemblyai_model: string;
  cartesia_model: string;
}

export type VoiceServerMessage =
  | { type: "voice.connecting" }
  | {
      type: "voice.connected";
      input_sample_rate: number;
      output_sample_rate: number;
      max_call_seconds: number;
    }
  | { type: "voice.listening"; listening_epoch: number }
  | { type: "voice.processing"; listening_epoch: number }
  | { type: "tts.started"; playback_id: string }
  | { type: "tts.ended"; playback_id: string }
  | { type: "stt.connected" }
  | { type: "session.ended"; reason: string }
  | { type: "pong" }
  | { type: "voice.error"; code: string; message: string };

export interface IncidentSummary {
  id: string;
  status: string;
  sop_id: string | null;
  created_at: string;
  updated_at: string;
  expires_at: string;
}

export interface DispatcherIncident extends IncidentSummary {
  version: number;
  language: VoiceLanguage;
  closure_reason: string | null;
  caller_reported_name: string | null;
  caller_reported_location: string | null;
  caller_reported_callback: string | null;
  latitude: number | null;
  longitude: number | null;
  geocoded_address: string | null;
  normalized_location: string | null;
  location_status: string;
  location_source: string | null;
}

export interface DispatcherLocationCandidate {
  mapbox_id: string;
  name: string;
  full_address: string;
  feature_type: string;
  latitude: number;
  longitude: number;
  score: number;
}

export interface DispatcherLocationSearchResponse {
  query: string;
  candidates: DispatcherLocationCandidate[];
}

export interface ArchiveIncidentResponse {
  incident_id: string;
  status: "closed" | "killed";
  archived: true;
  created: boolean;
  archived_at: string;
  expires_at: string;
  dispatcher_subject: string;
}

export interface DispatcherTurn {
  id: string;
  role: string;
  content: string;
  created_at: string;
}

export interface DispatcherAction {
  id: string;
  idempotency_key: string;
  action_type: string;
  details: Record<string, unknown>;
  status: string;
  result: Record<string, unknown> | null;
  created_at: string;
  completed_at: string | null;
  cancelled_at: string | null;
}

export interface DispatcherRetrievalAttempt {
  id: string;
  attempt: number;
  status: string;
  selected_sop_id: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface DispatcherIncidentDetail {
  incident: DispatcherIncident;
  final_turns: DispatcherTurn[];
  actions: DispatcherAction[];
  retrieval_attempts: DispatcherRetrievalAttempt[];
}

export interface DispatchEvent {
  id: number;
  incident_id: string;
  type: string;
  timestamp: string;
  data: Record<string, unknown>;
}

export type LocationEventData = {
  latitude?: number;
  longitude?: number;
  full_address?: string;
  corrected_text?: string;
  raw_location?: string;
  reason?: string;
  status?: string;
  source?: string;
  duration_ms?: number;
};
