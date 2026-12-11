"""
Checks for the story package: the clear-change lines, the trend class, the
answer checks, the direction checks, and every path through update_story
(seed, unchanged, rewrite, retry, abort), plus the abort path through
export_report.build so a failed rewrite is shown to write no file.

Plain Python, no pytest. Nothing here touches the network or the Anthropic
API: the model is a stub object with the same messages.create, and the
export's data step is replaced by a hand-made report. Prints one line per
check and exits 1 if any fails.

Usage:
    poetry run python check_story.py
"""

import contextlib
import copy
import io
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import story
from story import chapters as ch
from story.chapters import BY_ID, CHAPTERS
from story.rewrite import (
    HEADING_MAX,
    TAKEAWAY_MAX,
    StoryError,
    rewrite_chapter,
    text_problems,
    validate,
)

FAILURES = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


# ---------------------------------------------------------------------------
# A hand-made report with the fields the chapters read, close to the data of
# 2026-12-11. Shares are 0 to 1, as in report.json.
# ---------------------------------------------------------------------------

def fixture_report():
    levels = ['Intern', 'Junior', 'Mid', 'Senior', 'Staff+', 'Tech Lead', 'Manager', 'Director+']
    ai_level_shares = [0.018, 0.058, 0.418, 0.274, 0.092, 0.066, 0.038, 0.036]
    prod_level_shares = [0.195, 0.323, 0.407, 0.501, 0.516, 0.596, 0.407, 0.485]
    months = ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    prod_months = [0.45, 0.45, 0.45, 0.45, 0.45, 0.45, 0.45, 0.90]  # the last is the month in progress
    return {
        "generated_at": "2026-12-11T07:00:00+00:00",
        "ai": {
            "with_ai_keyword": {"count": 0, "share": 0.689},
            "with_ai_skill": {"count": 0, "share": 0.447},
            "top_skills": [{"name": n, "share": s} for n, s in
                           [("Python", 0.80), ("Machine Learning", 0.75), ("AI", 0.61), ("SQL", 0.61),
                            ("A/B Testing", 0.27), ("LLMs", 0.25)]],
            "top_ai_skills": [{"name": n, "share": s} for n, s in
                              [("LLMs", 0.247), ("GenAI", 0.2), ("NLP", 0.183), ("AI Agents", 0.099)]],
            "title_type": {"general": {"share": 0.791}, "specialized": {"share": 0.209}},
            "seniority": [{"level": l, "share": s} for l, s in zip(levels, ai_level_shares)],
            "skill_depth": [{"bucket": "1-2", "share": 0.617}, {"bucket": "3-5", "share": 0.246},
                            {"bucket": "6-10", "share": 0.117}, {"bucket": "11+", "share": 0.02}],
            "salary": {"avg_diff_pct": 10.19},
            "monthly": [],
        },
        "production": {
            "requires": {"share": 0.446},
            "areas": [
                {"area": "Deployment & Serving", "practice_share": 0.369, "tool_share": 0.017},
                {"area": "CI/CD & Automation", "practice_share": 0.086, "tool_share": 0.016},
                {"area": "Monitoring & Drift", "practice_share": 0.075, "tool_share": 0.002},
                {"area": "Pipelines & Orchestration", "practice_share": 0.037, "tool_share": 0.052},
                {"area": "Containers & Infrastructure", "practice_share": 0.036, "tool_share": 0.063},
                {"area": "Experiment Tracking & Registry", "practice_share": 0.022, "tool_share": 0.039},
            ],
            "clouds": [{"name": "AWS", "share": 0.242}, {"name": "Azure", "share": 0.164},
                       {"name": "Databricks", "share": 0.134}],
            "tools": [{"name": "Docker", "share": 0.052}, {"name": "Airflow", "share": 0.044}],
            "seniority": [{"level": l, "share": s} for l, s in zip(levels, prod_level_shares)],
            "monthly": [{"month": m, "share": s} for m, s in zip(months, prod_months)],
        },
    }


# ---------------------------------------------------------------------------
# Stand-in for the Anthropic client
# ---------------------------------------------------------------------------

class StubClient:
    """Replies from a list, one per call: a dict becomes a JSON answer, an Exception is raised, a str is raw text."""

    def __init__(self, replies, stop_reason="end_turn"):
        self.replies = list(replies)
        self.calls = []
        self.stop_reason = stop_reason
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        stop = self.stop_reason
        if isinstance(reply, tuple):
            reply, stop = reply
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return SimpleNamespace(
            content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
            stop_reason=stop,
            usage=SimpleNamespace(input_tokens=900, output_tokens=120),
        )


