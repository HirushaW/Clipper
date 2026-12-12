import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { isSource } from "../lib/format";
import { Button } from "./ui";

/** The one thing Clipper is for: paste a link. */
export function LinkBox({ autoFocus = false }: { autoFocus?: boolean }) {
  const [link, setLink] = useState("");
  const [problem, setProblem] = useState("");
  const navigate = useNavigate();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!isSource(link)) {
      setProblem("Paste a full link that starts with https://, or the path of a video file on your laptop.");
      return;
    }
    navigate(`/new?link=${encodeURIComponent(link.trim().replace(/^"(.*)"$/, "$1"))}`);
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <label htmlFor="link" className="font-display text-lg font-bold">
        Paste a video or stream link
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          id="link"
          type="text"
          inputMode="url"
          autoFocus={autoFocus}
          placeholder="https://www.youtube.com/watch?v=  or  C:\Videos\stream.mp4"
          value={link}
          onChange={(e) => {
            setLink(e.target.value);
            setProblem("");
          }}
          aria-invalid={Boolean(problem)}
          aria-describedby={problem ? "link-problem" : undefined}
          className="min-h-13 flex-1 rounded-xl border border-line bg-page px-4 text-base"
        />
        <Button variant="cut" type="submit" className="min-h-13 px-6">
          Next
        </Button>
      </div>
      {problem && (
        <p id="link-problem" className="text-sm text-chat">
          {problem}
        </p>
      )}
    </form>
  );
}
