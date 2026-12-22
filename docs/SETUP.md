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
   it under **Redirect URLs**. Under **Authentication > Sign In / Providers > Email**, turn
   **Confirm email** off, because the free plan sends very few emails.
6. Open the website and create your account with your email and a password. **The first account that signs in becomes the
   owner**; every other account is refused.

## 3. Google Drive access (Google Cloud)

Clipper uses the `drive.file` permission: it can only see the files it creates itself.

1. Open <https://console.cloud.google.com>. Create a new project named `Clipper Drive`.
   Skip any free-trial or billing offer.
2. **APIs & Services > Library**: search **Google Drive API** and press **Enable**.
3. **APIs & Services > OAuth consent screen** (Google Auth Platform) > **Get started**:
   app name `Clipper`, your email, audience **External**, your email again, agree, **Create**.
4. **Branding**: leave the website links empty. Google doesn't accept a `vercel.app` address there.
5. **Data access > Add or remove scopes**: tick `.../auth/drive.file` and save.
6. **Clients > Create client**: type **Desktop app**, name `Clipper laptop`. Press
   **Download JSON** and save the file as `drive_client.json` in the folder
   `C:\Users\<you>\.clipper\` (create the folder if needed).
7. **Audience**: keep the app in **Testing** and add yourself as a **test user**. Google then ends the
   sign-in every 7 days, and Clipper opens it again for you when you start it.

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
2. Open the `Clipper` folder and double-click **Start Clipper.bat**. This is needed once. It installs
   Python, FFmpeg, Deno and Clipper's packages (10 to 15 minutes), puts a **Clipper** icon on the
   Desktop and opens Clipper. If Windows says "Windows protected your PC", choose
   **More info > Run anyway**.
3. Clipper asks for the **Project address** and **Public key**: copy them from the website,
   **Laptop and settings > Add a laptop**, which opens in Chrome by itself.
4. On the website press **Make a pairing code** and type the code into Clipper.
5. Google opens in Chrome. Pick your account and allow access. If Google shows
   "Google hasn't verified this app", choose **Advanced > Go to Clipper** (it's your own app). If
   Chrome doesn't open, run `.venv\Scripts\python -m clipper drive-login` in the Clipper folder.
6. The website now shows **Your laptop is on and ready**, and the Clipper window minimises itself.

From then on, **double-click the Clipper icon**. It opens the website in Chrome, updates Clipper and
yt-dlp, asks you to sign in to Google again if that has expired, and works out of sight. Leave the
small Clipper window minimised; closing it stops Clipper.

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
| "YouTube is limiting this laptop" | Clipper waits about 3 hours before it asks YouTube again. Meanwhile, paste the path of a video file on the laptop instead of a link. |
| "Your laptop is off" | Double-click the Clipper icon. Jobs wait until it's on. |
| "Google Drive needs reconnecting" | Press **Connect Google Drive** in the Clipper window, or close Clipper and open it again. |
| "The Google client file is missing" | Step 3.6: put `drive_client.json` in `C:\Users\<you>\.clipper\`. |
| Missing FFmpeg or Deno | Close Clipper and double-click Start Clipper.bat; it installs them. |
| Clipper stops or shows an error | Press **Show details** in the Clipper window to see its log. |
| "This Clipper belongs to someone else" | Sign in with the account that signed in first. |

## Clipper Online (Colab, optional)

For **your own channel** only, the Colab notebook adds YouTube's private audience-retention graph
and lets mods mark moments live with `!clip`. It finds moments; it doesn't cut. It needs its own
Google Cloud project with the two YouTube APIs. Follow [ONLINE_SETUP.md](ONLINE_SETUP.md).
