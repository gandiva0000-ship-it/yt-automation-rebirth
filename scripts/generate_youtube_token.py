"""Interactive one-time helper to generate a YouTube OAuth 2.0 refresh token locally.

Usage:
  python scripts/generate_youtube_token.py --client-secrets client_secret.json
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate YouTube OAuth 2.0 refresh token.")
    parser.add_argument(
        "--client-secrets",
        type=Path,
        default=None,
        help="Path to downloaded Google Cloud OAuth client_secret_*.json file.",
    )
    args = parser.parse_args()

    if args.client_secrets and args.client_secrets.exists():
        flow = InstalledAppFlow.from_client_secrets_file(str(args.client_secrets), SCOPES)
    else:
        cid = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
        csec = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
        if not cid or not csec:
            print(
                "Error: Provide --client-secrets path/to/client_secret.json OR set "
                "YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET in .env.",
                file=sys.stderr,
            )
            return 1
        client_config = {
            "installed": {
                "client_id": cid,
                "client_secret": csec,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        }
        flow = InstalledAppFlow.from_client_config(client_config, SCOPES)

    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    if not creds.refresh_token:
        print(
            "Warning: Google did not return a refresh_token. Revoke previous app access at "
            "https://myaccount.google.com/permissions and re-run.",
            file=sys.stderr,
        )
        return 1

    print("\nOAuth authorization succeeded! Store these securely in .env and GitHub Secrets (NEVER commit):")
    print("YOUTUBE_REFRESH_TOKEN=<printed below — clear terminal history after copying>")
    print(creds.refresh_token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
