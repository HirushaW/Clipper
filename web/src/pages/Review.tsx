import { ArrowLeft, ArrowRight, Check, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { ClipPlayer } from "../components/ClipPlayer";
import { Button, ErrorNote, Spinner } from "../components/ui";
import { useClips, useJob, useRecut, useUpdateClip } from "../lib/data";
import { hms } from "../lib/format";

const NUDGE = 2;

export function Review() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const job = useJob(id);
  const clips = useClips(id);
  const update = useUpdateClip();
  const recut = useRecut();
  const list = clips.data ?? [];

  const wanted = params.get("clip");
  const firstNew = list.findIndex((c) => c.status === "new");
  const index = Math.max(0, wanted ? list.findIndex((c) => c.id === wanted) : firstNew === -1 ? 0 : firstNew);
  const clip = list[index];

  const [title, setTitle] = useState("");
  const [start, setStart] = useState(0);
  const [end, setEnd] = useState(0);
  const [recutSent, setRecutSent] = useState(false);
  useEffect(() => {
    if (!clip) return;
    setTitle(clip.title ?? "");
    setStart(clip.start_s);
    setEnd(clip.end_s);
    setRecutSent(false);
  }, [clip?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const go = (next: number) => {
    const target = list[Math.min(list.length - 1, Math.max(0, next))];
    if (target) setParams({ clip: target.id }, { replace: true });
  };
  const decide = (status: "kept" | "skipped") => {
    if (!clip) return;
    update.mutate({ id: clip.id, status });
    if (index < list.length - 1) go(index + 1);
  };

  // keyboard: K keep, S skip, arrows move
  const keys = useRef({ decide, go, index });
  keys.current = { decide, go, index };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return;
      const k = keys.current;
      if (event.key === "k") k.decide("kept");
      else if (event.key === "s") k.decide("skipped");
      else if (event.key === "ArrowRight") k.go(k.index + 1);
      else if (event.key === "ArrowLeft") k.go(k.index - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // swipe on phones: left skip, right keep
  const touch = useRef<number | null>(null);

  if (job.isLoading || clips.isLoading) return <Spinner />;
  if (!job.data) return <ErrorNote error={job.error ?? "This video wasn't found."} />;
  if (!clip) {
    return (
      <p className="text-muted">
        No clips yet. <Link to={`/v/${id}`} className="text-ink underline">Back to the video</Link>
      </p>
    );
  }

  const changedTime = Math.abs(start - clip.start_s) > 0.5 || Math.abs(end - clip.end_s) > 0.5;
  const tall = (job.data.settings.aspect ?? "9:16") === "9:16";
  const reviewed = list.filter((c) => c.status !== "new").length;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center justify-between gap-3">
        <Link to={`/v/${id}`} className="inline-flex min-h-11 items-center gap-2 text-muted hover:text-ink">
          <ArrowLeft size={18} aria-hidden /> All clips
        </Link>
        <p className="tabular text-sm text-muted" aria-live="polite">
          Clip {index + 1} of {list.length}, {reviewed} reviewed
        </p>
      </div>

      <div
        className="grid gap-6 md:grid-cols-[minmax(0,22rem)_1fr]"
        onTouchStart={(e) => (touch.current = e.touches[0].clientX)}
        onTouchEnd={(e) => {
          if (touch.current === null) return;
          const dx = e.changedTouches[0].clientX - touch.current;
          touch.current = null;
          if (Math.abs(dx) > 90) decide(dx > 0 ? "kept" : "skipped");
        }}
      >
        <ClipPlayer clip={clip} job={job.data} tall={tall} />

        <div className="flex flex-col gap-5">
          <label className="flex flex-col gap-1">
            <span className="text-sm text-muted">Title</span>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onBlur={() => title !== (clip.title ?? "") && update.mutate({ id: clip.id, title })}
              className="min-h-12 rounded-xl border border-line bg-panel px-4 font-display text-lg font-bold"
            />
          </label>

          {clip.reasons.length > 0 && (
            <div>
              <p className="text-sm text-muted">Why Clipper picked it</p>
              <ul className="mt-1 flex flex-wrap gap-1.5">
                {clip.reasons.map((r) => (
                  <li key={r} className="rounded-full bg-raised px-2.5 py-0.5 text-sm">{r}</li>
                ))}
              </ul>
            </div>
          )}

          <fieldset>
            <legend className="text-sm text-muted">Timing</legend>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <NudgeGroup label="Start" value={start} onChange={setStart} />
              <NudgeGroup label="End" value={end} onChange={setEnd} />
            </div>
            {changedTime && (
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <Button
                  onClick={() => {
                    recut.mutate({ job: job.data!, clip, start, end });
                    setRecutSent(true);
                  }}
                  disabled={recut.isPending || recutSent || end - start < 3}
                >
                  {recutSent ? "Re-cut sent to your laptop" : `Re-cut as ${hms(start)} to ${hms(end)}`}
                </Button>
                <button type="button" className="text-sm underline" onClick={() => { setStart(clip.start_s); setEnd(clip.end_s); }}>
                  Undo
                </button>
              </div>
            )}
          </fieldset>

          {clip.transcript && (
            <details>
              <summary className="cursor-pointer text-sm text-muted hover:text-ink">What's said</summary>
              <p className="mt-2 max-w-prose text-sm">{clip.transcript}</p>
            </details>
          )}

          <ErrorNote error={update.error ?? recut.error} />

          <div className="mt-auto grid grid-cols-2 gap-3">
            <Button variant="plain" onClick={() => decide("skipped")} aria-keyshortcuts="s">
              <X size={20} aria-hidden /> Skip
            </Button>
            <Button variant="cut" onClick={() => decide("kept")} aria-keyshortcuts="k">
              <Check size={20} aria-hidden /> Keep
            </Button>
          </div>
          <div className="flex items-center justify-between text-sm text-muted">
            <button type="button" className="inline-flex min-h-11 items-center gap-1 disabled:opacity-40" onClick={() => go(index - 1)} disabled={index === 0}>
              <ArrowLeft size={16} aria-hidden /> Previous
            </button>
            <span className="hidden md:inline">Keys: K keep, S skip, arrows move</span>
            <span className="md:hidden">Swipe right to keep, left to skip</span>
            <button type="button" className="inline-flex min-h-11 items-center gap-1 disabled:opacity-40" onClick={() => go(index + 1)} disabled={index === list.length - 1}>
              Next <ArrowRight size={16} aria-hidden />
            </button>
          </div>
          <p className="text-sm text-muted">Skipped clips move to Drive's bin the next time your laptop is on, so they stop using space.</p>
        </div>
      </div>
    </div>
  );
}

function NudgeGroup({ label, value, onChange }: { label: string; value: number; onChange: (v: number) => void }) {
  return (
    <span className="inline-flex items-center rounded-xl border border-line">
      <button type="button" className="min-h-11 px-3 hover:bg-raised" onClick={() => onChange(Math.max(0, value - NUDGE))} aria-label={`${label} ${NUDGE} seconds earlier`}>
        −{NUDGE}s
      </button>
      <span className="tabular px-2 text-sm">
        {label} {hms(value)}
      </span>
      <button type="button" className="min-h-11 px-3 hover:bg-raised" onClick={() => onChange(value + NUDGE)} aria-label={`${label} ${NUDGE} seconds later`}>
        +{NUDGE}s
      </button>
    </span>
  );
}
