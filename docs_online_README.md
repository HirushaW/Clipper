# Clipper Online

Find the best moments of **your own** YouTube streams **without downloading the video**, then cut
them online in YouTube Studio. Runs free in Google Colab. Setup: **[SETUP.md](SETUP.md)**.

## What it reads (all text and numbers, no video)
| Signal | Where from | Official? |
|---|---|---|
| What you said (auto-captions with timestamps) | YouTube Data API `captions.download` | yes |
| Where viewers rewatched / skipped to | YouTube Analytics API audience retention (100 points per video) | yes |
| Live viewer jumps per minute | YouTube Analytics API `peakConcurrentViewers` by `livestreamPosition` | yes |
| Live chat | recorded during the stream with `liveChatMessages.list`, or the chat replay read by yt-dlp afterwards | live: yes / replay: no |
| `!clip` commands in chat | the chat above | - |
| Public "most replayed" graph | yt-dlp (only used when your retention data is missing) | no |

## How it scores
1. Each signal becomes a 0-1 value per second. Chat and captions are compared with the normal level
   in the 5 minutes around them (relative jump above the rolling median, scaled by its 99th
   percentile), so busy and quiet streams compare fairly and sparse signals stay graded. Chat is moved
   back 8 s because people type after they see something. Retention and "most replayed" use the
   bumps above their own trend; the first 3 % and last 2 % of the video are ignored.
2. Weighted sum (default: chat 0.4, retention 0.3, captions 0.2, viewers 0.1, `!clip` 0.5); missing
   signals are left out and the rest re-weighted.
3. The best 20-60 s windows are picked greedily, at least 2 minutes apart, with the peak about 60 %
   into the clip. Start and end are moved to caption-line boundaries so clips don't cut mid-sentence.
4. Optional: a free AI (Groq or Gemini) reads the text of each candidate, re-ranks them, and writes
   titles. Only text is sent.

Output: a table with start/end times, title, why it was picked and a link, saved as CSV and JSON in
`My Drive/ClipperOnline/results`.

## Run the tests
```bash
cd online
pip install -e ".[extras,test]" nbformat ipython
pytest -q
```
The tests build the real Google API clients from Google's bundled API definitions and check every
request against them with a fake network, run the notebook's own cells with Colab stubbed out,
and check the scoring on synthetic streams. They don't call YouTube for real.

## Privacy and rules
- Works only on videos of the channel you sign in with (it checks).
- Read-only: it never uploads, edits or posts anything.
- Your sign-in token is stored only in your own Google Drive (`ClipperOnline/youtube_token.json`).
