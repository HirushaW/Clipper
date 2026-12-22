import { useEffect, useState } from "react";
import { Link } from "react-router";
import { Button, Choice, ErrorNote, Panel, Spinner, Toggle } from "../components/ui";
import { useAppSettings, useDevices, usePairingCode, useRemoveDevice, useSaveSettings } from "../lib/data";
import { ago, isOnline } from "../lib/format";
import { SUPABASE_KEY, SUPABASE_URL, supabase } from "../lib/supabase";
import { applyTheme, getTheme, type Theme } from "../lib/theme";
import { DEFAULT_SETTINGS, type AppSettings, type ClipSettings, type Device } from "../lib/types";

export function Laptop() {
  return (
    <div className="flex flex-col gap-10">
      <h1 className="text-xl font-bold">Laptop and settings</h1>
      <Devices />
      <Defaults />
      <AiTitles />
      <PasswordSetting />
      <Appearance />
      <p className="text-sm text-muted">
        <Link to="/privacy" className="underline">Privacy</Link>
        <span className="mx-3" aria-hidden>|</span>
        <Link to="/terms" className="underline">Terms</Link>
      </p>
    </div>
  );
}

function DeviceCard({ device }: { device: Device }) {
  const remove = useRemoveDevice();
  const [confirming, setConfirming] = useState(false);
  const on = isOnline(device);
  const s = device.status ?? {};
  const facts = [
    s.cpu !== undefined ? `Processor ${Math.round(s.cpu)}%` : null,
    s.ram_free_gb !== undefined ? `${s.ram_free_gb.toFixed(1)} GB memory free` : null,
    s.disk_free_gb !== undefined ? `${Math.round(s.disk_free_gb)} GB disk free` : null,
    s.battery ? `Battery ${Math.round(s.battery.percent)}%${s.battery.plugged ? ", charging" : ""}` : null,
  ].filter(Boolean);
  const missing = [s.ffmpeg === false ? "FFmpeg" : null, s.deno === false ? "Deno" : null].filter(Boolean);

  return (
    <li className="rounded-2xl border border-line bg-panel p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="flex items-center gap-2 font-bold">
            <span className={`size-2.5 rounded-full ${on ? (s.busy ? "bg-replay" : "bg-done") : "bg-muted"}`} aria-hidden />
            {device.name}
          </p>
          <p className="text-sm text-muted">
            {on ? (s.busy ? `Working: ${s.stage ?? "making clips"}` : "On and ready") : `Off, last seen ${ago(device.last_seen)}`}
          </p>
        </div>
        {confirming ? (
          <span className="flex items-center gap-2">
            <Button variant="danger" onClick={() => remove.mutate(device.id)} disabled={remove.isPending}>Remove</Button>
            <Button variant="quiet" onClick={() => setConfirming(false)}>Keep</Button>
          </span>
        ) : (
          <Button variant="quiet" onClick={() => setConfirming(true)}>Remove laptop</Button>
        )}
      </div>
      {on && facts.length > 0 && <p className="tabular mt-3 text-sm text-muted">{facts.join(", ")}</p>}
      {s.drive && (
        <p className={`mt-2 text-sm ${s.drive.connected === false ? "text-chat" : "text-muted"}`}>
          Google Drive: {s.drive.message}
        </p>
      )}
      {missing.length > 0 && (
        <p className="mt-2 text-sm text-chat">Missing on the laptop: {missing.join(" and ")}. Double-click Start Clipper.bat in the Clipper folder to install it.</p>
      )}
      {s.yt_dlp && <p className="mt-2 text-sm text-muted">Clipper {s.clipper}, yt-dlp {s.yt_dlp}</p>}
      <ErrorNote error={remove.error} />
    </li>
  );
}