class NoCallClient:
    """Fails the check if anything calls it."""

    def __init__(self):
        self.calls = 0
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls += 1
        raise AssertionError("a model call was made where none should be")


# ---------------------------------------------------------------------------
# Clear-change lines: just below, at and just above each line
# ---------------------------------------------------------------------------

def crossed(chapter_id, baseline, **changes):
    current = {**baseline, **changes}
    return BY_ID[chapter_id].crossed(baseline, current)


def check_move_rule(chapter_id, key, base, points, half):
    """A share that moves `points` triggers; a hair less does not. With `half`, crossing 50 triggers at any size."""
    b = {**BY_ID[chapter_id].signals(fixture_report()), key: base}
    below = round(base + points - 0.1, 1)
    at = round(base + points, 1)
    above = round(base + points + 0.1, 1)
    if half and (base < 50) != (below < 50):
        raise AssertionError(f"fixture for {chapter_id}.{key} crosses half below the line")
    check(f"{chapter_id}: {key} up {points - 0.1:.1f} points is no change", crossed(chapter_id, b, **{key: below}) == [])
    check(f"{chapter_id}: {key} up {points:g} points is a change", bool(crossed(chapter_id, b, **{key: at})))
    check(f"{chapter_id}: {key} up {points + 0.1:.1f} points is a change", bool(crossed(chapter_id, b, **{key: above})))
    down = round(base - points, 1)
    check(f"{chapter_id}: {key} down {points:g} points is a change", bool(crossed(chapter_id, b, **{key: down})))
    if half:
        def at(value):
            return {**b, key: value}
        check(f"{chapter_id}: {key} 49.9 to 50.0 crosses half by too little (flapping)", crossed(chapter_id, at(49.9), **{key: 50.0}) == [])
        check(f"{chapter_id}: {key} 50.0 to 49.9 crosses half by too little (flapping)", crossed(chapter_id, at(50.0), **{key: 49.9}) == [])
        check(f"{chapter_id}: {key} 49.0 to 50.9 crosses half by 1.9 points, no change", crossed(chapter_id, at(49.0), **{key: 50.9}) == [])
        check(f"{chapter_id}: {key} 49.0 to 51.0 crosses half by 2 points, a change", bool(crossed(chapter_id, at(49.0), **{key: 51.0})))
        check(f"{chapter_id}: {key} 51.0 to 48.9 crosses half by 2.1 points, a change", bool(crossed(chapter_id, at(51.0), **{key: 48.9})))
        check(f"{chapter_id}: {key} 50.0 to 50.9 stays on one side", crossed(chapter_id, at(50.0), **{key: 50.9}) == [])


