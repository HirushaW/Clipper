import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { LaptopLine } from "../components/LaptopLine";
import { Button, Choice, ErrorNote, Panel, Toggle } from "../components/ui";
import { useAppSettings, useCreateJob } from "../lib/data";
import { estimateMinutes, isSource, thumbnailFor, youtubeId } from "../lib/format";
import { DEFAULT_SETTINGS, type ClipSettings } from "../lib/types";

const LENGTHS = [
  { value: "short", label: "15 to 30 s", min: 15, max: 30 },
  { value: "medium", label: "20 to 60 s", min: 20, max: 60 },
  { value: "long", label: "45 to 90 s", min: 45, max: 90 },
  { value: "longer", label: "1 to 3 min", min: 60, max: 180 },
  { value: "longest", label: "3 to 10 min", min: 180, max: 600 },
] as const;
type LengthKey = (typeof LENGTHS)[number]["value"];

function lengthKey(s: ClipSettings): LengthKey {
  return LENGTHS.find((l) => l.min === s.min_len && l.max === s.max_len)?.value ?? "medium";
}

function parseTime(text: string): number | undefined {
  const parts = text.trim().split(":").map(Number);
  if (!text.trim() || parts.some((p) => Number.isNaN(p))) return undefined;
  return parts.reduce((total, p) => total * 60 + p, 0);
}

