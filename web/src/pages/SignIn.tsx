import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Button, ErrorNote } from "../components/ui";
import { supabase } from "../lib/supabase";

/** Turn Supabase's wording into something a person can act on. */
export function signInProblem(error: { message?: string; status?: number; code?: string }): string {
  const text = (error.message ?? "").toLowerCase();
  if (error.status === 429 || text.includes("rate limit") || text.includes("too many") || text.includes("seconds")) {
    return "Too many emails were sent just now. Sign in with your password instead, or try the email link again in an hour.";
  }
  if (text.includes("invalid login") || text.includes("invalid credentials")) {
    return "That email and password don't match. Check them, or create the account if you haven't yet.";
  }
  if (text.includes("already registered") || text.includes("already been registered")) {
    return "This email already has an account. Choose Sign in, or use the email link below.";
  }
  if (text.includes("password") && text.includes("characters")) return "Use a password with at least 8 characters.";
  if (text.includes("email not confirmed")) return "This email isn't confirmed yet. Use the email link below, or open the earlier email from Clipper.";
  if (text.includes("failed to fetch") || text.includes("network")) return "Can't reach the server. Check your connection and try again.";
  return error.message || "Sign-in didn't work. Try again.";
}

type Mode = "password" | "link";

export function SignIn() {
  const [mode, setMode] = useState<Mode>("password");
  const [creating, setCreating] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "link") {
        const { error } = await supabase.auth.signInWithOtp({
          email: email.trim(),
          options: { emailRedirectTo: window.location.origin },
        });
        if (error) setError(signInProblem(error));
        else setSent(true);
      } else if (creating) {
        const { data, error } = await supabase.auth.signUp({ email: email.trim(), password });
        if (error) setError(signInProblem(error));
        else if (!data.session) setSent(true); // the project still asks for email confirmation
      } else {
        const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
        if (error) setError(signInProblem(error));
      }
    } catch (e) {
      setError(signInProblem({ message: e instanceof Error ? e.message : String(e) }));
    } finally {
      setBusy(false);
    }
  }

  const input = "min-h-12 rounded-xl border border-line bg-panel px-4";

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
            We sent a link to {email}. Open it on this device. It can take a minute, and may land in spam.
          </p>
          <button type="button" className="mt-4 text-sm underline" onClick={() => setSent(false)}>
            Go back
          </button>
        </div>
      ) : (
        <form onSubmit={submit} className="mt-8 flex flex-col gap-3">
          <label htmlFor="email">Email</label>
          <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className={input} />
          {mode === "password" && (
            <>
              <label htmlFor="password">{creating ? "Choose a password (8 or more characters)" : "Password"}</label>
              <input
                id="password"
                type="password"
                required
                minLength={creating ? 8 : undefined}
                autoComplete={creating ? "new-password" : "current-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={input}
              />
            </>
          )}
          <ErrorNote error={error} />
          <Button variant="cut" type="submit" disabled={busy}>
            {busy ? "One moment" : mode === "link" ? "Send sign-in link" : creating ? "Create account" : "Sign in"}
          </Button>
          <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
            {mode === "password" && (
              <button type="button" className="min-h-11 underline" onClick={() => { setCreating(!creating); setError(null); }}>
                {creating ? "I already have an account" : "Create an account"}
              </button>
            )}
            <button type="button" className="min-h-11 underline" onClick={() => { setMode(mode === "password" ? "link" : "password"); setError(null); }}>
              {mode === "password" ? "Email me a sign-in link instead" : "Use a password instead"}
            </button>
          </div>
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