def check_rules():
    check_move_rule("ai-mentions", "ai_keyword_share", 60.0, 5, half=True)
    check_move_rule("ai-mentions", "ai_skill_share", 30.0, 5, half=True)
    check_move_rule("titles", "ordinary_title_share", 70.0, 7, half=True)
    check_move_rule("depth", "one_or_two_share", 60.0, 7, half=True)
    check_move_rule("depth", "six_or_more_share", 13.7, 5, half=False)
    check_move_rule("production-share", "production_share", 40.0, 5, half=True)
    check_move_rule("ai-level", "top_two_share", 69.2, 7, half=False)
    check_move_rule("work-vs-tool", "deployment_gap", 35.2, 7, half=False)
    check_move_rule("production-level", "senior_intern_gap", 30.6, 7, half=False)

    # AI 2: the three AI skills by order, the overall three as a set.
    b = BY_ID["ai-skills"].signals(fixture_report())
    check("ai-skills: same three AI skills is no change", crossed("ai-skills", b, top_ai_skills=list(b["top_ai_skills"])) == [])
    check("ai-skills: reordered AI skills is a change", bool(crossed("ai-skills", b, top_ai_skills=["GenAI", "LLMs", "NLP"])))
    check("ai-skills: a new AI skill in the top three is a change", bool(crossed("ai-skills", b, top_ai_skills=["LLMs", "GenAI", "RAG"])))
    check("ai-skills: overall three reordered is no change",
          crossed("ai-skills", b, top_overall_skills=["Machine Learning", "Python", "SQL"]) == [])
    check("ai-skills: SQL leaving the overall three is a change",
          bool(crossed("ai-skills", b, top_overall_skills=["Python", "Machine Learning", "LLMs"])))
    check("ai-skills: the bare word AI is left out of the overall three", b["top_overall_skills"] == ["Python", "Machine Learning", "SQL"])

    # AI 4: the two largest levels as a set.
    b = BY_ID["ai-level"].signals(fixture_report())
    check("ai-level: today's two largest levels are Mid and Senior", b["top_two_levels"] == ["Mid", "Senior"], str(b))
    check("ai-level: same two levels is no change", crossed("ai-level", b, top_two_levels=["Mid", "Senior"]) == [])
    check("ai-level: a different second level is a change", bool(crossed("ai-level", b, top_two_levels=["Mid", "Staff+"])))

    # AI 6: moves 5 points or changes direction.
    b = {"avg_pay_diff": 10.2}
    check("pay: moves 4.9 points is no change", crossed("pay", b, avg_pay_diff=15.1) == [])
    check("pay: moves 5 points is a change", bool(crossed("pay", b, avg_pay_diff=15.2)))
    check("pay: moves 5.1 points is a change", bool(crossed("pay", b, avg_pay_diff=5.1)))
    small = {"avg_pay_diff": 1.0}
    check("pay: +1.0 to -0.5 changes direction", bool(crossed("pay", small, avg_pay_diff=-0.5)))
    check("pay: +1.0 to +0.1 is no change", crossed("pay", small, avg_pay_diff=0.1) == [])
    check("pay: no longer measured is a change", bool(crossed("pay", b, avg_pay_diff=None)))
    check("pay: not measured either time is no change", crossed("pay", {"avg_pay_diff": None}, avg_pay_diff=None) == [])

    # Production 2: the count of tool-led areas.
    b = BY_ID["work-vs-tool"].signals(fixture_report())
    check("work-vs-tool: today three areas are tool-led", b["tool_led_areas"] == 3, str(b))
    check("work-vs-tool: same count is no change", crossed("work-vs-tool", b, tool_led_areas=3) == [])
    check("work-vs-tool: one more tool-led area is a change", bool(crossed("work-vs-tool", b, tool_led_areas=4)))

    # Production 3: the top cloud, and its lead moving 7 points or disappearing.
    b = BY_ID["cloud"].signals(fixture_report())
    check("cloud: today's top cloud is AWS, lead 19.0", b["top_cloud"] == "AWS" and b["cloud_lead"] == 19.0, str(b))
    check("cloud: lead moves 6.9 is no change", crossed("cloud", b, cloud_lead=12.1) == [])
    check("cloud: lead moves 7 is a change", bool(crossed("cloud", b, cloud_lead=12.0)))
    check("cloud: lead moves 7.1 is a change", bool(crossed("cloud", b, cloud_lead=26.1)))
    near = {**b, "cloud_lead": 3.0}
    check("cloud: lead 3.0 to 0.1 is no change", crossed("cloud", near, cloud_lead=0.1) == [])
    check("cloud: lead 3.0 to 0.0 disappears", bool(crossed("cloud", near, cloud_lead=0.0)))
    check("cloud: a new top cloud is a change", bool(crossed("cloud", b, top_cloud="Azure")))

    # Production 4: the top level.
    b = BY_ID["production-level"].signals(fixture_report())
    check("production-level: today's top level is Tech Lead", b["top_level"] == "Tech Lead", str(b))
    check("production-level: a new top level is a change", bool(crossed("production-level", b, top_level="Staff+")))

    # Production 5: the class changes and the slope moves at least 0.3 points a month.
    b = {"trend_class": "steady", "trend_slope": -0.96, "trend_months": [], "trend_low": 0, "trend_high": 0}
    check("trend: steady to steady is no change", crossed("trend", b, trend_class="steady", trend_slope=0.9) == [])
    check("trend: -0.96 steady to -1.05 falling is flapping, no change", crossed("trend", b, trend_class="falling", trend_slope=-1.05) == [])
    check("trend: -0.96 steady to -1.25 falling (0.29) is no change", crossed("trend", b, trend_class="falling", trend_slope=-1.25) == [])
    check("trend: -0.96 steady to -1.26 falling (0.30) is a change", bool(crossed("trend", b, trend_class="falling", trend_slope=-1.26)))
    check("trend: -0.96 steady to -1.5 falling is a change", bool(crossed("trend", b, trend_class="falling", trend_slope=-1.5)))
    check("trend: steady to rising is a change", bool(crossed("trend", b, trend_class="rising", trend_slope=1.1)))
    back = {**b, "trend_class": "falling", "trend_slope": -1.05}
    check("trend: -1.05 falling back to -0.96 steady is flapping, no change", crossed("trend", back, trend_class="steady", trend_slope=-0.96) == [])

    # Every chapter: identical numbers never trigger.
    signals = {c.id: c.signals(fixture_report()) for c in CHAPTERS}
    check("every chapter: identical numbers are no change",
          all(c.crossed(signals[c.id], copy.deepcopy(signals[c.id])) == [] for c in CHAPTERS))


