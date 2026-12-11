import { Link } from "react-router";

export function NotFound() {
  return (
    <div className="py-10">
      <h1 className="text-xl font-bold">This page doesn't exist</h1>
      <p className="mt-3 text-muted">
        The link may be old, or the video was deleted. <Link to="/" className="text-ink underline">Go home</Link>
      </p>
    </div>
  );
}
