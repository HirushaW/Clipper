import { JobRow } from "../components/JobRow";
import { ErrorNote, Spinner } from "../components/ui";
import { useJobs, useNewClipCounts } from "../lib/data";

export function Videos() {
  const jobs = useJobs();
  const counts = useNewClipCounts();
  const list = (jobs.data ?? []).filter((j) => j.kind === "clips");
  return (
    <div>
      <h1 className="text-xl font-bold">Videos</h1>
      <p className="mt-1 text-muted">Every video you've sent to Clipper, newest first.</p>
      <div className="mt-6 flex flex-col gap-1">
        {jobs.isLoading && <Spinner />}
        <ErrorNote error={jobs.error} />
        {!jobs.isLoading && list.length === 0 && <p className="text-muted">No videos yet. Paste a link on Home to start.</p>}
        {list.map((job) => (
          <JobRow key={job.id} job={job} newClips={counts.data?.[job.id]} />
        ))}
      </div>
    </div>
  );
}
