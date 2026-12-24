"""Interactive one-time helper to generate a YouTube OAuth 2.0 refresh token locally.

Usage:
  python scripts/generate_youtube_token.py --save-to-env
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
load_dotenv(ENV_PATH, override=False)

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def _upsert_env_key(env_path: Path, key: str, value: str) -> None:
    content = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    line = f"{key}={value}"
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.MULTILINE)
    if pattern.search(content):
        updated = pattern.sub(line, content, count=1)
    else:
        sep = "" if (not content or content.endswith("\n")) else "\n"
        updated = f"{content}{sep}{line}\n"
    env_path.write_text(updated, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate YouTube OAuth 2.0 refresh token.")
    parser.add_argument(
        "--client-secrets",
        type=Path,
        default=None,
        help="Path to downloaded Google Cloud OAuth client_secret_*.json file.",
    )
    parser.add_argument(
        "--save-to-env",
        action="store_true",
        help="Write YOUTUBE_REFRESH_TOKEN directly to .env without printing the token.",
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

    if args.save_to_env:
        _upsert_env_key(ENV_PATH, "YOUTUBE_REFRESH_TOKEN", creds.refresh_token)
        print("OAuth authorization succeeded! YOUTUBE_REFRESH_TOKEN saved to .env (redacted).")
        return 0

    print("\nOAuth authorization succeeded! Store this securely in .env and GitHub Secrets (NEVER commit):")
    print(creds.refresh_token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
