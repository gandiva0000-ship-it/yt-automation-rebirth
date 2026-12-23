"""Unit tests for Phase 3: config, topic history dedup, research agent, and Hindi scriptwriter."""

from __future__ import annotations

from pathlib import Path

from agents.schemas import HindiScript, ResearchBrief, ResearchFact, SceneSpec, TopicSeed
from agents.scriptwriter import HindiScriptwriterAgent
from agents.topic_researcher import TOPIC_CATALOG, TopicResearchAgent
from config.settings import load_settings
from providers.llm.base import LLMResponse
from storage.history import PublishLedgerStore, TopicHistoryStore


class FakeLLMProvider:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def generate_structured(self, *, prompt, response_model, system_instruction="", cache_dir=None, temperature=0.4):
        self.calls += 1
        obj = self._responses.pop(0)
        return LLMResponse(data=response_model.model_validate(obj), model="fake-gemini")


def test_settings_load():
    settings = load_settings()
    assert settings.app.channel.name == "Rebirth of Nalanda"
    assert settings.app.channel.width == 1080
    assert settings.app.channel.height == 1920
    assert settings.app.schedule.github_cron_utc == "30 3 * * *"


def test_topic_history_and_publish_ledger_dedup(tmp_path: Path):
    hist = TopicHistoryStore(tmp_path / "topic_history.json")
    assert not hist.is_duplicate("nalanda-test", "Nalanda Test")
    hist.record_topic(
        slug="nalanda-test",
        title="Nalanda Test",
        pillar="Ancient Nalanda",
        ist_date="2026-12-24",
        sources=["https://en.wikipedia.org/wiki/Nalanda_mahavihara"],
    )
    assert hist.is_duplicate("nalanda-test", "Different Title")
    assert hist.is_duplicate("other-slug", "  nalanda   test ")

    ledger = PublishLedgerStore(tmp_path / "publish_ledger.json")
    assert not ledger.has_published_for_date("2026-12-24")
    ledger.record_upload(
        ist_date="2026-12-24",
        topic_slug="nalanda-test",
        hindi_title="नालंदा टेस्ट",
        video_id="abc123",
        privacy_status="private",
    )
    assert ledger.has_published_for_date("2026-12-24")


def test_topic_research_skips_used_and_writes_script(tmp_path: Path, monkeypatch):
    hist = TopicHistoryStore(tmp_path / "topic_history.json")
    first = TOPIC_CATALOG[0]
    hist.record_topic(
        slug=first.slug,
        title=first.title,
        pillar=first.pillar,
        ist_date="2026-12-23",
        sources=["https://en.wikipedia.org/wiki/Nalanda_mahavihara"],
    )

    sample_brief = ResearchBrief(
        topic_slug=TOPIC_CATALOG[1].slug,
        topic_title=TOPIC_CATALOG[1].title,
        pillar=TOPIC_CATALOG[1].pillar,
        summary_en="Xuanzang described strict oral debates at Nalanda's gates.",
        verified_facts=[
            ResearchFact(
                statement="7th-century Chinese scholar Xuanzang documented strict entrance interviews by gatekeepers.",
                source_title="Nalanda mahavihara",
                source_url="https://en.wikipedia.org/wiki/Nalanda_mahavihara",
                evidence_type="textual",
            ),
            ResearchFact(
                statement="Nalanda attracted students from across Asia including Tibet, China, and Korea.",
                source_title="Nalanda mahavihara",
                source_url="https://en.wikipedia.org/wiki/Nalanda_mahavihara",
                evidence_type="historical_consensus",
            ),
            ResearchFact(
                statement="Excavations revealed rows of brick monasteries and temples in Bihar.",
                source_title="Nalanda mahavihara",
                source_url="https://en.wikipedia.org/wiki/Nalanda_mahavihara",
                evidence_type="archaeological",
            ),
        ],
        legends_and_traditions=["Later accounts estimate up to ten thousand residents at peak."],
        key_dates_or_figures=["Xuanzang", "7th century CE"],
        sources=["https://en.wikipedia.org/wiki/Nalanda_mahavihara"],
    )

    sample_script = HindiScript(
        topic_slug=TOPIC_CATALOG[1].slug,
        hook_hindi="क्या आप जानते हैं प्राचीन नालंदा में प्रवेश के लिए द्वारपाल ही सबसे कठिन परीक्षा लेते थे?",
        scenes=[
            SceneSpec(
                scene_number=i,
                narration_hindi=f"दृश्य {i}: प्राचीन नालंदा विश्वविद्यालय में ज्ञान की कसौटी बहुत कठिन थी।",
                subtitle_hindi=f"प्राचीन नालंदा में प्रवेश की कठिन परीक्षा ({i})",
                visual_prompt_en="Vertical 9:16 cinematic shot of ancient Nalanda red brick courtyard at sunrise, warm golden light, photorealistic",
                motion_type="slow_zoom_in",
                estimated_seconds=7.5,
            )
            for i in range(1, 7)
        ],
        ending_takeaway_hindi="यही कारण था कि नालंदा सदियों तक दुनिया का सबसे बड़ा ज्ञान केंद्र बना रहा।",
        historical_notes_en="Grounded in Xuanzang's 7th-century records.",
    )

    llm = FakeLLMProvider([sample_brief.model_dump(), sample_script.model_dump()])
    researcher = TopicResearchAgent(llm, hist)
    monkeypatch.setattr(
        TopicResearchAgent,
        "fetch_wikipedia_context",
        staticmethod(
            lambda queries: [
                {
                    "title": "Nalanda mahavihara",
                    "url": "https://en.wikipedia.org/wiki/Nalanda_mahavihara",
                    "extract": "Nalanda was a renowned mahavihara in ancient Magadha.",
                }
            ]
        ),
    )

    selected = researcher.select_next_topic()
    assert selected.slug == TOPIC_CATALOG[1].slug

    brief = researcher.research(seed=selected)
    assert len(brief.verified_facts) == 3

    writer = HindiScriptwriterAgent(llm)
    script = writer.write_script(brief)
    assert len(script.scenes) == 6
    assert "नालंदा" in script.full_narration_hindi