function Devices() {
  const devices = useDevices();
  const pairing = usePairingCode();
  const [copied, setCopied] = useState("");

  const copy = async (label: string, text: string) => {
    await navigator.clipboard?.writeText(text);
    setCopied(label);
    setTimeout(() => setCopied(""), 2000);
  };

  return (
    <section aria-labelledby="laptops" className="flex flex-col gap-4">
      <h2 id="laptops" className="text-lg font-bold">Laptops</h2>
      {devices.isLoading && <Spinner />}
      <ErrorNote error={devices.error} />
      {devices.data && devices.data.length === 0 && (
        <p className="text-muted">No laptop yet. Your clips are made on your own laptop, so add it first.</p>
      )}
      <ul className="flex flex-col gap-3">
        {devices.data?.map((d) => <DeviceCard key={d.id} device={d} />)}
      </ul>

      <Panel className="p-5">
        <h3 className="font-bold">Add a laptop</h3>
        <ol className="mt-3 list-decimal space-y-2 pl-5 text-muted">
          <li>On the laptop, open the Clipper folder and double-click <span className="text-ink">Start Clipper.bat</span>. It installs everything and puts a Clipper icon on the Desktop.</li>
          <li>The first time, Clipper asks for the project address and public key below. Copy and paste them.</li>
          <li>Then it asks for a pairing code. Make one here and type it in. Codes work for 10 minutes.</li>
          <li>It opens Google in your browser, to allow saving clips to your Drive.</li>
          <li>From then on, just double-click the <span className="text-ink">Clipper</span> icon.</li>
        </ol>
        <dl className="mt-4 grid gap-2 text-sm">
          {[
            ["Project address", SUPABASE_URL],
            ["Public key", SUPABASE_KEY],
          ].map(([label, value]) => (
            <div key={label} className="flex flex-wrap items-center gap-2">
              <dt className="w-32 text-muted">{label}</dt>
              <dd className="min-w-0 flex-1 truncate rounded-lg bg-raised px-3 py-2 font-mono text-xs">{value}</dd>
              <Button variant="quiet" className="min-h-9 text-sm" onClick={() => copy(label, value)}>
                {copied === label ? "Copied" : "Copy"}
              </Button>
            </div>
          ))}
        </dl>
        <div className="mt-5 flex flex-wrap items-center gap-4">
          <Button variant="cut" onClick={() => pairing.mutate()} disabled={pairing.isPending}>
            {pairing.data ? "Make a new code" : "Make a pairing code"}
          </Button>
          {pairing.data && (
            <p aria-live="polite">
              <span className="sr-only">Pairing code: </span>
              <span className="tabular font-display text-2xl font-bold tracking-widest">{pairing.data}</span>
            </p>
          )}
        </div>
        <ErrorNote error={pairing.error} />
      </Panel>
    </section>
  );
}

function Defaults() {
  const settings = useAppSettings();
  const save = useSaveSettings();
  const [d, setD] = useState<ClipSettings>(DEFAULT_SETTINGS);
  useEffect(() => {
    if (settings.data) setD({ ...DEFAULT_SETTINGS, ...settings.data.defaults });
  }, [settings.data]);
  const set = <K extends keyof ClipSettings>(key: K, value: ClipSettings[K]) => setD((p) => ({ ...p, [key]: value }));

  return (
    <section aria-labelledby="defaults" className="flex flex-col gap-4">
      <h2 id="defaults" className="text-lg font-bold">Starting settings for new videos</h2>
      <Panel className="flex flex-col gap-6 p-5">
        <label className="flex flex-col gap-1">
          <span className="flex justify-between">How many clips <span className="tabular font-bold">{d.clips}</span></span>
          <input type="range" min={1} max={50} value={d.clips} onChange={(e) => set("clips", Number(e.target.value))} className="accent-[var(--color-cut)]" />
        </label>
        <Choice<ClipSettings["aspect"]>
          label="Shape"
          value={d.aspect}
          options={[
            { value: "9:16", label: "Tall" },
            { value: "1:1", label: "Square" },
            { value: "16:9", label: "Wide" },
          ]}
          onChange={(v) => set("aspect", v)}
        />
        <Toggle label="Burn in captions" checked={d.captions} onChange={(v) => set("captions", v)} />
        <Toggle label="Listen for loud moments" checked={d.use_audio} onChange={(v) => set("use_audio", v)} />
        <div className="flex items-center gap-3">
          <Button onClick={() => save.mutate({ defaults: d })} disabled={save.isPending}>Save starting settings</Button>
          {save.isSuccess && <span className="text-sm text-done" role="status">Saved</span>}
        </div>
        <ErrorNote error={save.error ?? settings.error} />
      </Panel>
    </section>
  );
}

