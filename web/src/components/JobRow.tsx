import { Link } from "react-router";
import { ago, eta, hms, thumbnailFor } from "../lib/format";
import type { Job } from "../lib/types";
import { ProgressBar } from "./ui";

export function jobTitle(job: Job): string {
  if (job.video?.title) return job.video.title;
  return job.source.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60);
}

export function statusText(job: Job): string {
  switch (job.status) {
    case "queued":
      return "Waiting for your laptop";
    case "running":
      return job.cancel_requested ? "Stopping" : job.stage ?? "Working";
    case "done":
      return job.kind === "recut" ? "Re-cut done" : job.message ?? "Ready";
    case "failed":
      return "Didn't work";
    case "cancelled":
      return "Stopped";
  }
}

export function JobRow({ job, newClips = 0 }: { job: Job; newClips?: number }) {
  const thumb = job.video?.thumbnail ?? thumbnailFor(job.source);
  const remaining = job.status === "running" ? eta(job.started_at, job.progress) : null;
  return (
    <Link
      to={`/v/${job.id}`}
      className="grid grid-cols-[5.5rem_1fr] items-center gap-4 rounded-xl p-2 hover:bg-raised sm:grid-cols-[7rem_1fr_auto]"
    >
      <div className="aspect-video overflow-hidden rounded-lg bg-raised">
        {thumb && <img src={thumb} alt="" loading="lazy" className="size-full object-cover" onError={(e) => (e.currentTarget.style.visibility = "hidden")} />}
      </div>
      <div className="min-w-0">
        <p className="truncate font-bold">{jobTitle(job)}</p>
        <p className="text-sm text-muted">
          {statusText(job)}
          {job.status === "running" && <span className="tabular"> {Math.round(job.progress * 100)}%</span>}
          {remaining !== null && <span className="tabular">, about {hms(remaining)} left</span>}
          {job.status !== "running" && <span>, {ago(job.created_at)}</span>}
        </p>
        {job.status === "running" && (
          <div className="mt-2 max-w-md">
            <ProgressBar value={job.progress} />
          </div>
        )}
      </div>
      {newClips > 0 && (
        <span className="col-start-2 justify-self-start rounded-full bg-cut px-3 py-1 text-sm font-bold text-cut-ink sm:col-start-3">
          {newClips} to review
        </span>
      )}
    </Link>
  );
}
