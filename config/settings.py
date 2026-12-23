"""Typed configuration loader combining environment variables and settings.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class DurationRange(BaseModel):
    min: int = 40
    max: int = 58


class ChannelConfig(BaseModel):
    name: str = "Rebirth of Nalanda"
    language: str = "hi"
    format: str = "shorts"
    aspect_ratio: str = "9:16"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    target_duration_seconds: DurationRange = Field(default_factory=DurationRange)
    youtube_max_seconds: int = 180
    category_id: str = "27"


class ScheduleConfig(BaseModel):
    timezone: str = "Asia/Kolkata"
    daily_publish_time_ist: str = "09:00"
    github_cron_utc: str = "30 3 * * *"


class PublishingConfig(BaseModel):
    default_privacy_status: str = "private"
    made_for_kids: bool = False
    contains_synthetic_media: bool = True


class AppConfig(BaseModel):
    channel: ChannelConfig = Field(default_factory=ChannelConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)
    niche_pillars: list[str] = Field(default_factory=list)
    publishing: PublishingConfig = Field(default_factory=PublishingConfig)


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    timezone: str = "Asia/Kolkata"

    gemini_api_key: str = ""
    gemini_model_primary: str = "gemini-3.8-flash"
    gemini_model_fallback: str = "gemini-3.5-flash-lite"

    image_provider: str = "cloudflare"
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_image_model: str = "@cf/black-forest-labs/flux-1-schnell"

    ai_horde_api_key: str = "0000000000"
    pollinations_api_key: str = ""
    pixabay_api_key: str = ""

    tts_provider: str = "edge_tts"
    edge_tts_voice: str = "hi-IN-MadhurNeural"
    edge_tts_rate: str = "-4%"
    edge_tts_pitch: str = "-3Hz"

    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"

    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_refresh_token: str = ""
    youtube_privacy_status: str = "private"
    youtube_category_id: str = "27"


class Settings(BaseModel):
    root_dir: Path = PROJECT_ROOT
    env: EnvSettings = Field(default_factory=EnvSettings)
    app: AppConfig = Field(default_factory=AppConfig)

    @property
    def storage_dir(self) -> Path:
        return self.root_dir / "storage"

    @property
    def output_dir(self) -> Path:
        return self.root_dir / "output"

    @property
    def logs_dir(self) -> Path:
        return self.root_dir / "logs"

    @property
    def assets_dir(self) -> Path:
        return self.root_dir / "assets"


def load_settings(config_path: Path | None = None) -> Settings:
    """Load YAML config and environment settings without mutating process env."""
    yaml_path = config_path or (PROJECT_ROOT / "config" / "settings.yaml")
    raw: dict[str, Any] = {}
    if yaml_path.exists():
        loaded = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    return Settings(
        root_dir=PROJECT_ROOT,
        env=EnvSettings(),
        app=AppConfig.model_validate(raw),
    )
