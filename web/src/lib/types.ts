export type JobStatus = "queued" | "running" | "done" | "failed" | "cancelled";

export interface MomentMapData {
  duration: number;
  bins: number;
  score: number[];
  signals: Record<string, number[]>;
}

export interface VideoInfo {
  kind?: "youtube" | "file";
  id?: string;
  url?: string | null;
  title?: string;
  channel?: string | null;
  duration?: number;
  thumbnail?: string | null;
}

export interface Checkpoints {
  steps: { key: string; label: string; state: "waiting" | "running" | "done" | "skipped" | "failed" | "stopped"; detail?: string }[];
  clips: {
    n: number;
    state: "waiting" | "running" | "done" | "failed" | "stopped";
    stage?: "download" | "captions" | "render" | "save";
    pct?: number;
    start?: number;
    end?: number;
  }[];
  total: number;
  current: number;
}

export interface ClipSettings {
  whose?: "own" | "other";
  webcam?: string | null;
  clips: number;
  min_len: number;
  max_len: number;
  aspect: "9:16" | "1:1" | "16:9";
  crop: "frame" | "center" | "face" | "fit";
  captions: boolean;
  caption_pos: "lower" | "middle" | "upper";
  caption_size: number;
  use_audio: boolean;
  llm: "none" | "groq" | "gemini";
  language?: string | null;
  start?: number;
  end?: number;
}

export interface Job {
  id: string;
  created_at: string;
  kind: "clips" | "recut";
  source: string;
  settings: Partial<ClipSettings>;
  status: JobStatus;
  stage: string | null;
  progress: number;
  message: string | null;
  device_id: string | null;
  cancel_requested: boolean;
  video: VideoInfo | null;
  moment_map: MomentMapData | null;
  checkpoints: Checkpoints | null;
  notes: string[] | null;
  error: string | null;
  drive_folder_link: string | null;
  parent_clip: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface Clip {
  id: string;
  job_id: string;
  number: number;
  title: string | null;
  reasons: string[];
  start_s: number;
  end_s: number;
  score: number | null;
  transcript: string | null;
  link: string | null;
  drive_file_id: string | null;
  drive_link: string | null;
  saved_path: string | null;
  status: "new" | "kept" | "skipped";
  trashed: boolean;
  replaced_by: string | null;
}

export interface DeviceStatus {
  cpu?: number;
  ram?: number;
  ram_free_gb?: number;
  disk_free_gb?: number;
  yt_dlp?: string | null;
  clipper?: string;
  os?: string;
  busy?: string | null;
  stage?: string | null;
  ffmpeg?: boolean;
  deno?: boolean;
  drive?: { mode: "api" | "folder"; connected: boolean | null; message: string };
  battery?: { percent: number; plugged: boolean };
}

export interface Device {
  id: string;
  name: string;
  created_at: string;
  last_seen: string | null;
  status: DeviceStatus;
  enabled: boolean;
}

export interface AppSettings {
  id: number;
  defaults: Partial<ClipSettings>;
  llm_provider: "none" | "groq" | "gemini";
  llm_key: string | null;
}

export const DEFAULT_SETTINGS: ClipSettings = {
  clips: 8,
  min_len: 20,
  max_len: 60,
  aspect: "9:16",
  crop: "frame",
  captions: true,
  caption_pos: "lower",
  caption_size: 80,
  use_audio: true,
  llm: "none",
};
