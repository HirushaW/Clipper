import { ExternalLink, FolderOpen, Play } from "lucide-react";
import { useNavigate, useParams, Link } from "react-router";
import { jobTitle, statusText } from "../components/JobRow";
import { LiveProgress } from "../components/LiveProgress";
import { MomentMap } from "../components/MomentMap";
import { Button, ErrorNote, Panel, ProgressBar, Spinner } from "../components/ui";
import { useClips, useCreateJob, useJob, useStopJob } from "../lib/data";
import { ago, eta, hms } from "../lib/format";
import type { Clip } from "../lib/types";

const STATUS_LABEL: Record<Clip["status"], string> = { new: "Not reviewed", kept: "Kept", skipped: "Skipped" };

export function VideoPage() {
  const { id } = useParams();
  const job = useJob(id);
  const clips = useClips(id);
  const stop = useStopJob();
  const retry = useCreateJob();
  const navigate = useNavigate();

  if (job.isLoading) return <Spinner />;
  if (job.error || !job.data) return <ErrorNote error={job.error ?? "This video wasn't found."} />;
  const j = job.data;
  const list = clips.data ?? [];
  const active = j.status === "queued" || j.status === "running";
  const remaining = j.status === "running" ? eta(j.started_at, j.progress) : null;
  const toReview = list.filter((c) => c.status === "new").length;

  return (
    <div className="flex flex-col gap-6">
      <header>
        <h1 className="text-xl font-bold md:text-2xl">{jobTitle(j)}</h1>
        <p className="mt-1 text-muted">
          {[j.video?.channel, j.video?.duration ? hms(j.video.duration) : null, `added ${ago(j.created_at)}`]
            .filter(Boolean)
            .join(", ")}
        </p>
      </header>

      <Panel className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p aria-live="polite">
            <span className="font-bold">{statusText(j)}</span>
            {j.status === "running" && <span className="tabular text-muted"> {Math.round(j.progress * 100)}%</span>}
            {remaining !== null && <span className="tabular text-muted">, about {hms(remaining)} left</span>}
          </p>
          <div className="flex gap-2">
            {active && !j.cancel_requested && (
              <Button variant="danger" onClick={() => stop.mutate(j)} disabled={stop.isPending}>
                Stop
              </Button>
            )}
            {(j.status === "failed" || j.status === "cancelled") && (
              <Button
                onClick={async () => {
                  const next = await retry.mutateAsync({ source: j.source, settings: j.settings });
                  navigate(`/v/${next.id}`);
                }}
                disabled={retry.isPending}
              >
                Try again
              </Button>
            )}
            {j.drive_folder_link && (
              <a href={j.drive_folder_link} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-2 rounded-xl border border-line px-4 hover:border-muted">
                <FolderOpen size={18} aria-hidden /> Open in Drive
              </a>
            )}
          </div>
        </div>
        {j.status === "running" && (
          <div className="mt-3">
            <ProgressBar value={j.progress} />
          </div>
        )}
        {j.status === "queued" && <p className="mt-2 text-sm text-muted">It starts as soon as your laptop is on and free.</p>}
        {j.status === "failed" && j.error && <p className="mt-3 text-chat">{j.error}</p>}
        <ErrorNote error={stop.error ?? retry.error} />
      </Panel>

      <LiveProgress job={j} />

      <section aria-labelledby="map">
        <h2 id="map" className="mb-3 text-lg font-bold">Moment Map</h2>
        <MomentMap
          map={j.moment_map}
          clips={list}
          done={j.status === "done"}
          onPick={(clipId) => document.getElementById(`clip-${clipId}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}
        />
        {j.notes && j.notes.length > 0 && (
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-muted">
            {j.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="clips">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2 id="clips" className="text-lg font-bold">
            Clips <span className="tabular text-muted">{list.length}</span>
          </h2>
          {list.length > 0 && (
            <Link to={`/v/${j.id}/review`} className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-cut px-5 font-bold text-cut-ink hover:brightness-110">
              <Play size={18} aria-hidden /> {toReview ? `Review ${toReview} clips` : "Watch clips"}
            </Link>
          )}
        </div>
        {list.length === 0 && (
          <p className="text-muted">{active ? "Clips show up here one by one as your laptop cuts them." : "No clips were made."}</p>
        )}
        <ol className="grid gap-3 sm:grid-cols-2">
          {list.map((clip) => (
            <li key={clip.id} id={`clip-${clip.id}`} className={`rounded-2xl border border-line bg-panel p-4 ${clip.status === "skipped" ? "opacity-60" : ""}`}>
              <div className="flex items-start gap-3">
                <span className="tabular rounded-md bg-cut px-2 py-0.5 text-sm font-bold text-cut-ink">{clip.number}</span>
                <div className="min-w-0 flex-1">
                  <p className="font-bold">{clip.title ?? `Clip ${clip.number}`}</p>
                  <p className="tabular text-sm text-muted">
                    {hms(clip.start_s)} to {hms(clip.end_s)}, {Math.round(clip.end_s - clip.start_s)} s, {STATUS_LABEL[clip.status].toLowerCase()}
                  </p>
                </div>
              </div>
              {clip.reasons.length > 0 && (
                <ul className="mt-3 flex flex-wrap gap-1.5">
                  {clip.reasons.map((r) => (
                    <li key={r} className="rounded-full bg-raised px-2.5 py-0.5 text-sm text-muted">{r}</li>
                  ))}
                </ul>
              )}
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                <Link to={`/v/${j.id}/review?clip=${clip.id}`} className="underline">Watch</Link>
                {clip.drive_link && (
                  <a href={clip.drive_link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline">
                    Drive <ExternalLink size={14} aria-label="opens in a new tab" />
                  </a>
                )}
                {clip.link && (
                  <a href={clip.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline">
                    On YouTube <ExternalLink size={14} aria-label="opens in a new tab" />
                  </a>
                )}
              </div>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
