"""
Headings that keep up with the data.

update_story() gives report.json its `story` block: a heading and a takeaway
per chapter, each with the numbers it was written for (`baseline`). A chapter
with no earlier text starts from story/seed.json, and so does one whose
seed.json text was edited since it was seeded (each entry stores the seed
text it descends from), so hand edits to seed.json always reach the page.
Seed text is checked like a model's answer before it is used. A chapter
whose numbers have not crossed any line (story/chapters.py) keeps its text
untouched; that is the normal week and costs nothing. A chapter whose numbers have crossed a
line gets one model call (story/rewrite.py) that keeps, edits or rewrites the
text; the new text, the model's id and today's numbers as the new baseline are
stored, so a "keep" does not trigger again next week. The comparison is always
against the numbers the text was written for, not last week's, so a slow
drift still triggers a rewrite in the end.

All or nothing: if any needed rewrite fails twice, StoryError propagates and
export_report.py stops before writing a file.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from story.chapters import BY_ID, CHAPTER_IDS, CHAPTERS
from story.rewrite import (
    HEADING_MAX,
    MODEL,
    TAKEAWAY_MAX,
    StoryError,
    rewrite_chapter,
    text_problems,
    validate,
)

__all__ = ["CHAPTER_IDS", "StoryError", "format_table", "load_seed", "make_client", "update_story", "validate"]

SEED_PATH = Path(__file__).with_name("seed.json")

ACTIONS = {"keep": "kept by model", "edit": "edited", "rewrite": "rewritten"}


def load_seed():
    with SEED_PATH.open(encoding="utf-8") as f:
        seed = json.load(f)
    missing = [cid for cid in CHAPTER_IDS if cid not in seed]
    if missing:
        raise StoryError(f"story/seed.json has no text for: {', '.join(missing)}")
    return seed


def make_client():
    """The Anthropic client, made only when a rewrite is needed. No SDK retries, 60 second timeout."""
    import anthropic

    return anthropic.Anthropic(max_retries=0, timeout=60.0)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _missing_baseline(entry, current):
    baseline = entry.get("baseline")
    if not isinstance(baseline, dict):
        return ["the numbers this text was written for were not recorded"]
    missing = [name for name in current if name not in baseline]
    if missing:
        return [f"the numbers this text was written for do not include {', '.join(missing)}"]
    return []


def _seed_entry(chapter, text, current, now):
    """
    A story entry holding the seed text, with today's numbers as its baseline
    and the seed text it descends from, so a later edit to seed.json is seen.
    The seed text must pass the same writing rules and direction check as a
    model's answer: a hand edit the data contradicts is never published.
    """
    problems = (text_problems("heading", text["heading"], HEADING_MAX)
                + text_problems("takeaway", text["takeaway"], TAKEAWAY_MAX))
    if chapter.direction_check:
        verdict = chapter.direction_check(current, text["heading"], text["takeaway"])
        if verdict:
            problems.append(f"the text contradicts the numbers now: {verdict}")
    if problems:
        raise StoryError(f"{chapter.id}: the text in story/seed.json cannot be published: {'; '.join(problems)}")
    return {"heading": text["heading"], "takeaway": text["takeaway"], "written_at": now, "baseline": current,
            "source": "seed", "seed_heading": text["heading"], "seed_takeaway": text["takeaway"]}


def update_story(report, previous_story, *, dry_run=False, force=None, client=None):
    """
    Return (story_block, log). `previous_story` is the `story` block of the
    last published report (None or {} on the first run). `dry_run` makes no
    calls and carries every text over as it is, reporting what would be
    rewritten. `force` names one chapter to send to the model even if its
    numbers did not cross a line (for testing). `client` is an Anthropic
    client or a stand-in with the same messages.create; when None, one is
    made the first time a rewrite is needed, and never otherwise.
    """
    if force is not None and force not in BY_ID:
        raise StoryError(f"unknown chapter id for --story-force: {force}")
    previous_story = previous_story or {}
    seed = load_seed()
    now = _now()
    block, log = {}, []

    for chapter in CHAPTERS:
        current = chapter.signals(report)
        old = previous_story.get(chapter.id)
        row = {"chapter": chapter.id, "signals": current, "reasons": [], "usage": []}
        text = seed[chapter.id]

        # A chapter with no text yet, or whose seed.json text was edited since
        # its text was seeded, takes the seed text as it is. No model call.
        if old is None or old.get("seed_heading") != text["heading"] or old.get("seed_takeaway") != text["takeaway"]:
            seeded = _seed_entry(chapter, text, current, now)
            if old is not None:
                block[chapter.id] = seeded
                log.append({**row, "action": "reseeded", "reasons": ["seed.json was edited"]})
                continue
            if force != chapter.id:
                block[chapter.id] = seeded
                log.append({**row, "action": "seeded", "reasons": ["no earlier text; starting text from story/seed.json"]})
                continue
            old = seeded  # a forced chapter with no earlier text is checked against the seed

        reasons = _missing_baseline(old, current) or chapter.crossed(old["baseline"], current)
        if force == chapter.id and not reasons:
            reasons = ["forced with --story-force (no line crossed)"]

        if not reasons:
            block[chapter.id] = old
            log.append({**row, "action": "unchanged"})
            continue

        if dry_run:
            block[chapter.id] = old
            log.append({**row, "action": "would ask the model", "reasons": reasons})
            continue

        if client is None:
            client = make_client()
        try:
            result = rewrite_chapter(chapter, old, current, reasons, client)
        except StoryError as error:
            log.append({**row, "action": "failed", "reasons": reasons, "usage": getattr(error, "usage", [])})
            raise
        block[chapter.id] = {"heading": result["heading"], "takeaway": result["takeaway"], "written_at": now,
                             "baseline": current, "source": "model", "model": MODEL,
                             "seed_heading": old["seed_heading"], "seed_takeaway": old["seed_takeaway"]}
        log.append({**row, "action": ACTIONS[result["decision"]], "reasons": reasons, "usage": result["usage"]})

    return block, log


def format_table(log, signals=False):
    """The per-chapter table printed at the end of a run."""
    width = max(len(row["chapter"]) for row in log)
    action_width = max(len(row["action"]) for row in log)
    lines = [f"{'chapter'.ljust(width)}  {'action'.ljust(action_width)}  reason"]
    for row in log:
        reason = "; ".join(row["reasons"]) or "no line crossed"
        lines.append(f"{row['chapter'].ljust(width)}  {row['action'].ljust(action_width)}  {reason}")
        if signals:
            lines.append(f"{''.ljust(width)}  signals: {json.dumps(row['signals'], ensure_ascii=False)}")
    calls = sum(len(row["usage"]) for row in log)
    lines.append(f"Model calls this run: {calls}")
    return "\n".join(lines)

