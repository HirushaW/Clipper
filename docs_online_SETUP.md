# Clipper Online: one-time setup (about 15 minutes)

You do this once. Everything is free and needs no credit card.
Use the **same Google account that owns your YouTube channel** in every step.

> Why so many steps? Clipper Online reads data that only *you* can see (your retention graph,
> your captions). Google requires your own small "app" in Google Cloud for that. Nobody else
> can use it, and it never posts or changes anything on your channel.

---

## Step 1. Create a Google Cloud project
1. Open <https://console.cloud.google.com> and sign in with your channel's Google account.
2. Accept the terms if asked. **Skip** any "free trial" or billing offer: it isn't needed.
3. At the top, click the project picker > **New project**. Name it `Clipper Online` > **Create**.
4. Make sure `Clipper Online` is selected in the project picker at the top.

## Step 2. Switch on the two YouTube APIs
1. Menu (☰) > **APIs & Services** > **Library**.
2. Search **YouTube Data API v3** > open it > **Enable**.
3. Go back to the Library, search **YouTube Analytics API** > open it > **Enable**.

## Step 3. Set up the sign-in screen (Google Auth Platform)
1. Menu (☰) > **APIs & Services** > **OAuth consent screen**. This opens **Google Auth Platform**.
   If you see **Get started**, click it.
2. **App information:** App name `Clipper Online`, User support email = your email > **Next**.
3. **Audience:** choose **External** > **Next**.
4. **Contact information:** your email > **Next**. Tick the agreement > **Continue** > **Create**.

## Step 4. Add yourself as a test user
1. In Google Auth Platform, click **Audience** on the left.
2. Publishing status stays **Testing**. Don't publish.
3. Under **Test users** > **Add users** > type your channel's Gmail address > **Save**.

> In Testing mode Google asks you to sign in again every **7 days**. That's normal: the notebook
> tells you when, and it takes 30 seconds.

## Step 5. Create the OAuth client and download its file
1. In Google Auth Platform, click **Clients** on the left > **Create client**.
2. **Application type: Desktop app** (not "Web application"). Name: `Clipper Colab` > **Create**.
3. A box shows your client. Click **Download JSON** **now**: Google shows the secret only at this
   moment. (If you missed it: open the client, add a new secret, and download again.)
4. You get a file named like `client_secret_123-abc.apps.googleusercontent.com.json`. Keep it private.

## Step 6. Open the notebook
1. Open the notebook in Colab:
   <https://colab.research.google.com/github/HirushaW/Clipper/blob/main/online/notebooks/Clipper_Online_Colab.ipynb>
2. **File > Save a copy in Drive**, so your settings stay. Work in that copy from now on.
3. The first time you run cell 2 it asks you to **upload the JSON file** from step 5. It keeps it in
   **My Drive > ClipperOnline**, so you upload it only once.

(Optional instead of uploading: click the **key icon** (Secrets) in Colab's left bar > **Add new secret**,
name `CLIENT_SECRET_JSON`, paste the whole JSON file as the value, and switch **Notebook access** on.)

## Step 7 (optional). Free AI titles
The tool works without AI. With a free key, an AI re-ranks the moments and writes titles.
Only text is sent (what you said + some chat lines), never video.

- **Groq:** sign up at <https://console.groq.com> > **API Keys** > **Create API Key**.
  Add a Colab secret `GROQ_API_KEY` with that key (Notebook access on).
- **Gemini:** <https://aistudio.google.com> > **Get API key** > create a key.
  Add a Colab secret `GEMINI_API_KEY`. Gemini's free tier requires you to be 18+, and Google may
  use free-tier text to improve its products.

Then choose `groq` or `gemini` in step 4 of the notebook.

## Step 8. First run
1. Run **cell 1** (install) and **cell 2** (sign in).
2. Cell 2 asks to connect Google Drive: allow it (results and your sign-in are saved in
   **My Drive > ClipperOnline**).
3. It prints a long link. Open it and choose **your channel's account** (if your channel is a
   Brand Account, pick the channel when Google asks).
4. Google says **"Google hasn't verified this app"**. That's expected, because it's your own app:
   click **Continue** (on some screens: **Advanced** > **Go to Clipper Online**).
5. **Tick all boxes** > **Continue**.
6. The next page **won't load** ("This site can't be reached", address starts with
   `http://localhost/?...code=...`). That's correct. **Copy the whole address** from the address
   bar at the top of that page, go back to Colab, paste it into the box, and press Enter.
   Don't type your email into the box. If you paste the wrong thing, the box asks again.
7. You see `Signed in as: <your channel>`. Done.

The code in that address works once and only for a few minutes. If the cell says sign-in failed,
just run cell 2 again.

---

## Daily use
- **While live (optional):** run cells 1, 2 and 3 and keep the tab open. Tell mods to type `!clip`
  at great moments.
- **After the stream (best after 1-2 days):** run cells 1, 2 and 4 with the stream's link.
- **Cut:** YouTube Studio > Content > your stream > **Clips and Shorts** > type each start/end time.

## Free limits to know
| What | Free limit | Clipper uses |
|---|---|---|
| YouTube Data API | 10,000 units/day | ~250 per analysed stream; chat recording ~5,400 per 3-hour stream |
| YouTube Analytics API | separate quota | 2 requests per stream |
| Colab (free) | up to 12 h per session | a few minutes per stream; the chat recorder runs as long as the stream |
| Groq / Gemini | small daily caps | 1 request per stream |

## If something goes wrong
| Message | Fix |
|---|---|
| "An API is not switched on" | Step 2: enable both APIs, wait 2 minutes, run again. |
| "This OAuth client is a 'Web application'" | Step 5: create a **Desktop app** client. |
| "access_denied" / "has not completed the Google verification process" | Step 4: add your Gmail as a test user. |
| "Google Drive did not connect" / "mount failed" | The cell carries on without Drive (you'll sign in again next session). To fix: Runtime > Disconnect and delete runtime, run cell 2 again and allow Drive access for the same Google account. |
| "This video belongs to another channel" | You signed in with a different account. Delete `My Drive/ClipperOnline/youtube_token.json` and run cell 2 again. |
| "No retention data yet" / "No finished caption track yet" | Normal right after a stream. Try again in 1-2 days. |
| "Public extras skipped: ... not a bot" | YouTube blocked the chat-replay reader on Colab. Record the chat live next time (cell 3). |
| "Daily YouTube API quota used up" | Resets at midnight Pacific Time. |