export function NewClips() {
  const [params] = useSearchParams();
  const link = params.get("link") ?? "";
  const navigate = useNavigate();
  const saved = useAppSettings();
  const create = useCreateJob();

  const [s, setS] = useState<ClipSettings>(DEFAULT_SETTINGS);
  const [whose, setWhose] = useState<"" | "own" | "other">("");
  const [allowed, setAllowed] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [loadedDefaults, setLoadedDefaults] = useState(false);

  useEffect(() => {
    if (saved.data && !loadedDefaults) {
      setS({ ...DEFAULT_SETTINGS, ...saved.data.defaults, llm: saved.data.llm_provider ?? "none" });
      setLoadedDefaults(true);
    }
  }, [saved.data, loadedDefaults]);

  const set = <K extends keyof ClipSettings>(key: K, value: ClipSettings[K]) => setS((prev) => ({ ...prev, [key]: value }));

  if (!isSource(link)) {
    return (
      <div className="py-6">
        <h1 className="text-xl font-bold">That doesn't look like a link</h1>
        <p className="mt-2 text-muted">
          Go back <Link to="/" className="text-ink underline">Home</Link> and paste a full link that starts with https://.
        </p>
      </div>
    );
  }

  const thumb = thumbnailFor(link);
  const start = parseTime(from);
  const end = parseTime(to);
  const timeProblem = (from && start === undefined) || (to && end === undefined)
    ? "Write times like 1:05:30 or 45:00."
    : start !== undefined && end !== undefined && end <= start
      ? "The end has to come after the start."
      : "";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!allowed || !whose || timeProblem) return;
    const settings: Partial<ClipSettings> = { ...s, whose };
    if (start !== undefined) settings.start = start;
    if (end !== undefined) settings.end = end;
    const job = await create.mutateAsync({ source: link, settings });
    navigate(`/v/${job.id}`);
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <div className="flex items-center gap-4">
        {thumb && (
          <div className="aspect-video w-32 shrink-0 overflow-hidden rounded-lg bg-raised sm:w-44">
            <img src={thumb} alt="" className="size-full object-cover" onError={(e) => (e.currentTarget.style.visibility = "hidden")} />
          </div>
        )}
        <div className="min-w-0">
          <h1 className="text-xl font-bold">Make clips</h1>
          <p className="truncate text-sm text-muted">{youtubeId(link) ? `YouTube video ${youtubeId(link)}` : link}</p>
        </div>
      </div>

      <Panel className="flex flex-col gap-6 p-5 md:p-7">
        <fieldset>
          <legend className="font-bold">Whose video is this?</legend>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {(
              [
                ["own", "My own video", "On a channel you run. Uses everything Clipper can read."],
                ["other", "Someone else's video", "Needs the creator's permission. Uses public signals only."],
              ] as const
            ).map(([value, title, hint]) => (
              <label
                key={value}
                className={`flex cursor-pointer flex-col rounded-xl border p-4 has-focus-visible:outline-3 has-focus-visible:outline-replay ${
                  whose === value ? "border-replay bg-replay/15" : "border-line hover:border-muted"
                }`}
              >
                <input type="radio" name="whose" className="sr-only" checked={whose === value} onChange={() => { setWhose(value); setAllowed(false); }} />
                <span className="font-bold">{title}</span>
                <span className="text-sm text-muted">{hint}</span>
              </label>
            ))}
          </div>
          <p className="mt-2 text-sm text-muted">
            YouTube videos and streams give the best results. Streams from other sites (Twitch, Kick, Facebook, X) work
            only when they have ended, and then Clipper uses the sound alone.
          </p>
        </fieldset>

        <div>
          <label htmlFor="count" className="flex items-baseline justify-between">
            <span>How many clips</span>
            <span className="tabular font-display text-lg font-bold">{s.clips}</span>
          </label>
          <input
            id="count"
            type="range"
            min={1}
            max={50}
            value={s.clips}
            onChange={(e) => set("clips", Number(e.target.value))}
            className="mt-2 w-full accent-[var(--color-cut)]"
          />
        </div>

        <Choice<LengthKey>
          label="Clip length"
          value={lengthKey(s)}
          options={LENGTHS.map((l) => ({ value: l.value, label: l.label }))}
          onChange={(key) => {
            const l = LENGTHS.find((x) => x.value === key)!;
            setS((prev) => ({ ...prev, min_len: l.min, max_len: l.max }));
          }}
        />

        <Choice<ClipSettings["aspect"]>
          label="Shape"
          value={s.aspect}
          options={[
            { value: "9:16", label: "Tall, for Shorts" },
            { value: "1:1", label: "Square" },
            { value: "16:9", label: "Wide" },
          ]}
          onChange={(v) => set("aspect", v)}
        />

        <Choice<ClipSettings["crop"]>
          label="How the video fits the screen"
          value={s.crop}
          options={[
            { value: "frame", label: "Whole video in the middle" },
            { value: "center", label: "Fill the screen" },
            { value: "face", label: "Follow the face" },
            { value: "fit", label: "Blurred sides" },
          ]}
          onChange={(v) => set("crop", v)}
        />
        {s.crop === "frame" && s.aspect === "9:16" && (
          <p className="-mt-3 text-sm text-muted">
            The video keeps its own shape. The streamer's camera goes on top (the title if there is no camera), and the
            captions go below.
          </p>
        )}
        <Toggle
          label="Burn in captions"
          hint="Word-by-word captions from YouTube's own subtitles, or from your laptop when there are none."
          checked={s.captions}
          onChange={(v) => set("captions", v)}
        />
        {s.captions && !(s.crop === "frame" && s.aspect === "9:16") && (
          <Choice<ClipSettings["caption_pos"]>
            label="Caption position"
            value={s.caption_pos}
            options={[
              { value: "upper", label: "Top" },
              { value: "middle", label: "Middle" },
              { value: "lower", label: "Bottom" },
            ]}
            onChange={(v) => set("caption_pos", v)}
          />
        )}

        <details className="group">
          <summary className="flex min-h-11 cursor-pointer items-center text-muted hover:text-ink">More options</summary>
          <div className="mt-4 flex flex-col gap-6">
            <Toggle
              label="Listen for loud moments"
              hint="Downloads the sound only (about 20 MB an hour) to find laughs and shouts. Turn off to save data."
              checked={s.use_audio}
              onChange={(v) => set("use_audio", v)}
            />
            {s.crop === "frame" && s.aspect === "9:16" && (
              <label className="flex flex-col gap-1">
                <span>Where the streamer's camera is (optional)</span>
                <input
                  value={s.webcam ?? ""}
                  onChange={(e) => set("webcam", e.target.value.trim() || null)}
                  placeholder="Find it automatically"
                  inputMode="text"
                  className="min-h-11 rounded-xl border border-line bg-page px-3"
                />
                <span className="text-sm text-muted">
                  If the camera isn't found, type its box as left, top, width, height in pixels of the 1920 by 1080
                  picture, for example 14,430,427,269. Or as fractions, for example 0.01,0.4,0.22,0.25.
                </span>
              </label>
            )}
            <fieldset>
              <legend>Only use part of the video</legend>
              <p className="text-sm text-muted">Leave empty to use all of it.</p>
              <div className="mt-2 flex gap-3">
                <label className="flex flex-col text-sm">
                  From
                  <input value={from} onChange={(e) => setFrom(e.target.value)} placeholder="0:00" inputMode="numeric" className="mt-1 min-h-11 w-28 rounded-xl border border-line bg-page px-3 text-base" />
                </label>
                <label className="flex flex-col text-sm">
                  To
                  <input value={to} onChange={(e) => setTo(e.target.value)} placeholder="end" inputMode="numeric" className="mt-1 min-h-11 w-28 rounded-xl border border-line bg-page px-3 text-base" />
                </label>
              </div>
              {timeProblem && <p className="mt-2 text-sm text-chat">{timeProblem}</p>}
            </fieldset>
            <p className="text-sm text-muted">
              AI titles: {s.llm === "none" ? "off" : s.llm === "groq" ? "Groq" : "Gemini"}. Change it in{" "}
              <Link to="/laptop" className="underline">Laptop and settings</Link>.
            </p>
          </div>
        </details>
      </Panel>

      <label className="flex cursor-pointer items-start gap-3 rounded-2xl border border-line p-4">
        <input type="checkbox" checked={allowed} disabled={!whose} onChange={(e) => setAllowed(e.target.checked)} className="mt-1 size-5 accent-[var(--color-cut)]" />
        <span>
          {whose === "other"
            ? "The creator gave me permission to clip this video."
            : "I own this video."}
          <span className="block text-sm text-muted">Clipper never posts anything. You decide what to upload, and where.</span>
        </span>
      </label>

      <ErrorNote error={create.error} />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-sm text-muted">
          <p>About {estimateMinutes(s.clips, s.captions)} minutes once your laptop starts.</p>
          <LaptopLine />
        </div>
        <Button variant="cut" type="submit" disabled={!allowed || !whose || Boolean(timeProblem) || create.isPending} className="px-8">
          {create.isPending ? "Sending" : `Make ${s.clips} clips`}
        </Button>
      </div>
      {(!allowed || !whose) && (
        <p className="-mt-3 text-right text-sm text-muted">
          {!whose ? "Choose whose video this is, then tick the box." : "Tick the permission box to continue."}
        </p>
      )}
    </form>
  );
}
