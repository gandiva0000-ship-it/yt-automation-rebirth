"""Topic Research Agent: selects non-duplicate topics and retrieves grounded historical facts."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from agents.schemas import ResearchBrief, TopicSeed
from providers.llm.base import LLMProvider
from storage.history import TopicHistoryStore

logger = logging.getLogger(__name__)

WIKI_HEADERS = {
    "User-Agent": "RebirthOfNalanda/0.1 (https://github.com/gandiva0000-ship-it/yt-automation-rebirth; educational-bot)",
    "Accept": "application/json",
}

TOPIC_CATALOG: list[TopicSeed] = [
    TopicSeed(
        slug="nalanda-dharmaganja-nine-story-library",
        title="Dharmaganja: The Lost Libraries of Ancient Nalanda",
        pillar="Lost knowledge, libraries (Dharmaganja) & manuscripts",
        wiki_queries=["Nalanda mahavihara", "Dharmaganja"],
        angle_hint="How Nalanda's three grand libraries preserved hundreds of thousands of manuscripts.",
    ),
    TopicSeed(
        slug="nalanda-entrance-gatekeeper-exam",
        title="The Tough Gatekeeper Exam of Nalanda University",
        pillar="Ancient Nalanda University & Mahavihara architecture",
        wiki_queries=["Nalanda mahavihara", "Xuanzang"],
        angle_hint="Xuanzang's account of the dwarapala entrance debates where most applicants failed.",
    ),
    TopicSeed(
        slug="aryabhata-earth-rotation-zero",
        title="Aryabhata: Measuring Earth and Shaping Zero in Ancient India",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Aryabhata", "Aryabhatiya"],
        angle_hint="How a 23-year-old scholar in Kusumapura explained Earth's rotation and eclipses.",
    ),
    TopicSeed(
        slug="xuanzang-journey-to-nalanda",
        title="Why Xuanzang Risked Everything to Reach Nalanda",
        pillar="Buddhist history, philosophy & global cultural exchange",
        wiki_queries=["Xuanzang", "Shilabhadra"],
        angle_hint="The 7th-century monk's perilous journey and what he witnessed inside Nalanda.",
    ),
    TopicSeed(
        slug="brahmagupta-rules-of-zero",
        title="Brahmagupta: The Man Who Taught the World Rules for Zero",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Brahmagupta", "Brāhmasphuṭasiddhānta"],
        angle_hint="In 628 CE, Brahmagupta defined arithmetic with zero and negative numbers.",
    ),
    TopicSeed(
        slug="sushruta-ancient-surgery-samhita",
        title="Sushruta Samhita: Surgical Precision in Ancient India",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Sushruta", "Sushruta Samhita"],
        angle_hint="Detailed ancient surgical instruments, cataract couching, and reconstructive techniques.",
    ),
    TopicSeed(
        slug="panini-ashtadhyayi-formal-grammar",
        title="Panini's Ashtadhyayi: The 2,500-Year-Old Algorithmic Grammar",
        pillar="Ancient Indian scholars, philosophers & teachers",
        wiki_queries=["Pāṇini", "Ashtadhyayi"],
        angle_hint="Nearly 4,000 concise sutras structured like a formal rule system.",
    ),
    TopicSeed(
        slug="takshashila-oldest-learning-center",
        title="Takshashila: Before Nalanda, India's Ancient University Town",
        pillar="Ancient Nalanda University & Mahavihara architecture",
        wiki_queries=["Taxila", "Takshashila"],
        angle_hint="A vibrant network of acharyas attended by Chanakya, Panini, and Jivaka.",
    ),
    TopicSeed(
        slug="vikramashila-sister-university-of-nalanda",
        title="Vikramashila: Nalanda's Forgotten Sister Mahavihara",
        pillar="Ancient Nalanda University & Mahavihara architecture",
        wiki_queries=["Vikramashila", "Dharmapala (emperor)"],
        angle_hint="Founded by Pala king Dharmapala, it became a powerhouse of logic and Tibetan exchange.",
    ),
    TopicSeed(
        slug="atisha-dipankara-nalanda-to-tibet",
        title="Atisha Dipankara: Carrying Indian Wisdom Across the Himalayas",
        pillar="Buddhist history, philosophy & global cultural exchange",
        wiki_queries=["Atiśa", "Vikramashila"],
        angle_hint="How a Bengali scholar educated in ancient mahaviharas reshaped Tibetan Buddhism.",
    ),
    TopicSeed(
        slug="bakhshali-manuscript-zero-dot",
        title="The Bakhshali Manuscript and the Mystery of the Early Zero Dot",
        pillar="Lost knowledge, libraries (Dharmaganja) & manuscripts",
        wiki_queries=["Bakhshali manuscript", "Zero"],
        angle_hint="Radiocarbon dating and what this birch-bark math manual actually proves.",
    ),
    TopicSeed(
        slug="zawar-ancient-zinc-distillation",
        title="Zawar Mines: Ancient India's Breakthrough in Zinc Distillation",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Zawar, Rajasthan", "History of zinc"],
        angle_hint="Inverted clay retorts in Rajasthan mastered vapor condensation centuries early.",
    ),
    TopicSeed(
        slug="iron-pillar-of-delhi-metallurgy",
        title="The 1,600-Year-Old Iron Pillar That Refuses to Rust",
        pillar="Historical mysteries & archaeological discoveries",
        wiki_queries=["Iron pillar of Delhi"],
        angle_hint="Phosphorus-rich forge welding and passive protective film chemistry.",
    ),
    TopicSeed(
        slug="madhava-kerala-school-infinite-series",
        title="Madhava of Sangamagrama: Infinite Series Before Newton",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Madhava of Sangamagrama", "Kerala school of astronomy and mathematics"],
        angle_hint="14th-century trigonometric power series discovered along the Nila river.",
    ),
    TopicSeed(
        slug="kailasa-temple-ellora-top-down-carving",
        title="Kailasa Temple at Ellora: Carved Top-Down From One Mountain",
        pillar="Historical mysteries & archaeological discoveries",
        wiki_queries=["Kailasa Temple, Ellora"],
        angle_hint="Over 200,000 tons of basalt excavated downward without room for error.",
    ),
    TopicSeed(
        slug="kanada-vaisheshika-atomic-philosophy",
        title="Acharya Kanada: Ancient India's Philosophy of Indivisible Atoms",
        pillar="Ancient Indian scholars, philosophers & teachers",
        wiki_queries=["Kaṇāda (philosopher)", "Vaisheshika"],
        angle_hint="Distinguishing Kanada's philosophical paramanu from modern particle physics.",
    ),
    TopicSeed(
        slug="shantideva-nalanda-quiet-monk",
        title="Shantideva: The Quiet Nalanda Monk Who Stunned the Assembly",
        pillar="Buddhist history, philosophy & global cultural exchange",
        wiki_queries=["Shantideva", "Bodhicaryāvatāra"],
        angle_hint="Historical record and monastic tradition around Bodhicaryavatara at Nalanda.",
    ),
    TopicSeed(
        slug="nagarjuna-logic-and-emptiness",
        title="Acharya Nagarjuna: The Philosopher Who Transformed Logic",
        pillar="Ancient Indian scholars, philosophers & teachers",
        wiki_queries=["Nagarjuna", "Madhyamaka"],
        angle_hint="Separating historical 2nd-century Madhyamaka philosophy from later alchemy legends.",
    ),
    TopicSeed(
        slug="nalanda-archaeological-rediscovery-cunningham",
        title="How Nalanda Was Lost for Centuries and Rediscovered Underground",
        pillar="Historical mysteries & archaeological discoveries",
        wiki_queries=["Nalanda mahavihara", "Alexander Cunningham"],
        angle_hint="From buried mounds in Bihar to Francis Buchanan and Cunningham's 1861 identification.",
    ),
    TopicSeed(
        slug="nalanda-decline-evidence-vs-accounts",
        title="How Did Nalanda End? Archaeological Evidence vs Historical Accounts",
        pillar="Historical mysteries & archaeological discoveries",
        wiki_queries=["Nalanda mahavihara", "Muhammad Bakhtiyar Khalji"],
        angle_hint="What excavation burn layers, inscriptions, and Tibetan chronicles actually tell us.",
    ),
    TopicSeed(
        slug="lothal-harappan-dockyard-engineering",
        title="Lothal: A 4,000-Year-Old Maritime Dockyard in Ancient Gujarat",
        pillar="Historical mysteries & archaeological discoveries",
        wiki_queries=["Lothal"],
        angle_hint="Tidal lock-gate engineering, bead factories, and Indus maritime trade.",
    ),
    TopicSeed(
        slug="sharada-peeth-lost-kashmir-temple-learning",
        title="Sharada Peeth: The Ancient Seat of Learning in the Himalayas",
        pillar="Lost knowledge, libraries (Dharmaganja) & manuscripts",
        wiki_queries=["Sharada Peeth"],
        angle_hint="A revered center of Sanskrit, manuscripts, and script evolution across South Asia.",
    ),
    TopicSeed(
        slug="charaka-samhita-holistic-medicine",
        title="Charaka Samhita: Why Ancient Physicians Studied Lifestyle First",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Charaka", "Charaka Samhita"],
        angle_hint="Diagnosis, ethics of the physician, and rational observation over superstition.",
    ),
    TopicSeed(
        slug="varahamihira-brihat-samhita-observatory",
        title="Varahamihira: Ancient Ujjain's Polymath of Sky and Water",
        pillar="Ancient Indian scholars, philosophers & teachers",
        wiki_queries=["Varāhamihira", "Brihat Samhita"],
        angle_hint="Planetary tables, rainfall prediction, and underground water indicators in 6th-century Ujjain.",
    ),
    TopicSeed(
        slug="wootz-steel-ancient-indian-crucibles",
        title="Wootz Steel: How Ancient South India Forged Legendary Blades",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Wootz steel"],
        angle_hint="High-carbon crucible steel exported from Tamilakam and Telangana to Damascus.",
    ),
    TopicSeed(
        slug="gilgit-manuscripts-saved-in-stone",
        title="The Gilgit Manuscripts: Oldest Surviving Buddhist Texts of India",
        pillar="Lost knowledge, libraries (Dharmaganja) & manuscripts",
        wiki_queries=["Gilgit manuscripts"],
        angle_hint="Birch-bark manuscripts sealed inside a stone stupa in 1931 discovery.",
    ),
    TopicSeed(
        slug="decimal-place-value-indian-numerals",
        title="How India's 9 Digits and Zero Rebuilt Global Mathematics",
        pillar="Ancient Indian science, mathematics & astronomy",
        wiki_queries=["Hindu–Arabic numeral system"],
        angle_hint="From inscriptions in Gwalior and Bakhshali through Baghdad to Europe.",
    ),
    TopicSeed(
        slug="yijing-daily-life-inside-nalanda",
        title="Inside Nalanda's Water Clocks and Daily Routine (Yijing's Diary)",
        pillar="Ancient Nalanda University & Mahavihara architecture",
        wiki_queries=["Yijing (monk)", "Nalanda mahavihara"],
        angle_hint="7th-century Chinese scholar Yijing recorded clepsydra timekeeping and monastic study.",
    ),
    TopicSeed(
        slug="ashoka-edicts-stone-messages",
        title="Emperor Ashoka's Stone Edicts: A 2,200-Year-Old Public Charter",
        pillar="Buddhist history, philosophy & global cultural exchange",
        wiki_queries=["Edicts of Ashoka", "James Prinsep"],
        angle_hint="Deciphered in 1837, revealing hospitals, animal care, and religious tolerance.",
    ),
    TopicSeed(
        slug="rani-ki-vav-subterranean-water-temple",
        title="Rani ki Vav: Ancient India's Inverted Seven-Story Water Monument",
        pillar="Historical mysteries & archaeological discoveries",
        wiki_queries=["Rani ki Vav"],
        angle_hint="Built in the 11th century to honor water conservation and withstand earthquakes.",
    ),
]


class DynamicTopicIdea(BaseModel):
    slug: str = Field(description="URL-safe lowercase kebab-case slug.")
    title: str = Field(description="Engaging factual topic title in English.")
    pillar: str
    wiki_queries: list[str] = Field(min_length=1, max_length=3)
    angle_hint: str


class TopicResearchAgent:
    """Selects an unused topic, fetches Wikipedia sources, and synthesizes a verified brief."""

    def __init__(self, llm: LLMProvider, history: TopicHistoryStore) -> None:
        self.llm = llm
        self.history = history

    def select_next_topic(self, cache_dir: Path | None = None) -> TopicSeed:
        for seed in TOPIC_CATALOG:
            if not self.history.is_duplicate(seed.slug, seed.title):
                return seed

        used = ", ".join(self.history.used_titles()[-30:])
        prompt = (
            "Propose ONE fresh, historically verifiable YouTube Shorts topic for the channel "
            "'Rebirth of Nalanda' (ancient Indian universities, scholars, manuscripts, science, "
            "mathematics, Buddhist history, or archaeological discoveries).\n"
            f"Do NOT repeat any of these already-covered topics: {used}\n"
            "Ensure the topic has an English Wikipedia article."
        )
        res = self.llm.generate_structured(
            prompt=prompt,
            response_model=DynamicTopicIdea,
            system_instruction="You are a meticulous historian specializing in ancient South Asia.",
            cache_dir=cache_dir,
            temperature=0.5,
        )
        idea = res.data
        return TopicSeed(
            slug=idea.slug,
            title=idea.title,
            pillar=idea.pillar,
            wiki_queries=idea.wiki_queries,
            angle_hint=idea.angle_hint,
        )

    @staticmethod
    def fetch_wikipedia_context(queries: list[str]) -> list[dict[str, str]]:
        """Retrieve factual summaries and canonical URLs from English Wikipedia."""
        articles: list[dict[str, str]] = []
        seen_titles: set[str] = set()

        with httpx.Client(timeout=20.0, headers=WIKI_HEADERS, follow_redirects=True) as client:
            for q in queries:
                title = q
                try:
                    search_resp = client.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={
                            "action": "query",
                            "list": "search",
                            "srsearch": q,
                            "srlimit": 1,
                            "format": "json",
                        },
                    )
                    if search_resp.status_code == 200:
                        hits = search_resp.json().get("query", {}).get("search", [])
                        if hits:
                            title = hits[0]["title"]

                    if title in seen_titles:
                        continue
                    seen_titles.add(title)

                    encoded = quote(title.replace(" ", "_"), safe="")
                    summary_resp = client.get(
                        f"https://en.wikipedia.org/api/rest_v1/page/summary/{encoded}"
                    )
                    extract = ""
                    url = f"https://en.wikipedia.org/wiki/{encoded}"
                    if summary_resp.status_code == 200:
                        sdata = summary_resp.json()
                        extract = sdata.get("extract", "")
                        url = (
                            sdata.get("content_urls", {}).get("desktop", {}).get("page")
                            or url
                        )

                    # Also pull plain-text intro/early sections via action=query for deeper facts
                    detail_resp = client.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={
                            "action": "query",
                            "titles": title,
                            "prop": "extracts",
                            "explaintext": 1,
                            "exchars": 3500,
                            "format": "json",
                        },
                    )
                    full_extract = extract
                    if detail_resp.status_code == 200:
                        pages = detail_resp.json().get("query", {}).get("pages", {})
                        for page in pages.values():
                            if page.get("extract"):
                                full_extract = str(page["extract"])[:3500]
                                break

                    if full_extract:
                        articles.append(
                            {"title": title, "url": url, "extract": full_extract}
                        )
                except Exception as exc:
                    logger.warning("Wikipedia lookup failed for %r: %s", q, exc)

        return articles

    def research(
        self,
        *,
        seed: TopicSeed | None = None,
        cache_dir: Path | None = None,
    ) -> ResearchBrief:
        chosen = seed or self.select_next_topic(cache_dir=cache_dir)
        wiki_docs = self.fetch_wikipedia_context(chosen.wiki_queries)

        if not wiki_docs:
            raise RuntimeError(
                f"Could not retrieve Wikipedia source extracts for topic '{chosen.slug}'."
            )

        sources_text = "\n\n".join(
            f"SOURCE TITLE: {d['title']}\nSOURCE URL: {d['url']}\nEXTRACT:\n{d['extract']}"
            for d in wiki_docs
        )

        prompt = (
            f"Topic Slug: {chosen.slug}\n"
            f"Topic Title: {chosen.title}\n"
            f"Niche Pillar: {chosen.pillar}\n"
            f"Story Angle: {chosen.angle_hint}\n\n"
            f"RETRIEVED SOURCES:\n{sources_text}\n\n"
            "Instructions:\n"
            "1. Extract 4 to 6 strictly verified historical facts grounded ONLY in the retrieved sources or established mainstream archaeology/scholarship.\n"
            "2. Attach the exact source_title and source_url from the retrieved sources to every fact.\n"
            "3. Clearly separate any traditional/legendary/disputed accounts into `legends_and_traditions` instead of presenting them as verified fact.\n"
            "4. Never exaggerate numbers (e.g., manuscript counts, dates) beyond what is documented."
        )

        res = self.llm.generate_structured(
            prompt=prompt,
            response_model=ResearchBrief,
            system_instruction=(
                "You are a senior historian and fact-checker for the documentary channel 'Rebirth of Nalanda'. "
                "Distinguish archaeological/textual evidence from tradition or legend."
            ),
            cache_dir=cache_dir,
            temperature=0.2,
        )
        return res.data
