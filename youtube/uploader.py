"""YouTube Data API v3 OAuth 2.0 uploader for Rebirth of Nalanda."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from agents.schemas import VideoMetadata

logger = logging.getLogger(__name__)

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
TOKEN_URI = "https://oauth2.googleapis.com/token"
VALID_PRIVACY = {"private", "unlisted", "public"}


class MissingYouTubeCredentialsError(RuntimeError):
    """Raised when YouTube OAuth credentials are missing."""


@dataclass
class YouTubeUploadResult:
    video_id: str
    url: str
    privacy_status: str
    thumbnail_uploaded: bool


class YouTubeUploader:
    """Resumable YouTube Data API v3 uploader authenticated via OAuth 2.0 refresh token."""

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        refresh_token: str,
    ) -> None:
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.refresh_token = refresh_token.strip()

    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    def _build_service(self):
        if not self.is_configured():
            raise MissingYouTubeCredentialsError(
                "Missing YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, or YOUTUBE_REFRESH_TOKEN."
            )
        creds = Credentials(
            token=None,
            refresh_token=self.refresh_token,
            token_uri=TOKEN_URI,
            client_id=self.client_id,
            client_secret=self.client_secret,
            scopes=[YOUTUBE_UPLOAD_SCOPE],
        )
        creds.refresh(Request())
        return build("youtube", "v3", credentials=creds, cache_discovery=False)

    def upload_short(
        self,
        *,
        video_path: Path,
        thumbnail_path: Path | None,
        metadata: VideoMetadata,
        privacy_status: str = "private",
        contains_synthetic_media: bool = True,
        youtube_service=None,
    ) -> YouTubeUploadResult:
        privacy = privacy_status.strip().lower()
        if privacy not in VALID_PRIVACY:
            raise ValueError(f"Invalid privacy_status {privacy!r}; expected one of {VALID_PRIVACY}")
        if not video_path.exists():
            raise FileNotFoundError(f"Video file not found: {video_path}")

        service = youtube_service or self._build_service()

        description = metadata.hindi_description.strip()
        hashtags_line = " ".join(metadata.hashtags)
        if hashtags_line and hashtags_line not in description:
            description = f"{description}\n\n{hashtags_line}"

        body: dict[str, object] = {
            "snippet": {
                "title": metadata.hindi_title[:100],
                "description": description[:4900],
                "tags": metadata.tags[:20],
                "categoryId": metadata.category_id,
                "defaultLanguage": "hi",
                "defaultAudioLanguage": "hi",
            },
            "status": {
                "privacyStatus": privacy,
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": contains_synthetic_media,
            },
        }

        media = MediaFileUpload(
            str(video_path),
            mimetype="video/mp4",
            chunksize=4 * 1024 * 1024,
            resumable=True,
        )
        request = service.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        response = self._execute_resumable_upload(request)
        video_id = str(response["id"])
        thumb_ok = False

        if thumbnail_path and thumbnail_path.exists():
            try:
                service.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg"),
                ).execute()
                thumb_ok = True
            except Exception as exc:
                logger.warning("Thumbnail upload skipped/failed for video %s: %s", video_id, exc)

        return YouTubeUploadResult(
            video_id=video_id,
            url=f"https://www.youtube.com/shorts/{video_id}",
            privacy_status=privacy,
            thumbnail_uploaded=thumb_ok,
        )

    @staticmethod
    def _execute_resumable_upload(request, max_retries: int = 4) -> dict:
        response = None
        retry = 0
        while response is None:
            try:
                _, response = request.next_chunk()
            except HttpError as exc:
                if exc.resp.status in (500, 502, 503, 504) and retry < max_retries:
                    retry += 1
                    time.sleep(2.0 * (2**retry))
                    continue
                raise
        return response