# ---------------------------------------------------------------------------
# The trend class
# ---------------------------------------------------------------------------

def trend_for(slope_points, months=6, extra_full=0, partial=True):
    """A report whose last `months` full months rise by `slope_points` a month."""
    report = fixture_report()
    rows = []
    year, month = 2026, 12 - months - extra_full
    for i in range(extra_full):
        rows.append({"month": f"{year}-{month + i:02d}", "share": 0.99 if i % 2 else 0.01})
    for i in range(months):
        rows.append({"month": f"{year}-{month + extra_full + i:02d}", "share": (40 + slope_points * i) / 100})
    if partial:
        rows.append({"month": "2026-12", "share": 0.99})
    report["production"]["monthly"] = rows
    return BY_ID["trend"].signals(report)


def check_trend_class():
    for value, want in [(1.01, "rising"), (1.0, "steady"), (0.99, "steady"), (0.0, "steady"),
                        (-0.99, "steady"), (-1.0, "steady"), (-1.01, "falling")]:
        got = trend_for(value)
        check(f"trend class: slope {value:+.2f} is {want}", got["trend_class"] == want, str(got))
    got = trend_for(1.5, extra_full=2)
    check("trend class: only the last six full months count", got["trend_class"] == "rising" and len(got["trend_months"]) == 6
          and got["trend_months"][-1] == "2026-11", str(got))
    got = trend_for(0.0, partial=True)
    check("trend class: the month in progress is left out", "2026-12" not in got["trend_months"], str(got))
    check("trend class: the fixture is steady", BY_ID["trend"].signals(fixture_report())["trend_class"] == "steady")


# ---------------------------------------------------------------------------
# Validation and direction checks
# ---------------------------------------------------------------------------

