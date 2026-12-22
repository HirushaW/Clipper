import { Route, Routes } from "react-router";
import { Layout } from "./components/Layout";
import { Spinner } from "./components/ui";
import { useLiveUpdates, useOwner, useSession } from "./lib/data";
import { configured, supabase } from "./lib/supabase";
import { Home } from "./pages/Home";
import { Laptop } from "./pages/Laptop";
import { Privacy, Terms } from "./pages/Legal";
import { NewClips } from "./pages/NewClips";
import { NotFound } from "./pages/NotFound";
import { Review } from "./pages/Review";
import { Setup } from "./pages/Setup";
import { SignIn } from "./pages/SignIn";
import { VideoPage } from "./pages/VideoPage";
import { Videos } from "./pages/Videos";

function Signed() {
  const { session, loading } = useSession();
  const owner = useOwner(Boolean(session));
  useLiveUpdates(Boolean(session && owner.data));

  if (loading || (session && owner.isLoading)) return <Spinner label="Opening Clipper" />;
  if (!session) return <SignIn />;
  if (owner.error || owner.data === false) {
    return (
      <main className="mx-auto max-w-md px-5 py-16">
        <h1 className="text-xl font-bold">This Clipper belongs to someone else</h1>
        <p className="mt-3 text-muted">
          Only the first account that signed in can use it. Sign out and use that account, or set up your own copy.
        </p>
        <button type="button" className="mt-6 underline" onClick={() => supabase.auth.signOut()}>
          Sign out
        </button>
      </main>
    );
  }
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="new" element={<NewClips />} />
        <Route path="videos" element={<Videos />} />
        <Route path="v/:id" element={<VideoPage />} />
        <Route path="v/:id/review" element={<Review />} />
        <Route path="laptop" element={<Laptop />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="privacy" element={<Privacy />} />
      <Route path="terms" element={<Terms />} />
      <Route path="*" element={configured ? <Signed /> : <Setup />} />
    </Routes>
  );
}
