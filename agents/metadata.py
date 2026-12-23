"""Metadata Agent: generates curiosity-driven yet factually accurate Hindi YouTube Shorts metadata."""

from __future__ import annotations

from pathlib import Path

from agents.schemas import HindiScript, ResearchBrief, VideoMetadata
from providers.llm.base import LLMProvider


class MetadataAgent:
    """Generates Hindi YouTube title, description (with sources & AI disclosure), tags, and thumbnail text."""

    def __init__(self, llm: LLMProvider) -> None:
        self.llm = llm

    def generate(
        self,
        *,
        brief: ResearchBrief,
        script: HindiScript,
        category_id: str = "27",
        cache_dir: Path | None = None,
    ) -> VideoMetadata:
        sources_list = "\n".join(f"- {url}" for url in brief.sources)
        prompt = (
            f"Topic Title: {brief.topic_title}\n"
            f"Pillar: {brief.pillar}\n"
            f"Opening Hook (Hindi): {script.hook_hindi}\n"
            f"Narration Summary (Hindi):\n{script.full_narration_hindi}\n\n"
            f"Historical Sources:\n{sources_list}\n\n"
            "Create YouTube Shorts metadata:\n"
            "1. `hindi_title`: Gripping, curiosity-driven, factually accurate Hindi title <= 85 characters, ending with `#Shorts`.\n"
            "2. `hindi_description`: Engaging 2-3 sentence Hindi summary, source URLs listed clearly, and a brief note disclosing AI-assisted historical visuals.\n"
            "3. `tags`: 8 to 14 relevant Hindi & English tags (Nalanda, Ancient India, Indian History, etc.).\n"
            "4. `hashtags`: 3 to 5 hashtags including `#Shorts` and `#RebirthOfNalanda`.\n"
            "5. `thumbnail_headline_hindi`: Very short 3-5 word bold Hindi hook for the cover frame."
        )
        res = self.llm.generate_structured(
            prompt=prompt,
            response_model=VideoMetadata,
            system_instruction=(
                "You are a YouTube documentary strategist for 'Rebirth of Nalanda'. "
                "Never use clickbait falsehoods."
            ),
            cache_dir=cache_dir,
            temperature=0.45,
        )
        meta = res.data
        meta.category_id = category_id
        if "#shorts" not in meta.hindi_title.lower() and len(meta.hindi_title) <= 86:
            meta.hindi_title = f"{meta.hindi_title.strip()} #Shorts"
        return meta