def check_validation():
    chapter = BY_ID["production-share"]
    sig = chapter.signals(fixture_report())  # 44.6
    old = {"heading": "Nearly half ask you to ship the model.",
           "takeaway": "Building the model is only part of the job. Many employers also expect you to run it."}
    good = {"decision": "edit", "heading": "Close to half ask you to ship the model.", "takeaway": old["takeaway"]}

    def fails(name, result, expect_text):
        problems = validate(chapter, sig, result, old)
        check(f"validate rejects {name}", any(expect_text in p for p in problems), "; ".join(problems) or "no problems")

    check("validate passes a good answer", validate(chapter, sig, good, old) == [], "; ".join(validate(chapter, sig, good, old)))
    check("validate passes a word-for-word keep", validate(chapter, sig, {"decision": "keep", **old}, old) == [])
    fails("an unknown decision", {**good, "decision": "replace"}, "decision must be one of")
    fails("a keep that changes the text", {**good, "decision": "keep"}, "word for word")
    fails("an empty heading", {**good, "heading": "  "}, "heading is empty")
    fails("an empty takeaway", {**good, "takeaway": ""}, "takeaway is empty")
    fails("a heading over the limit", {**good, "heading": "A " + "very " * 14 + "long heading."}, "characters")
    fails("a takeaway over the limit", {**good, "takeaway": "This takeaway " + "goes on and on " * 10 + "."}, "characters")
    fails("three sentences", {**good, "takeaway": "One. Two. Three."}, "more than 2 sentences")
    fails("a digit", {**good, "heading": "Nearly 45% ask you to ship the model."}, "digit")
    fails("an em dash", {**good, "heading": "Nearly half — ship the model."}, "dash")
    fails("an en dash", {**good, "heading": "Nearly half – ship the model."}, "dash")
    fails("a spaced hyphen", {**good, "heading": "Nearly half - ship the model."}, "dash")
    for word in ["buzzword", "hype", "hyped", "just", "merely", "actually", "simply", "revolution",
                 "game-changer", "skyrocket", "explode", "booming"]:
        fails(f'the banned word "{word}"', {**good, "takeaway": f"Employers {word} expect you to run it."}, "banned word")
    fails("a claim the numbers contradict", {**good, "heading": "Most ask you to ship the model."}, "contradicts")
    check("validate rejects a non-object answer", validate(chapter, sig, ["keep"], old) != [])
    check("validate allows a hyphenated word", text_problems("heading", "Mid-level and senior.", HEADING_MAX) == [])

    # Direction checks: the trend.
    trend = BY_ID["trend"].direction_check

    def trend_ok(cls, heading, takeaway="It has been close to half of the job."):
        return trend({"trend_class": cls}, heading, takeaway) is None

    check("trend: steady allows 'Steady, not rising.'", trend_ok("steady", "Steady, not rising."))
    for word in ["rising", "growing", "climbing", "surging", "falling", "declining", "dropping"]:
        check(f"trend: steady rejects '{word}'", not trend_ok("steady", f"The share is {word}."))
    for word in ["steady", "flat", "falling"]:
        check(f"trend: rising rejects '{word}'", not trend_ok("rising", f"The share is {word}."))
    check("trend: rising rejects 'not rising'", not trend_ok("rising", "Not rising."))
    check("trend: rising allows 'Rising, month after month.'", trend_ok("rising", "Rising, month after month."))
    for word in ["steady", "flat", "rising"]:
        check(f"trend: falling rejects '{word}'", not trend_ok("falling", f"The share is {word}."))
    check("trend: falling allows 'Not rising. Now slowly falling.'", trend_ok("falling", "Not rising. Now slowly falling."))
    check("trend: steady rejects 'no longer steady'", not trend_ok("steady", "No longer steady."))

    # Direction checks: which side of half.
    half = BY_ID["production-share"].direction_check
    check("half: 'most' rejected at 49.9", half({"production_share": 49.9}, "Most ask you to ship it.", "x.") is not None)
    check("half: 'most' allowed at 50.0", half({"production_share": 50.0}, "Most ask you to ship it.", "x.") is None)
    check("half: 'more than half' rejected at 49.9", half({"production_share": 49.9}, "More than half ask.", "x.") is not None)
    check("half: 'fewer than half' rejected at 50.0", half({"production_share": 50.0}, "Fewer than half ask.", "x.") is not None)
    check("half: 'almost half' rejected at 50.0", half({"production_share": 50.0}, "Almost half ask.", "x.") is not None)
    check("half: 'nearly half' rejected at 61.0", half({"production_share": 61.0}, "Nearly half ask.", "x.") is not None)
    check("half: 'nearly half' allowed at 49.9", half({"production_share": 49.9}, "Nearly half ask.", "x.") is None)
    check("half: 'the most named' is not a claim about half",
          half({"production_share": 20.0}, "Deployment is the most named practice.", "It is most often asked.") is None)
    mentions = BY_ID["ai-mentions"].direction_check
    check("half: ai-mentions seed passes today (68.9 and 44.7)",
          mentions({"ai_keyword_share": 68.9, "ai_skill_share": 44.7},
                   "Most postings mention AI. Almost half name a specific skill.", "x.") is None)
    check("half: ai-mentions rejects 'almost half' when both shares are over half",
          mentions({"ai_keyword_share": 68.9, "ai_skill_share": 52.0},
                   "Most postings mention AI. Almost half name a specific skill.", "x.") is not None)
    check("half: ai-mentions rejects 'most' when both shares are under half",
          mentions({"ai_keyword_share": 48.0, "ai_skill_share": 30.0},
                   "Most postings mention AI. Almost half name a specific skill.", "x.") is not None)
    for cid, key in [("titles", "ordinary_title_share"), ("depth", "one_or_two_share")]:
        fn = BY_ID[cid].direction_check
        check(f"half: {cid} rejects 'most' at 49.9", fn({key: 49.9}, "Most do.", "x.") is not None)
        check(f"half: {cid} rejects 'nearly half' at 50.0", fn({key: 50.0}, "Nearly half do.", "x.") is not None)


def check_seed_and_examples():
    seed = story.load_seed()
    check("seed: one entry per chapter", sorted(seed) == sorted(c.id for c in CHAPTERS))
    for c in CHAPTERS:
        entry = seed[c.id]
        problems = text_problems("heading", entry["heading"], HEADING_MAX) + text_problems("takeaway", entry["takeaway"], TAKEAWAY_MAX)
        check(f"seed text passes the writing rules: {c.id}", problems == [], "; ".join(problems))
        check(f"chapter has three examples, keep / edit / rewrite: {c.id}",
              [e.decision for e in c.examples] == ["keep", "edit", "rewrite"])
        for e in c.examples:
            problems = (text_problems("heading", e.heading, HEADING_MAX) + text_problems("takeaway", e.takeaway, TAKEAWAY_MAX)
                        + text_problems("situation", e.situation, 500))
            check(f"example text passes the writing rules: {c.id} {e.decision}", problems == [], "; ".join(problems))
    # The seed must also pass every direction check against today's numbers.
    report = fixture_report()
    for c in CHAPTERS:
        if c.direction_check:
            verdict = c.direction_check(c.signals(report), seed[c.id]["heading"], seed[c.id]["takeaway"])
            check(f"seed text fits today's direction check: {c.id}", verdict is None, verdict or "")


