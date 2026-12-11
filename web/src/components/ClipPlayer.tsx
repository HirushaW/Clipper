import { youtubeId } from "../lib/format";
import type { Clip, Job } from "../lib/types";

/** Plays the finished clip from Google Drive; before it's there, plays the moment on YouTube. */
export function ClipPlayer({ clip, job, tall }: { clip: Clip; job: Job; tall: boolean }) {
  const frame = tall ? "aspect-[9/16] max-h-[70dvh]" : "aspect-video";
  if (clip.drive_file_id) {
    return (
      <iframe
        key={clip.drive_file_id}
        title={`Clip ${clip.number}`}
        src={`https://drive.google.com/file/d/${clip.drive_file_id}/preview`}
        allow="autoplay; fullscreen"
        className={`mx-auto block w-full rounded-xl border-0 bg-black ${frame}`}
      />
    );
  }
  const id = youtubeId(job.source);
  if (id) {
    return (
      <div>
        <iframe
          key={clip.id}
          title={`Clip ${clip.number} on YouTube`}
          src={`https://www.youtube-nocookie.com/embed/${id}?start=${Math.floor(clip.start_s)}&end=${Math.ceil(clip.end_s)}&rel=0`}
          allow="autoplay; encrypted-media; fullscreen"
          className="block aspect-video w-full rounded-xl border-0 bg-black"
        />
        <p className="mt-2 text-sm text-muted">
          Showing the moment on YouTube. The cut clip {clip.saved_path ? "is saved on your laptop" : "isn't in Drive yet"}.
        </p>
      </div>
    );
  }
  return <p className="rounded-xl border border-dashed border-line p-6 text-muted">This clip is saved on your laptop: {clip.saved_path}</p>;
}
