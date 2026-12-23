"""Devanagari ASS subtitle generator for vertical 1080x1920 YouTube Shorts."""

from __future__ import annotations

import platform
from pathlib import Path

from agents.schemas import HindiScript, WordTiming


def _format_ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60.0
    return f"{hours}:{minutes:02d}:{secs:05.2f}"


def _default_hindi_font() -> str:
    if platform.system() == "Windows":
        return "Nirmala UI"
    return "Noto Sans Devanagari"


def _group_word_timings(timings: list[WordTiming], max_words: int = 4) -> list[WordTiming]:
    if not timings:
        return []
    groups: list[WordTiming] = []
    buf: list[WordTiming] = []
    for wt in timings:
        buf.append(wt)
        ends_sentence = wt.text.endswith(("।", ".", "?", "!", ","))
        if len(buf) >= max_words or ends_sentence:
            groups.append(
                WordTiming(
                    text=" ".join(item.text for item in buf),
                    start_sec=buf[0].start_sec,
                    end_sec=max(buf[-1].end_sec, buf[0].start_sec + 0.35),
                )
            )
            buf = []
    if buf:
        groups.append(
            WordTiming(
                text=" ".join(item.text for item in buf),
                start_sec=buf[0].start_sec,
                end_sec=max(buf[-1].end_sec, buf[0].start_sec + 0.35),
            )
        )
    return groups


def generate_ass_subtitles(
    *,
    script: HindiScript,
    word_timings: list[WordTiming],
    scene_durations: list[float],
    output_ass_path: Path,
    width: int = 1080,
    height: int = 1920,
    font_name: str | None = None,
) -> Path:
    """Create a high-contrast .ass subtitle file positioned safely above YouTube Shorts UI."""
    font = font_name or _default_hindi_font()
    header = f"""[Script Info]
Title: Rebirth of Nalanda Subtitles
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},62,&H00FFFFFF,&H0000D7FF,&H00121212,&H80000000,-1,0,0,0,100,100,0,0,1,4.5,2.5,2,70,70,360,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    chunks = _group_word_timings(word_timings, max_words=4)
    events: list[str] = []

    if chunks:
        for idx, chunk in enumerate(chunks):
            start = chunk.start_sec
            end = chunk.end_sec
            if idx + 1 < len(chunks) and end > chunks[idx + 1].start_sec:
                end = chunks[idx + 1].start_sec
            clean_txt = chunk.text.replace("{", "").replace("}", "").replace("\n", " ")
            events.append(
                f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},Default,,0,0,0,,{clean_txt}"
            )
    else:
        cursor = 0.0
        for scene, dur in zip(script.scenes, scene_durations):
            clean_txt = scene.subtitle_hindi.replace("{", "").replace("}", "").replace("\n", " ")
            events.append(
                f"Dialogue: 0,{_format_ass_time(cursor)},{_format_ass_time(cursor + dur)},Default,,0,0,0,,{clean_txt}"
            )
            cursor += dur

    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    output_ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return output_ass_path
