"""Shared Pydantic data models for the Rebirth of Nalanda pipeline."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TopicSeed(BaseModel):
    slug: str
    title: str
    pillar: str
    wiki_queries: list[str]
    angle_hint: str


class ResearchFact(BaseModel):
    statement: str = Field(description="Concise factual historical claim.")
    source_title: str = Field(description="Title of encyclopedic/archival source.")
    source_url: str = Field(description="Verified URL supporting this claim.")
    evidence_type: Literal["archaeological", "textual", "epigraphic", "historical_consensus"]


class ResearchBrief(BaseModel):
    topic_slug: str
    topic_title: str
    pillar: str
    summary_en: str = Field(description="Concise grounded historical summary in English.")
    verified_facts: list[ResearchFact] = Field(min_length=3)
    legends_and_traditions: list[str] = Field(
        default_factory=list,
        description="Traditional or disputed accounts clearly separated from verified history.",
    )
    key_dates_or_figures: list[str] = Field(default_factory=list)
    sources: list[str] = Field(min_length=1)


MotionType = Literal[
    "slow_zoom_in",
    "slow_zoom_out",
    "pan_left_to_right",
    "pan_right_to_left",
    "tilt_up",
    "tilt_down",
]


class SceneSpec(BaseModel):
    scene_number: int = Field(ge=1)
    narration_hindi: str = Field(description="Short, natural Hindi narration for this scene.")
    subtitle_hindi: str = Field(description="Clean Devanagari subtitle line matching narration.")
    visual_prompt_en: str = Field(
        description="Detailed vertical 9:16 cinematic historical visual prompt in English."
    )
    negative_prompt_en: str = Field(
        default="modern buildings, modern clothing, text, watermark, signature, blurry, cartoon, anime",
    )
    motion_type: MotionType = "slow_zoom_in"
    estimated_seconds: float = Field(ge=3.0, le=12.0)


class HindiScript(BaseModel):
    topic_slug: str
    hook_hindi: str = Field(description="Curiosity-driven opening sentence spoken in first 2 seconds.")
    scenes: list[SceneSpec] = Field(min_length=5, max_length=9)
    ending_takeaway_hindi: str = Field(description="Memorable closing reflection or question.")
    historical_notes_en: str = Field(
        description="Brief verification note confirming no invented claims."
    )

    @property
    def full_narration_hindi(self) -> str:
        return " ".join(scene.narration_hindi.strip() for scene in self.scenes if scene.narration_hindi.strip())


class VideoMetadata(BaseModel):
    hindi_title: str = Field(max_length=95, description="Curiosity-driven, accurate Hindi Shorts title.")
    hindi_description: str = Field(description="Hindi YouTube Shorts description with source credits.")
    tags: list[str] = Field(min_length=5, max_length=18)
    hashtags: list[str] = Field(min_length=3, max_length=6)
    thumbnail_headline_hindi: str = Field(max_length=42)
    thumbnail_prompt_en: str
    category_id: str = "27"


class GeneratedImage(BaseModel):
    scene_number: int
    file_path: str
    provider: str
    width: int
    height: int
    license_note: str = "AI-generated synthetic historical reconstruction"


class WordTiming(BaseModel):
    text: str
    start_sec: float
    end_sec: float


class VoiceoverResult(BaseModel):
    audio_path: str
    provider: str
    voice_id: str
    duration_seconds: float
    word_timings: list[WordTiming] = Field(default_factory=list)


class QACheckItem(BaseModel):
    name: str
    passed: bool
    detail: str


class QAReport(BaseModel):
    passed: bool
    checks: list[QACheckItem]
    duration_seconds: float = 0.0
    width: int = 0
    height: int = 0
    has_audio: bool = False
    file_size_bytes: int = 0