function AiTitles() {
  const settings = useAppSettings();
  const save = useSaveSettings();
  const [provider, setProvider] = useState<AppSettings["llm_provider"]>("none");
  const [key, setKey] = useState("");
  useEffect(() => {
    if (settings.data) {
      setProvider(settings.data.llm_provider ?? "none");
      setKey(settings.data.llm_key ?? "");
    }
  }, [settings.data]);

  return (
    <section aria-labelledby="ai" className="flex flex-col gap-4">
      <h2 id="ai" className="text-lg font-bold">AI titles</h2>
      <Panel className="flex flex-col gap-5 p-5">
        <p className="text-muted">
          Optional. A free AI model reads what's said in each clip and writes a short title. Without it, Clipper uses the
          words spoken at the peak.
        </p>
        <Choice<AppSettings["llm_provider"]>
          label="Model"
          value={provider}
          options={[
            { value: "none", label: "Off" },
            { value: "groq", label: "Groq (free key)" },
            { value: "gemini", label: "Google Gemini (free key, 18 and over)" },
          ]}
          onChange={setProvider}
        />
        {provider !== "none" && (
          <label className="flex flex-col gap-1">
            <span>API key</span>
            <input
              type="password"
              autoComplete="off"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              className="min-h-11 rounded-xl border border-line bg-page px-3"
            />
            <span className="text-sm text-muted">
              Get one at {provider === "groq" ? "console.groq.com" : "aistudio.google.com"}. Only your laptop reads it.
            </span>
          </label>
        )}
        <div className="flex items-center gap-3">
          <Button onClick={() => save.mutate({ llm_provider: provider, llm_key: provider === "none" ? null : key || null })} disabled={save.isPending}>
            Save AI titles
          </Button>
          {save.isSuccess && <span className="text-sm text-done" role="status">Saved</span>}
        </div>
        <ErrorNote error={save.error} />
      </Panel>
    </section>
  );
}

function PasswordSetting() {
  const [password, setPassword] = useState("");
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState<string | null>(null);
  async function save() {
    setState("saving");
    setError(null);
    const { error } = await supabase.auth.updateUser({ password });
    if (error) {
      setError(error.message);
      setState("idle");
    } else {
      setPassword("");
      setState("saved");
    }
  }
  return (
    <section aria-labelledby="pw" className="flex flex-col gap-4">
      <h2 id="pw" className="text-lg font-bold">Sign in with a password</h2>
      <Panel className="flex flex-col gap-4 p-5">
        <p className="text-muted">
          Emailed links can be slow or limited. Set a password once, and you can sign in with it from any device.
        </p>
        <label className="flex flex-col gap-1">
          <span>New password (8 or more characters)</span>
          <input
            type="password"
            autoComplete="new-password"
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="min-h-11 rounded-xl border border-line bg-page px-3"
          />
        </label>
        <div className="flex items-center gap-3">
          <Button onClick={save} disabled={password.length < 8 || state === "saving"}>Save password</Button>
          {state === "saved" && <span className="text-sm text-done" role="status">Saved</span>}
        </div>
        <ErrorNote error={error} />
      </Panel>
    </section>
  );
}

function Appearance() {
  const [theme, setTheme] = useState<Theme>(getTheme());
  return (
    <section aria-labelledby="look" className="flex flex-col gap-4">
      <h2 id="look" className="text-lg font-bold">Appearance</h2>
      <Choice<Theme>
        label="Theme"
        value={theme}
        options={[
          { value: "system", label: "Match this device" },
          { value: "dark", label: "Dark" },
          { value: "light", label: "Light" },
        ]}
        onChange={(t) => {
          setTheme(t);
          applyTheme(t);
        }}
      />
    </section>
  );
}
