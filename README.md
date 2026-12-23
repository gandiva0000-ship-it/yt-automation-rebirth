# Rebirth of Nalanda

Fully automated Hindi YouTube Shorts generation and publishing system dedicated to **Ancient Nalanda University**, Indian civilisation, forgotten discoveries, ancient scholars, manuscripts, and historical mysteries.

## Status

- **Current Phase:** Project Initialization Complete (awaiting Phase 2 verification approval)
- **Publishing Safety:** Configured to `YOUTUBE_PRIVACY_STATUS=private` by default until end-to-end validation is approved.

## Setup (Local)

```powershell
# Activate independent virtual environment
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt

# Configure credentials in .env (never commit .env)
# Verify environment
python main.py --check-env
```
