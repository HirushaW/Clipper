import { Link } from "react-router";
import { JobRow } from "../components/JobRow";
import { LaptopLine } from "../components/LaptopLine";
import { LinkBox } from "../components/LinkBox";
import { ErrorNote, Panel, Spinner } from "../components/ui";
import { useJobs, useNewClipCounts } from "../lib/data";

export function Home() {
  const jobs = useJobs();
  const counts = useNewClipCounts();
  const all = (jobs.data ?? []).filter((j) => j.kind === "clips");
  const working = all.filter((j) => j.status === "queued" || j.status === "running");
  const toReview = all.filter((j) => j.status === "done" && (counts.data?.[j.id] ?? 0) > 0);

  return (
    <div className="flex flex-col gap-8">
      <Panel className="p-5 md:p-7">
        <LinkBox autoFocus />
        <div className="mt-4">
          <LaptopLine />
        </div>
      </Panel>

      {jobs.isLoading && <Spinner />}
      <ErrorNote error={jobs.error} />

      {working.length > 0 && (
        <section aria-labelledby="working">
          <h2 id="working" className="mb-2 text-lg font-bold">Working now</h2>
          <div className="flex flex-col gap-1">
            {working.map((job) => (
              <JobRow key={job.id} job={job} />
            ))}
          </div>
        </section>
      )}

      {toReview.length > 0 && (
        <section aria-labelledby="review">
          <h2 id="review" className="mb-2 text-lg font-bold">Ready to review</h2>
          <div className="flex flex-col gap-1">
            {toReview.map((job) => (
              <JobRow key={job.id} job={job} newClips={counts.data?.[job.id]} />
            ))}
          </div>
        </section>
      )}

      {!jobs.isLoading && all.length === 0 && (
        <p className="text-muted">
          Nothing here yet. Paste a link above and your first clips land in Google Drive, in a folder called Clipper.
        </p>
      )}
      {all.length > 0 && working.length === 0 && toReview.length === 0 && (
        <p className="text-muted">
          You're all caught up. Older videos are under <Link to="/videos" className="text-ink underline">Videos</Link>.
        </p>
      )}
    </div>
  );
}
