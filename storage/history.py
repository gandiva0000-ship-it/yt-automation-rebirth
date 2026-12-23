"""Persistent topic history and YouTube publishing ledger."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
UTC = timezone.utc


def current_ist_date() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d")


def current_utc_iso() -> str:
    return datetime.now(UTC).isoformat()


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    return dict(default)


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


class TopicHistoryStore:
    """Tracks previously used topics to enforce uniqueness and avoid repetition."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, Any]:
        return _read_json(self.path, {"schema_version": 1, "last_updated": None, "topics": []})

    def used_slugs(self) -> set[str]:
        data = self.load()
        return {str(item.get("slug", "")).strip().lower() for item in data.get("topics", [])}

    def used_titles(self) -> list[str]:
        data = self.load()
        return [str(item.get("title", "")).strip() for item in data.get("topics", []) if item.get("title")]

    def is_duplicate(self, slug: str, title: str) -> bool:
        norm_slug = slug.strip().lower()
        if norm_slug in self.used_slugs():
            return True
        norm_title = " ".join(title.lower().split())
        for existing in self.used_titles():
            if " ".join(existing.lower().split()) == norm_title:
                return True
        return False

    def record_topic(
        self,
        *,
        slug: str,
        title: str,
        pillar: str,
        ist_date: str,
        sources: list[str],
    ) -> None:
        data = self.load()
        topics: list[dict[str, Any]] = list(data.get("topics", []))
        if any(str(t.get("slug", "")).lower() == slug.strip().lower() for t in topics):
            return
        topics.append(
            {
                "slug": slug,
                "title": title,
                "pillar": pillar,
                "ist_date": ist_date,
                "sources": sources,
                "recorded_at_utc": current_utc_iso(),
            }
        )
        data["topics"] = topics
        data["last_updated"] = current_utc_iso()
        _write_json_atomic(self.path, data)


class PublishLedgerStore:
    """Tracks daily YouTube uploads and prevents duplicate daily publishes."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, Any]:
        return _read_json(
            self.path,
            {"schema_version": 1, "last_published_ist_date": None, "uploads": []},
        )

    def has_published_for_date(self, ist_date: str) -> bool:
        data = self.load()
        for entry in data.get("uploads", []):
            if entry.get("ist_date") == ist_date and entry.get("video_id"):
                return True
        return False

    def record_upload(
        self,
        *,
        ist_date: str,
        topic_slug: str,
        hindi_title: str,
        video_id: str,
        privacy_status: str,
    ) -> None:
        data = self.load()
        uploads: list[dict[str, Any]] = list(data.get("uploads", []))
        uploads.append(
            {
                "ist_date": ist_date,
                "topic_slug": topic_slug,
                "hindi_title": hindi_title,
                "video_id": video_id,
                "privacy_status": privacy_status,
                "uploaded_at_utc": current_utc_iso(),
            }
        )
        data["uploads"] = uploads
        data["last_published_ist_date"] = ist_date
        _write_json_atomic(self.path, data)
