import { Check, CircleAlert, Minus } from "lucide-react";
import { eta, hms } from "../lib/format";
import type { Checkpoints, Job } from "../lib/types";
import { ProgressBar } from "./ui";

const CLIP_STAGES = [
  { key: "download", label: "Download" },
  { key: "captions", label: "Captions" },
  { key: "render", label: "Render" },
  { key: "save", label: "Upload" },
] as const;

type StepState = Checkpoints["steps"][number]["state"];

function Marker({ state }: { state: StepState }) {
  if (state === "done") return <Check size={16} aria-hidden className="text-done" />;
  if (state === "failed" || state === "stopped") return <CircleAlert size={16} aria-hidden className="text-cut" />;
  if (state === "skipped") return <Minus size={16} aria-hidden className="text-muted" />;
  if (state === "running") return <span className="size-3 animate-pulse rounded-full bg-replay" aria-hidden />;
  return <span className="size-2.5 rounded-full border border-muted" aria-hidden />;
}

const STATE_WORD: Record<StepState, string> = {
  waiting: "waiting",
  running: "working",
  done: "done",
  skipped: "skipped",
  failed: "stopped here",
  stopped: "stopped here",
};

/** The checkpoints the laptop reports, drawn as they happen. */
export function LiveProgress({ job }: { job: Job }) {
  const board = job.checkpoints;
  const active = job.status === "running" || job.status === "queued";
  if (!board || (!active && job.status === "done")) return null;
  const remaining = job.status === "running" ? eta(job.started_at, job.progress) : null;
  const clipsStep = board.steps.find((s) => s.key === "clips");
  const showClips = board.clips.length > 0 && clipsStep && clipsStep.state !== "waiting";

  return (
    <section aria-labelledby="live" className="rounded-2xl border border-line bg-panel p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="live" className="text-lg font-bold">
          {job.status === "running" ? "What your laptop is doing" : "Where it got to"}
        </h2>
        <p className="tabular text-sm text-muted">
          {Math.round(job.progress * 100)}% overall
          {remaining !== null && `, about ${hms(remaining)} left`}
        </p>
      </div>
      <div className="mt-2">
        <ProgressBar value={job.progress} />
      </div>

      <ol className="mt-4 grid gap-1">
        {board.steps.map((step) => (
          <li key={step.key} className={`flex items-center gap-3 rounded-lg px-2 py-1.5 ${step.state === "running" ? "bg-raised" : ""}`}>
            <span className="grid size-5 place-items-center">
              <Marker state={step.state} />
            </span>
            <span className={step.state === "waiting" || step.state === "skipped" ? "text-muted" : ""}>{step.label}</span>
            <span className="tabular ml-auto text-sm text-muted">
              {step.detail ? `${step.detail}, ` : ""}
              <span className="sr-only">{STATE_WORD[step.state]}</span>
              <span aria-hidden>{step.state === "running" ? "now" : step.state === "skipped" ? "not needed" : ""}</span>
            </span>
          </li>
        ))}
      </ol>

      {showClips && (
        <div className="mt-5">
          <h3 className="font-bold">
            Clips{" "}
            <span className="tabular text-muted">
              {Math.min(board.current, board.total)} of {board.total}
            </span>
          </h3>
          <ol className="mt-2 grid gap-2">
            {board.clips.map((clip) => {
              const stageIndex = CLIP_STAGES.findIndex((s) => s.key === clip.stage);
              return (
                <li key={clip.n} className="rounded-xl border border-line p-3">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="tabular rounded-md bg-cut px-2 py-0.5 text-sm font-bold text-cut-ink">{clip.n}</span>
                    <span className="tabular text-sm text-muted">
                      {clip.start !== undefined && clip.end !== undefined
                        ? `${hms(clip.start)} to ${hms(clip.end)}`
                        : "Clip " + clip.n}
                    </span>
                    <span className="ml-auto text-sm">
                      {clip.state === "done" && <span className="text-done">Saved</span>}
                      {clip.state === "waiting" && <span className="text-muted">Waiting</span>}
                      {(clip.state === "failed" || clip.state === "stopped") && <span className="text-cut">Stopped here</span>}
                      {clip.state === "running" && (
                        <span className="tabular">{Math.round((clip.pct ?? 0) * 100)}%</span>
                      )}
                    </span>
                  </div>
                  {clip.state !== "waiting" && (
                    <ol className="mt-2 grid grid-cols-4 gap-1.5" aria-label={`Steps for clip ${clip.n}`}>
                      {CLIP_STAGES.map((stage, i) => {
                        const state =
                          clip.state === "done" || (clip.state !== "waiting" && i < stageIndex)
                            ? "done"
                            : i === stageIndex
                              ? clip.state === "running"
                                ? "running"
                                : "failed"
                              : "waiting";
                        return (
                          <li key={stage.key} className="min-w-0">
                            <div
                              className={`h-1.5 rounded-full ${
                                state === "done" ? "bg-done" : state === "running" ? "animate-pulse bg-replay" : state === "failed" ? "bg-cut" : "bg-raised"
                              }`}
                            />
                            <p className={`mt-1 truncate text-xs ${state === "running" ? "text-ink" : "text-muted"}`}>
                              {stage.label}
                              <span className="sr-only">{`, ${state === "running" ? "working" : state}`}</span>
                            </p>
                          </li>
                        );
                      })}
                    </ol>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </section>
  );
}
