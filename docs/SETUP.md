# Clipper setup (once, about 30 minutes)

Everything here is free and needs no credit card. Do the steps in order.

## 1. Database (Supabase)

1. Sign in at <https://supabase.com> and create a **new project** (Free plan). Pick the region
   closest to you. Save the database password somewhere safe (Clipper doesn't need it).
2. Open **SQL Editor**, paste the whole of [`supabase/schema.sql`](../supabase/schema.sql), and press
   **Run**. It's safe to run again after an update.
3. Open **Project settings > API** and note two values: the **Project URL** and the
   **publishable (anon) key**. Never use the secret (service role) key anywhere in Clipper.

A free project pauses after a week without use. Open the website once a week, or unpause it from the
Supabase dashboard.

## 2. Website (Vercel)

1. Sign in at <https://vercel.com> with GitHub and choose **Add New > Project**.
2. Import the `Clipper` repository. Set **Root Directory** to `web`. Framework: **Vite**.
3. Under **Environment Variables** add:
   - `VITE_SUPABASE_URL` = the Project URL
   - `VITE_SUPABASE_KEY` = the publishable key
4. **Deploy**. Note the address, like `https://clipper-yourname.vercel.app`.
5. Back in Supabase: **Authentication > URL Configuration**. Set **Site URL** to that address and add
   it under **Redirect URLs**.
6. Open the website and sign in with your email. **The first account that signs in becomes the
   owner**; every other account is refused.

## 3. Google Drive access (Google Cloud)

Clipper uses the `drive.file` permission: it can only see the files it creates itself.

1. Open <https://console.cloud.google.com>. Create a new project named `Clipper Drive`.
   Skip any free-trial or billing offer.
2. **APIs & Services > Library**: search **Google Drive API** and press **Enable**.
3. **APIs & Services > OAuth consent screen** (Google Auth Platform) > **Get started**:
   app name `Clipper`, your email, audience **External**, your email again, agree, **Create**.
4. **Branding**: add your website address as the **home page**, `<website>/privacy` as the
   **privacy policy** and `<website>/terms` as the **terms of service**.
5. **Data access > Add or remove scopes**: tick `.../auth/drive.file` and save.
6. **Clients > Create client**: type **Desktop app**, name `Clipper laptop`. Press
   **Download JSON** and save the file as `drive_client.json` in the folder
   `C:\Users\<you>\.clipper\` (create the folder if needed).
7. **Audience > Publish app**. With only `drive.file`, Google doesn't need to review it. If you leave
   it in Testing instead, add yourself as a test user and expect to sign in again every 7 days.

Plan B, no Google Cloud at all: install **Google Drive for desktop**, then in
`C:\Users\<you>\.clipper\worker.json` set `"save_mode": "folder"` and
`"folder": "G:\\My Drive\\Clipper"` (your Drive letter may differ). Clips are copied there and Drive
syncs them.

## 4. Laptop

1. Install Git if you don't have it (`winget install Git.Git`), then in PowerShell:
   ```powershell
   cd $HOME\Desktop
   git clone https://github.com/HirushaW/Clipper.git
   ```
2. Open the `Clipper` folder and double-click **Start Clipper.bat**. The first time it installs
   Python, FFmpeg, Deno and Clipper's packages (10 to 15 minutes). If Windows says
   "Windows protected your PC", choose **More info > Run anyway**.
3. It asks for the **Project address** and **Public key**: copy them from the website,
   **Laptop and settings > Add a laptop**.
4. On the website press **Make a pairing code** and type the code into the black window.
5. A browser opens for Google Drive. Pick your account and allow access. If Google shows
   "Google hasn't verified this app", choose **Advanced > Go to Clipper** (it's your own app).
6. The website now shows **Your laptop is on and ready**. Keep the black window open (you can
   minimise it). Close it to stop. Next time, double-click Start Clipper.bat again: it updates
   Clipper and yt-dlp by itself.

## 5. First test

Paste a link on the website's Home page, tick the permission box and press **Make clips**. Watch
the Moment Map fill in and the clips arrive one by one. They're also in **My Drive > Clipper**.

## Optional: AI titles

On **Laptop and settings > AI titles** choose Groq (<https://console.groq.com>, free key) or Gemini
(<https://aistudio.google.com>, free key, 18 and over; Google may use free-tier text to improve its
products). Only the words spoken in each clip are sent.

## If something goes wrong

| What you see | What to do |
|---|---|
| "Sign in to confirm you're not a bot" | Wait an hour and press Try again. Don't use cookies from your main Google account. |
| "Your laptop is off" | Double-click Start Clipper.bat. Jobs wait until it's on. |
| "Google Drive needs reconnecting" | Close the window and start it again; it opens Google sign-in. |
| "The Google client file is missing" | Step 3.6: put `drive_client.json` in `C:\Users\<you>\.clipper\`. |
| Missing FFmpeg or Deno | Close the window and start Start Clipper.bat again; it installs them. |
| "This Clipper belongs to someone else" | Sign in with the account that signed in first. |

## Clipper Online (Colab, optional)

For **your own channel** only, the Colab notebook adds YouTube's private audience-retention graph
and lets mods mark moments live with `!clip`. It finds moments; it doesn't cut. It needs its own
Google Cloud project with the two YouTube APIs. Follow [ONLINE_SETUP.md](ONLINE_SETUP.md).
