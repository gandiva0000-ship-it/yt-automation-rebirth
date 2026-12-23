"""Hindi Scriptwriting Agent for Rebirth of Nalanda YouTube Shorts."""

from __future__ import annotations

from pathlib import Path

from agents.schemas import HindiScript, ResearchBrief
from providers.llm.base import LLMProvider

SCRIPTWRITER_SYSTEM_PROMPT = """You are the lead Hindi documentary scriptwriter for 'Rebirth of Nalanda'.
Write captivating, historically faithful YouTube Shorts scripts in natural, conversational Hindi (Devanagari script).

STRICT VOICE & STYLE RULES:
1. Hook within the first 2 seconds (Scene 1): start immediately with a gripping question, contrast, or verified historical mystery. NEVER say "नमस्कार दोस्तों", "आज हम जानेंगे", or "चैनल को सब्सक्राइब करें".
2. Language: Natural, spoken documentary Hindi — crisp, rhythmic, emotional, and easy to follow. Avoid robotic literal translations or overly archaic/stiff Sanskritized phrasing. Use everyday Hindi connectors while preserving authentic historical terms (जैसे: नालंदा महाविहार, पांडुलिपि, धर्मगंज, आचार्य, शिलालेख).
3. Sentences: Short, narration-friendly sentences (8–14 words per sentence) with natural pauses (comma / पूर्ण विराम)।
4. Total length: 6 to 8 scenes totaling ~95 to 130 Hindi words (~44 to 56 seconds spoken at documentary pace).
5. Factual integrity: Base every claim ONLY on `verified_facts`. If mentioning anything from `legends_and_traditions`, explicitly qualify it with "ऐसा माना जाता है" or "प्राचीन वृत्तांतों के अनुसार". Never invent dates, numbers, or dramatic claims.
6. Visual prompts (`visual_prompt_en`): Write rich, cinematic 9:16 vertical historical reconstruction prompts in English for each scene (ancient Indian stone/terracotta architecture, palm-leaf manuscripts, oil lamps, monks/scholars in saffron/ochre robes, dramatic golden-hour or chiaroscuro documentary lighting, shallow depth of field, photorealistic). Never ask for text, letters, or modern objects in the image.
7. Subtitles (`subtitle_hindi`): Clean, concise Devanagari text matching each scene's narration.
8. Vary `motion_type` across consecutive scenes (`slow_zoom_in`, `pan_left_to_right`, `tilt_up`, `slow_zoom_out`, `pan_right_to_left`, `tilt_down`).
"""


class HindiScriptwriterAgent:
    """Generates scene-by-scene Hindi documentary Shorts scripts from a verified brief."""

    def __init__(self, llm: LLMProvider) -> None:
        self.llm = llm

    def write_script(
        self,
        brief: ResearchBrief,
        *,
        cache_dir: Path | None = None,
    ) -> HindiScript:
        facts_block = "\n".join(
            f"- [{f.evidence_type}] {f.statement} (Source: {f.source_title})"
            for f in brief.verified_facts
        )
        legends_block = (
            "\n".join(f"- {item}" for item in brief.legends_and_traditions)
            if brief.legends_and_traditions
            else "None"
        )
        figures_block = ", ".join(brief.key_dates_or_figures) or "N/A"

        prompt = (
            f"Topic Slug: {brief.topic_slug}\n"
            f"Topic Title: {brief.topic_title}\n"
            f"Pillar: {brief.pillar}\n"
            f"Key Figures/Dates: {figures_block}\n\n"
            f"SUMMARY:\n{brief.summary_en}\n\n"
            f"VERIFIED FACTS:\n{facts_block}\n\n"
            f"TRADITIONS / LEGENDS (qualify carefully if used):\n{legends_block}\n\n"
            "Write a complete 6-to-8 scene Hindi YouTube Short script (44–56 seconds total) "
            "with a memorable final takeaway that leaves viewers reflecting on India's lost heritage."
        )

        res = self.llm.generate_structured(
            prompt=prompt,
            response_model=HindiScript,
            system_instruction=SCRIPTWRITER_SYSTEM_PROMPT,
            cache_dir=cache_dir,
            temperature=0.55,
        )
        script = res.data
        # Ensure scene numbering stays sequential starting from 1
        for idx, scene in enumerate(script.scenes, start=1):
            scene.scene_number = idx
        return script
