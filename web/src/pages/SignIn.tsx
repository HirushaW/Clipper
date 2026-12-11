import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Button, ErrorNote } from "../components/ui";
import { supabase } from "../lib/supabase";

export function SignIn() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const { error } = await supabase.auth.signInWithOtp({
      email: email.trim(),
      options: { emailRedirectTo: window.location.origin },
    });
    setBusy(false);
    if (error) setError(error);
    else setSent(true);
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-5 py-12">
      <img src="/icon.svg" alt="" className="size-12" />
      <h1 className="mt-6 text-2xl font-bold">Clipper</h1>
      <p className="mt-2 text-muted">
        Paste a long video, and your laptop finds the best moments and saves them as short clips to your Google Drive.
      </p>
      {sent ? (
        <div className="mt-8 rounded-2xl border border-line bg-panel p-5" role="status">
          <p className="font-bold">Check your email</p>
          <p className="mt-1 text-muted">
            We sent a sign-in link to {email}. Open it on this device. It can take a minute, and may land in spam.
          </p>
          <button type="button" className="mt-4 text-sm underline" onClick={() => setSent(false)}>
            Use a different email
          </button>
        </div>
      ) : (
        <form onSubmit={submit} className="mt-8 flex flex-col gap-3">
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="min-h-12 rounded-xl border border-line bg-panel px-4"
          />
          <ErrorNote error={error} />
          <Button variant="cut" type="submit" disabled={busy}>
            {busy ? "Sending" : "Send sign-in link"}
          </Button>
        </form>
      )}
      <p className="mt-10 text-sm text-muted">
        <Link to="/privacy" className="underline">Privacy</Link>
        <span className="mx-3" aria-hidden>|</span>
        <Link to="/terms" className="underline">Terms</Link>
      </p>
    </main>
  );
}
