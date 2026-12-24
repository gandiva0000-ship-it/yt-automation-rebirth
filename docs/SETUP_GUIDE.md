# Google Cloud, YouTube OAuth & GitHub Actions Setup Guide

Follow these steps once to enable automated private test uploads and, after your approval, daily public publishing at **9:00 AM IST**.

---

## 1. Free API Keys (Required Before Live Runs)

1. **Gemini API Key (Free Tier — ₹0):**
   - Open [Google AI Studio](https://aistudio.google.com/apikey) and click **Create API key**.
   - Add it to `.env` as `GEMINI_API_KEY=...` (local) and GitHub Secret `GEMINI_API_KEY`.
2. **Cloudflare Workers AI (Recommended Primary Image Provider — ₹0, 10,000 neurons/day):**
   - Sign in to [Cloudflare Dashboard](https://dash.cloudflare.com/) (free account, no card required).
   - Copy your **Account ID** (`CLOUDFLARE_ACCOUNT_ID`).
   - Go to **My Profile → API Tokens → Create Token** using the **Workers AI** template (`Account | Workers AI | Read`). Copy into `CLOUDFLARE_API_TOKEN`.
   - *(Fallbacks `ai_horde`, `pollinations`, and `wikimedia_commons` are already wired automatically if Cloudflare is unset.)*

---

## 2. Google Cloud Project & YouTube Data API v3

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a new project (e.g., `rebirth-of-nalanda-yt`).
2. Navigate to **APIs & Services → Library**, search for **YouTube Data API v3**, and click **Enable**.

---

## 3. OAuth Consent Screen

1. Go to **APIs & Services → OAuth consent screen**.
2. Choose **External** (for personal Gmail/YouTube accounts) → **Create**.
3. Fill in:
   - **App name:** `Rebirth of Nalanda Uploader`
   - **User support email** and **Developer contact email:** your Gmail address.
4. On **Scopes**, click **Add or Remove Scopes**, select both `https://www.googleapis.com/auth/youtube.upload` and `https://www.googleapis.com/auth/youtube.readonly` (used to poll video processing status before setting custom thumbnails), and save.
5. On **Test users**, click **Add Users** and add the exact Google account that owns your **Rebirth of Nalanda** YouTube channel. Keep Publishing Status as **Testing** while running private test uploads.

---

## 4. OAuth 2.0 Client Creation

1. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID**.
2. Set **Application type** to **Desktop app** (e.g., `Nalanda Desktop Client`).
3. Click **Create** and download the JSON file (keep it outside Git or in the project root — `*client_secret*.json` is gitignored).

---

## 5. Authenticate Channel & Generate Refresh Token

Run the helper locally using your project virtual environment:

```powershell
.\.venv\Scripts\python.exe scripts/generate_youtube_token.py --client-secrets path\to\client_secret.json
```

1. Sign in with the Google account that owns the **Rebirth of Nalanda** YouTube channel (select the Brand Account / channel if prompted).
2. Grant `youtube.upload` permission.
3. Copy the printed refresh token into:
   - Local `.env`: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`, `YOUTUBE_PRIVACY_STATUS=private`

---

## 6. GitHub Repository Secrets & Variables

In your private GitHub repository (`Settings → Secrets and variables → Actions`):

### Repository Secrets (`Secrets` tab)
- `GEMINI_API_KEY`
- `CLOUDFLARE_ACCOUNT_ID`
- `CLOUDFLARE_API_TOKEN`
- `YOUTUBE_CLIENT_ID`
- `YOUTUBE_CLIENT_SECRET`
- `YOUTUBE_REFRESH_TOKEN`
- *(Optional)* `AI_HORDE_API_KEY`, `POLLINATIONS_API_KEY`, `PIXABAY_API_KEY`

### Repository Variables (`Variables` tab, optional)
- `YOUTUBE_PRIVACY_STATUS` = `private` *(keep `private` until test Short is approved!)*
- `IMAGE_PROVIDER` = `cloudflare`
- `TTS_PROVIDER` = `edge_tts`

---

## 7. Private Upload Testing

1. Locally: `.\.venv\Scripts\python.exe main.py --dry-run` (inspect `output/<date>/final_short.mp4`).
2. Private YouTube test: `.\.venv\Scripts\python.exe main.py --publish --privacy private`.
3. Or trigger GitHub Actions **Manual Pipeline Run & Test** (`dry_run=false`, `privacy_status=private`).

---

## 8. Activating Public Daily Publishing

> **Important YouTube API Compliance Note:** Unverified Google Cloud OAuth apps created after July 2020 that have not passed YouTube's API Compliance Audit have API uploads locked to **private** by YouTube. Before switching `YOUTUBE_PRIVACY_STATUS` to `public`, complete Google's OAuth App Verification / YouTube API audit (or test whether your project permits public visibility) and verify one test Short first.

Once verified and approved:
1. Update GitHub Actions Repository Variable `YOUTUBE_PRIVACY_STATUS` from `private` to `public`.
2. Daily uploads will run automatically at **9:00 AM IST (`30 3 * * *` UTC)** via `.github/workflows/daily_upload.yml`.