# ---------------------------------------------------------------------------
# update_story paths
# ---------------------------------------------------------------------------

def check_paths():
    report = fixture_report()

    # Seed: no previous story, eleven seeded entries, no call.
    no_call = NoCallClient()
    block, log = story.update_story(report, None, client=no_call)
    check("seed path: eleven entries", len(block) == 11 and list(block) == [c.id for c in CHAPTERS])
    check("seed path: every entry is seeded", all(r["action"] == "seeded" for r in log) and all(e["source"] == "seed" for e in block.values()))
    check("seed path: zero calls", no_call.calls == 0)
    check("seed path: baseline is today's signals",
          all(block[c.id]["baseline"] == c.signals(report) for c in CHAPTERS))
    seed = story.load_seed()
    check("seed path: text is the seed text", all(block[c.id]["heading"] == seed[c.id]["heading"] for c in CHAPTERS))

    # Unchanged: same numbers, entries carried over byte for byte, no call.
    previous = json.loads(json.dumps(block))
    again, log = story.update_story(report, previous, client=no_call)
    check("unchanged path: entries carried over byte for byte", json.dumps(again, sort_keys=True) == json.dumps(previous, sort_keys=True))
    check("unchanged path: every action is unchanged", all(r["action"] == "unchanged" for r in log))
    check("unchanged path: zero calls", no_call.calls == 0)

    # The client is never made when nothing crossed a line.
    made = []
    original = story.make_client
    story.make_client = lambda: made.append(1) or NoCallClient()
    try:
        story.update_story(report, previous)
    finally:
        story.make_client = original
    check("unchanged path: no client is made without a rewrite", made == [])

    # Rewrite: production share crosses half; the stub gives a valid edit.
    moved = copy.deepcopy(report)
    moved["production"]["requires"]["share"] = 0.53
    answer = {"decision": "edit", "heading": "More than half ask you to ship the model.",
              "takeaway": "Building the model is only part of the job. Many employers also expect you to run it."}
    stub = StubClient([answer])
    block2, log = story.update_story(moved, previous, client=stub)
    row = next(r for r in log if r["chapter"] == "production-share")
    entry = block2["production-share"]
    check("rewrite path: one call", len(stub.calls) == 1)
    check("rewrite path: action is edited", row["action"] == "edited", row["action"])
    check("rewrite path: new text stored", entry["heading"] == answer["heading"] and entry["source"] == "model"
          and entry["model"] == "claude-opus-5-5")
    check("rewrite path: baseline moves to today's numbers", entry["baseline"]["production_share"] == 53.0)
    check("rewrite path: the seed text it descends from is carried along",
          entry["seed_heading"] == previous["production-share"]["seed_heading"]
          and entry["seed_takeaway"] == previous["production-share"]["seed_takeaway"])
    check("rewrite path: other chapters untouched",
          all(block2[cid] == previous[cid] for cid in previous if cid != "production-share"))
    call = stub.calls[0]
    check("rewrite path: hard max_tokens 2000", call.get("max_tokens") == 2000)
    check("rewrite path: model and low effort", call.get("model") == "claude-opus-5-5" and call["output_config"]["effort"] == "low")
    check("rewrite path: JSON schema output", call["output_config"]["format"]["type"] == "json_schema")
    check("rewrite path: no thinking budget, no forced tool", "thinking" not in call and "tool_choice" not in call and "tools" not in call)
    check("rewrite path: usage logged", row["usage"] and row["usage"][0]["input_tokens"] == 900
          and row["usage"][0]["output_tokens"] == 120 and row["usage"][0]["elapsed_s"] is not None)

    # A "keep" still moves the baseline, so it does not trigger next week.
    keep = {"decision": "keep", "heading": previous["production-share"]["heading"],
            "takeaway": previous["production-share"]["takeaway"]}
    moved_keep = copy.deepcopy(report)
    moved_keep["production"]["requires"]["share"] = 0.39
    stub = StubClient([keep])
    block3, log = story.update_story(moved_keep, previous, client=stub)
    row = next(r for r in log if r["chapter"] == "production-share")
    check("keep path: action is kept by model", row["action"] == "kept by model", row["action"])
    check("keep path: baseline moves", block3["production-share"]["baseline"]["production_share"] == 39.0)
    _, log = story.update_story(moved_keep, block3, client=NoCallClient())
    check("keep path: next week with the same numbers makes no call", all(r["action"] == "unchanged" for r in log))

    # Retry: one invalid answer, then a valid one.
    bad = {**answer, "heading": "More than 50% ask you to ship the model."}
    stub = StubClient([bad, answer])
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        block4, log = story.update_story(moved, previous, client=stub)
    check("retry path: the rejected attempt's problems go to stderr on one line",
          any(line.startswith("story: production-share attempt 1 rejected:") and "digit" in line
              for line in err.getvalue().splitlines()), err.getvalue())
    check("retry path: two calls, success", len(stub.calls) == 2 and block4["production-share"]["heading"] == answer["heading"])
    check("retry path: the second message names the problem", "rejected" in stub.calls[1]["messages"][0]["content"]
          and "digit" in stub.calls[1]["messages"][0]["content"])

    # Each kind of failed attempt counts, then a valid answer passes.
    for name, reply in [("a refusal", (answer, "refusal")), ("a cut-off answer", (answer, "max_tokens")),
                        ("unparseable output", "not json"), ("an SDK error", RuntimeError("boom"))]:
        stub = StubClient([reply, answer])
        result = rewrite_chapter(BY_ID["production-share"], previous["production-share"],
                                 BY_ID["production-share"].signals(moved), ["test"], stub)
        check(f"retry path: {name} is a failed attempt", len(stub.calls) == 2 and result["decision"] == "edit")

    # Abort: two failures raise StoryError.
    stub = StubClient([bad, RuntimeError("down")])
    try:
        story.update_story(moved, previous, client=stub)
        check("abort path: StoryError after two failures", False, "no error raised")
    except StoryError as exc:
        check("abort path: StoryError after two failures", len(stub.calls) == 2 and "production-share" in str(exc))

    # Dry run: reports the chapter, calls nothing, carries the text.
    no_call = NoCallClient()
    block5, log = story.update_story(moved, previous, dry_run=True, client=no_call)
    row = next(r for r in log if r["chapter"] == "production-share")
    check("dry run: flags the chapter and makes no call", row["action"] == "would ask the model" and no_call.calls == 0)
    check("dry run: carries the previous text untouched", block5 == previous)

    # Reseed: an edited seed.json text replaces the published text, no call.
    original_seed = story.load_seed
    edited = copy.deepcopy(seed)
    edited["cloud"]["heading"] = "Cloud is the tool they name most often."
    edited_block = copy.deepcopy(block2)  # production-share holds model text here
    story.load_seed = lambda: copy.deepcopy(edited)
    try:
        no_call = NoCallClient()
        block6, log = story.update_story(moved, edited_block, client=no_call)
        actions = {r["chapter"]: r["action"] for r in log}
        check("reseed path: the edited chapter is reseeded", actions["cloud"] == "reseeded"
              and next(r for r in log if r["chapter"] == "cloud")["reasons"] == ["seed.json was edited"], str(actions))
        check("reseed path: zero calls", no_call.calls == 0)
        check("reseed path: new text, source seed, today's baseline",
              block6["cloud"]["heading"] == edited["cloud"]["heading"] and block6["cloud"]["source"] == "seed"
              and block6["cloud"]["seed_heading"] == edited["cloud"]["heading"]
              and block6["cloud"]["baseline"] == BY_ID["cloud"].signals(moved))
        check("reseed path: other chapters carried over, model text included",
              all(actions[cid] == "unchanged" for cid in actions if cid != "cloud")
              and block6["production-share"] == edited_block["production-share"])
        _, log = story.update_story(moved, block6, client=NoCallClient())
        check("reseed path: next week is unchanged", all(r["action"] == "unchanged" for r in log))

        legacy = copy.deepcopy(previous)
        del legacy["titles"]["seed_heading"]
        story.load_seed = original_seed
        _, log = story.update_story(report, legacy, client=NoCallClient())
        check("reseed path: an entry with no stored seed text is reseeded",
              next(r for r in log if r["chapter"] == "titles")["action"] == "reseeded")

        contradicting = copy.deepcopy(seed)
        contradicting["production-share"]["heading"] = "Most ask you to ship the model."
        story.load_seed = lambda: copy.deepcopy(contradicting)
        for name, prev in [("a reseed", previous), ("a first seed", None)]:
            try:
                story.update_story(report, prev, client=NoCallClient())
                check(f"reseed path: {name} the numbers contradict aborts", False, "no error raised")
            except StoryError as exc:
                check(f"reseed path: {name} the numbers contradict aborts",
                      "production-share" in str(exc) and "contradicts" in str(exc), str(exc))
        bad_seed = copy.deepcopy(seed)
        bad_seed["pay"]["takeaway"] = "Few postings, about 30%, state a salary."
        story.load_seed = lambda: copy.deepcopy(bad_seed)
        try:
            story.update_story(report, previous, client=NoCallClient())
            check("reseed path: an edited seed with a digit aborts", False, "no error raised")
        except StoryError as exc:
            check("reseed path: an edited seed with a digit aborts", "pay" in str(exc) and "digit" in str(exc), str(exc))
    finally:
        story.load_seed = original_seed

    # Force: one call on a chapter whose numbers did not move.
    stub = StubClient([{"decision": "keep", **{k: previous["trend"][k] for k in ("heading", "takeaway")}}])
    _, log = story.update_story(report, previous, force="trend", client=stub)
    check("force: one call on the forced chapter only", len(stub.calls) == 1
          and [r["chapter"] for r in log if r["usage"]] == ["trend"])


