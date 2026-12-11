import type { ReactNode } from "react";
import { Link } from "react-router";

function Page({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto max-w-2xl px-5 py-12">
      <Link to="/" className="flex items-center gap-2 font-display font-bold">
        <img src="/icon.svg" alt="" className="size-7" /> Clipper
      </Link>
      <h1 className="mt-8 text-2xl font-bold">{title}</h1>
      <p className="mt-1 text-sm text-muted">Last updated 11 December 2026</p>
      <div className="mt-6 flex max-w-prose flex-col gap-4 [&_h2]:mt-4 [&_h2]:text-lg [&_h2]:font-bold [&_li]:ml-5 [&_li]:list-disc">
        {children}
      </div>
    </main>
  );
}

export function Privacy() {
  return (
    <Page title="Privacy">
      <p>
        Clipper is a personal tool. It finds the best moments in a long video and saves short clips to the owner's own
        Google Drive. It is run by one person for their own use and is not a business.
      </p>
      <h2>What Clipper stores</h2>
      <ul>
        <li>Your email address, to sign you in.</li>
        <li>The video links you paste, the settings you pick, and the list of clips made (times, titles, reasons).</li>
        <li>Simple status from your own laptop: whether it's on, processor and memory use, and free disk space.</li>
      </ul>
      <p>This is kept in a Supabase database that only your signed-in account can read.</p>
      <h2>Google Drive</h2>
      <p>
        Clipper asks for the Google Drive permission called drive.file. With it, Clipper can only see and change the files
        it created itself: the clips and their folders. It can't see any other file in your Drive. The permission is
        given to the Clipper program on your own laptop, and the sign-in key stays on that laptop. Clipper's use of
        information received from Google APIs follows the Google API Services User Data Policy, including the Limited
        Use requirements.
      </p>
      <h2>What Clipper doesn't do</h2>
      <ul>
        <li>It doesn't sell or share your data, show ads, or use it to train AI.</li>
        <li>It doesn't post anything anywhere. You choose what to upload.</li>
      </ul>
      <h2>AI titles</h2>
      <p>
        If you turn on AI titles, the words spoken in each clip are sent to the AI service you chose (Groq or Google
        Gemini) to write a title. Leave it off and nothing is sent.
      </p>
      <h2>Deleting your data</h2>
      <p>
        Skip a clip and it moves to Drive's bin. To remove everything, delete the Clipper folder in Drive, remove access at
        myaccount.google.com under Security, Third-party apps, and delete the Supabase project.
      </p>
    </Page>
  );
}

export function Terms() {
  return (
    <Page title="Terms">
      <p>Clipper is free software for personal use, provided as it is, without any guarantee.</p>
      <h2>Your videos, your responsibility</h2>
      <p>
        Only clip videos you own or have the creator's permission to clip. Before each video you confirm this. You are
        responsible for following YouTube's Terms of Service and copyright law, including where you post clips.
      </p>
      <h2>Fair use of services</h2>
      <p>
        Clipper uses free services (Supabase, Vercel, Google Drive and, if you choose, Groq or Gemini) under their own
        terms and limits. If a service changes its limits, parts of Clipper may stop working.
      </p>
      <h2>Contact</h2>
      <p>Questions go to the owner of this Clipper through the repository where it's published.</p>
    </Page>
  );
}
