import type { Device } from "./types";

export function hms(seconds: number | null | undefined): string {
  const total = Math.max(0, Math.round(seconds ?? 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const mm = h ? String(m).padStart(2, "0") : String(m);
  return `${h ? `${h}:` : ""}${mm}:${String(s).padStart(2, "0")}`;
}

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "never";
  const seconds = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (seconds < 45) return "just now";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function clockTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

/** A laptop counts as on when it checked in during the last 2 minutes (it does every 30 s). */
export function isOnline(device: Device | undefined, now = Date.now()): boolean {
  if (!device?.last_seen) return false;
  return now - new Date(device.last_seen).getTime() < 120_000;
}

/** Remaining time from progress so far, or null while it's too early to say. */
export function eta(startedAt: string | null, progress: number, now = Date.now()): number | null {
  if (!startedAt || progress < 0.08 || progress >= 1) return null;
  const elapsed = (now - new Date(startedAt).getTime()) / 1000;
  return Math.max(0, (elapsed / progress) * (1 - progress));
}

/** Rough wait before the laptop starts: about 1.5 min per clip plus finding the moments. */
export function estimateMinutes(clips: number, captions: boolean): number {
  return Math.round(3 + clips * (captions ? 1.6 : 1.3));
}

const YT_ID = /(?:youtu\.be\/|youtube(?:-nocookie)?\.com\/(?:watch\?(?:.*&)?v=|shorts\/|live\/|embed\/|v\/))([\w-]{11})/i;

export function youtubeId(link: string): string | null {
  const match = link.trim().match(YT_ID);
  return match ? match[1] : null;
}

export function isLink(text: string): boolean {
  return /^https?:\/\/\S+$/i.test(text.trim());
}

/** A video file on the laptop, like C:\\Users\\you\\Videos\\stream.mp4 */
export function isLaptopFile(text: string): boolean {
  const t = text.trim().replace(/^"(.*)"$/, "$1");
  return /^[a-z]:[\\/]/i.test(t) || /^\\\\/.test(t) || /^(\/|~\/)/.test(t);
}

export function isSource(text: string): boolean {
  return isLink(text) || isLaptopFile(text);
}

export function thumbnailFor(source: string): string | null {
  const id = youtubeId(source);
  return id ? `https://i.ytimg.com/vi/${id}/hqdefault.jpg` : null;
}
