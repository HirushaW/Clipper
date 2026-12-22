import { useId, useMemo } from "react";
import { hms } from "../lib/format";
import type { Clip, MomentMapData } from "../lib/types";

/** Signals drawn on the map, in drawing order. Colour and line style both tell them apart. */
const LINES = [
  { key: "replay", names: ["retention", "heatmap"], label: "Most replayed", color: "var(--color-replay)", dash: "6 4" },
  { key: "voice", names: ["audio", "transcript"], label: "Voice and sound", color: "var(--color-voice)", dash: "1.5 3" },
  { key: "chat", names: ["chat", "markers"], label: "Chat", color: "var(--color-chat)", dash: "" },
] as const;

const W = 1000;
const H = 120;
const TOP = 26;

function path(values: number[]): string {
  if (!values.length) return "";
  const step = values.length > 1 ? W / (values.length - 1) : W;
  return values
    .map((v, i) => `${i ? "L" : "M"}${(i * step).toFixed(1)},${(H - 6 - Math.max(0, Math.min(1, v)) * (H - TOP - 10)).toFixed(1)}`)
    .join(" ");
}

function merge(map: MomentMapData, names: readonly string[]): number[] | null {
  const series = names.map((n) => map.signals[n]).filter(Boolean) as number[][];
  if (!series.length) return null;
  const length = Math.max(...series.map((s) => s.length));
  return Array.from({ length }, (_, i) => Math.max(...series.map((s) => s[i] ?? 0)));
}

export function MomentMap({
  map,
  clips = [],
  done = false,
  onPick,
}: {
  map: MomentMapData | null;
  clips?: Pick<Clip, "id" | "number" | "start_s" | "end_s" | "status">[];
  done?: boolean;
  onPick?: (clipId: string) => void;
}) {
  const titleId = useId();
  const lines = useMemo(
    () => (map ? LINES.map((line) => ({ ...line, values: merge(map, line.names) })).filter((l) => l.values) : []),
    [map],
  );

  if (!map) {
    return (
      <div className="flex h-36 items-center rounded-lg border border-dashed border-line px-5 text-muted">
        The Moment Map appears once your laptop has read the video.
      </div>
    );
  }
  const x = (seconds: number) => (seconds / Math.max(1, map.duration)) * W;

  return (
    <figure className="m-0">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        className="block h-36 w-full rounded-lg bg-raised"
        role="img"
        aria-labelledby={titleId}
      >
        <title id={titleId}>
          {`Moment Map of the whole video (${hms(map.duration)}): ${lines.map((l) => l.label.toLowerCase()).join(", ")}. ${clips.length} clips marked.`}
        </title>
        {[0.25, 0.5, 0.75].map((f) => (
          <line key={f} x1={f * W} x2={f * W} y1={TOP} y2={H} stroke="var(--color-line)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
        ))}
        {lines.map((line) => (
          <path
            key={line.key}
            d={path(line.values!)}
            fill="none"
            stroke={line.color}
            strokeWidth="2"
            strokeDasharray={line.dash || undefined}
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
        ))}
        {clips.map((clip, index) => {
          const a = x(clip.start_s);
          const b = Math.max(a + 4, x(clip.end_s));
          const faded = clip.status === "skipped";
          return (
            <g
              key={clip.id}
              className={done ? "bracket-drop" : undefined}
              style={{ animationDelay: `${index * 60}ms`, opacity: faded ? 0.35 : 1 }}
            >
              <rect x={a} y={TOP - 18} width={b - a} height={H - TOP + 18} fill="var(--color-cut)" opacity="0.12" />
              <path
                d={`M${a + 6},${TOP - 16} H${a} V${H - 2} H${a + 6} M${b - 6},${TOP - 16} H${b} V${H - 2} H${b - 6}`}
                fill="none"
                stroke="var(--color-cut)"
                strokeWidth="2.5"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          );
        })}
      </svg>
      {/* clip numbers as real buttons (an SVG stretched to the width can't hold readable text) */}
      <div className="relative h-8">
        {clips.map((clip) => (
          <button
            key={clip.id}
            type="button"
            onClick={() => onPick?.(clip.id)}
            className="tabular absolute top-1 -translate-x-1/2 rounded-md bg-cut px-1.5 text-xs font-bold text-cut-ink"
            style={{ left: `${(x((clip.start_s + clip.end_s) / 2) / W) * 100}%` }}
            aria-label={`Clip ${clip.number}, ${hms(clip.start_s)} to ${hms(clip.end_s)}`}
          >
            {clip.number}
          </button>
        ))}
      </div>
      <figcaption className="flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted">
        <span className="tabular">0:00</span>
        {lines.map((line) => (
          <span key={line.key} className="inline-flex items-center gap-2">
            <svg width="22" height="6" aria-hidden>
              <line x1="0" x2="22" y1="3" y2="3" stroke={line.color} strokeWidth="2.5" strokeDasharray={line.dash || undefined} />
            </svg>
            {line.label}
          </span>
        ))}
        <span className="tabular ml-auto">{hms(map.duration)}</span>
      </figcaption>
    </figure>
  );
}
