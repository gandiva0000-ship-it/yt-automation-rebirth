"""YouTube Data API v3 OAuth 2.0 uploader for Rebirth of Nalanda."""

from __future__ import annotations

import logging
import mimetypes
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

YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
TOKEN_URI = "https://oauth2.googleapis.com/token"
VALID_PRIVACY = {"private", "unlisted", "public"}
YOUTUBE_THUMBNAIL_MAX_BYTES = 50 * 1024 * 1024


class MissingYouTubeCredentialsError(RuntimeError):
    """Raised when YouTube OAuth credentials are missing."""


@dataclass
class YouTubeUploadResult:
    video_id: str
    url: str
    privacy_status: str
    thumbnail_uploaded: bool
    thumbnail_status_detail: str = ""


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
            scopes=YOUTUBE_SCOPES,
        )
        creds.refresh(Request())
        return build("youtube", "v3", credentials=creds, cache_discovery=False)

    @staticmethod
    def _wait_for_processing_succeeded(
        service,
        video_id: str,
        *,
        max_polls: int = 12,
        poll_interval_sec: float = 5.0,
    ) -> tuple[bool, str]:
        """Poll videos.list(part='processingDetails') until processingStatus == 'succeeded'."""
        for attempt in range(1, max_polls + 1):
            try:
                resp = service.videos().list(part="processingDetails", id=video_id).execute()
                items = resp.get("items", [])
                if items:
                    status = str(
                        items[0].get("processingDetails", {}).get("processingStatus", "")
                    ).lower()
                    if status == "succeeded":
                        return True, "processingStatus=succeeded"
                    if status in ("failed", "terminated"):
                        return False, f"processingStatus={status}"
                if attempt < max_polls:
                    time.sleep(poll_interval_sec)
            except HttpError as exc:
                status_code = getattr(exc.resp, "status", None)
                if status_code in (403, 401):
                    return False, f"processingDetails check forbidden ({status_code}); check youtube.readonly scope"
                if status_code in (500, 502, 503, 504) and attempt < max_polls:
                    time.sleep(poll_interval_sec)
                    continue
                return False, f"processingDetails HttpError ({status_code})"
            except Exception as exc:
                return False, f"processingDetails error: {type(exc).__name__}"
        return False, "processingStatus timed out before succeeded"

    @staticmethod
    def _set_thumbnail_with_retry(
        service,
        *,
        video_id: str,
        thumbnail_path: Path,
        max_retries: int = 3,
    ) -> tuple[bool, str]:
        if not thumbnail_path.exists():
            return False, "thumbnail file missing"
        size_bytes = thumbnail_path.stat().st_size
        if size_bytes < 4 or size_bytes > YOUTUBE_THUMBNAIL_MAX_BYTES:
            return False, f"thumbnail size {size_bytes} outside YouTube 4B..50MiB limit"

        mime, _ = mimetypes.guess_type(str(thumbnail_path))
        if mime not in ("image/jpeg", "image/png"):
            mime = "image/jpeg"

        for attempt in range(1, max_retries + 1):
            try:
                service.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(thumbnail_path), mimetype=mime),
                ).execute()
                return True, "thumbnails.set succeeded"
            except HttpError as exc:
                status_code = getattr(exc.resp, "status", None)
                err_text = str(exc).lower()
                if status_code == 403 and "quota" in err_text:
                    return False, "thumbnails.set skipped: YouTube API quotaExceeded"
                if status_code == 403:
                    return False, "thumbnails.set forbidden (403): verify YouTube channel Intermediate Features (phone verification)"
                if status_code == 429:
                    return False, "thumbnails.set rate limited (429)"
                if status_code in (500, 502, 503, 504) and attempt < max_retries:
                    time.sleep(2.0 * (2**attempt))
                    continue
                return False, f"thumbnails.set HttpError ({status_code})"
            except Exception as exc:
                if attempt < max_retries:
                    time.sleep(2.0)
                    continue
                return False, f"thumbnails.set error: {type(exc).__name__}"

        return False, "thumbnails.set exhausted retries"

    def upload_short(
        self,
        *,
        video_path: Path,
        thumbnail_path: Path | None,
        metadata: VideoMetadata,
        privacy_status: str = "private",
        contains_synthetic_media: bool = True,
        youtube_service=None,
        poll_interval_sec: float = 5.0,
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
        thumb_detail = "no thumbnail provided"

        if thumbnail_path and thumbnail_path.exists():
            processed_ok, proc_detail = self._wait_for_processing_succeeded(
                service,
                video_id,
                poll_interval_sec=poll_interval_sec,
            )
            if processed_ok:
                thumb_ok, thumb_detail = self._set_thumbnail_with_retry(
                    service,
                    video_id=video_id,
                    thumbnail_path=thumbnail_path,
                )
            else:
                thumb_detail = f"thumbnail skipped ({proc_detail})"
                logger.warning("Thumbnail skipped for video %s: %s", video_id, thumb_detail)

        return YouTubeUploadResult(
            video_id=video_id,
            url=f"https://www.youtube.com/shorts/{video_id}",
            privacy_status=privacy,
            thumbnail_uploaded=thumb_ok,
            thumbnail_status_detail=thumb_detail,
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