def check_build_abort():
    """A failed rewrite through export_report.build writes nothing."""
    import nltk

    nltk.download = lambda *args, **kwargs: True  # analyse_job_market downloads wordnet on import; keep this offline
    import export_report

    report = fixture_report()
    previous_block, _ = story.update_story(report, None, client=NoCallClient())
    moved = copy.deepcopy(report)
    moved["production"]["requires"]["share"] = 0.53
    bad = {"decision": "edit", "heading": "More than 50% ask.", "takeaway": "Many do."}
    original = export_report.compute_files
    export_report.compute_files = lambda: (copy.deepcopy(moved), {"rows": []}, {"rows": []})
    try:
        with tempfile.TemporaryDirectory() as tmp:
            prev_path = Path(tmp) / "previous.json"
            prev_path.write_text(json.dumps({**report, "story": previous_block}), encoding="utf-8")
            out = Path(tmp) / "out"
            stub = StubClient([bad, bad])
            try:
                export_report.build(out, check=False, previous_report=prev_path, client=stub)
                check("abort through build: stops the run", False, "build returned")
            except SystemExit as exc:
                check("abort through build: stops the run", str(exc).startswith("Story update failed"), str(exc))
            check("abort through build: nothing written", not out.exists() or not any(out.iterdir()))
            check("abort through build: two calls", len(stub.calls) == 2)

            # And the normal week through build: same numbers, no call, story written.
            export_report.compute_files = lambda: (copy.deepcopy(report), {"rows": []}, {"rows": []})
            no_call = NoCallClient()
            written, paths, log = export_report.build(out, check=False, previous_report=prev_path, client=no_call)
            saved = json.loads((out / "report.json").read_text(encoding="utf-8"))
            check("build: unchanged week writes the carried story", saved["story"] == previous_block and no_call.calls == 0)

            original_seed = story.load_seed
            contradicting = story.load_seed()
            contradicting["production-share"]["heading"] = "Most ask you to ship the model."
            story.load_seed = lambda: copy.deepcopy(contradicting)
            out3 = Path(tmp) / "out3"
            try:
                export_report.build(out3, check=False, previous_report=prev_path, client=NoCallClient())
                check("build: an edited seed the numbers contradict stops the run", False, "build returned")
            except SystemExit as exc:
                check("build: an edited seed the numbers contradict stops the run",
                      "production-share" in str(exc) and not out3.exists(), str(exc))
            finally:
                story.load_seed = original_seed

            missing = Path(tmp) / "missing.json"
            try:
                export_report.build(Path(tmp) / "out2", check=False, previous_report=missing, client=no_call)
                check("build: an unreadable previous report stops the run", False)
            except SystemExit as exc:
                check("build: an unreadable previous report stops the run", "previous report" in str(exc)
                      and not (Path(tmp) / "out2").exists())
    finally:
        export_report.compute_files = original


if __name__ == "__main__":
    check_rules()
    check_trend_class()
    check_validation()
    check_seed_and_examples()
    check_paths()
    check_build_abort()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed:")
        for name in FAILURES:
            print(f"  {name}")
        sys.exit(1)
    print("All story checks passed")
