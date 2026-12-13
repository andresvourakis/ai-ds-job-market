"""
The eleven chapters of the job market story and the rules that decide when a
chapter's heading may have stopped fitting the data.

The pages on futureproofds.com tell the report as a story: six chapters on the
AI page (src/lib/job-market/story-ai.ts in the site repo) and five on the ML
in production page (story-production.ts). Each chapter has a heading and one
takeaway sentence. Every week this module works out, per chapter, the handful
of numbers that heading depends on (its "signals") and compares them with the
numbers the current text was written for (its "baseline"). Only when a line is
crossed does story/rewrite.py ask a model to look at the text again.

The lines are the "clear change" table agreed with Andres on 2026-12-11:

  - "Moves N points" means the absolute difference between the baseline and
    the current value, both in percentage points rounded to one decimal, is N
    or more.
  - "Crosses half" means one value is under 50 and the other 50 or over,
    and it only counts when the share also moved at least 2 points from the
    baseline, so a share sitting at 50 does not trigger a call every week
    (decided 2026-12-11).
  - The trend's class change only counts when the slope also moved at least
    0.3 points a month from the baseline slope, for the same reason.
  - Ranked names (top skills, top levels, most named cloud) are compared as
    the stored list or name.

Each chapter also carries what it is about, three examples for the prompt
(keep, small edit, full rewrite) and, where the text makes a claim code can
test, a direction check that rejects text the current numbers contradict.
"""

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

# Levels in career order, the same list the export uses; ties in a ranking of
# levels are broken by this order so the ranking is stable run to run.
SENIORITY_ORDER = ['Intern', 'Junior', 'Mid', 'Senior', 'Staff+', 'Tech Lead', 'Manager', 'Director+']

# Skills the site's overall top list leaves out (OVERALL_SKIPPED in
# story-ai.ts): the bare word, an ordinary word, and Model Deployment.
OVERALL_SKIPPED = {"AI", "Evaluation", "Model Deployment"}

# The trend class: least-squares slope over the last six full months, in
# percentage points per month. More than +1.0 is rising, less than -1.0 is
# falling, anything in between (the lines included) is steady.
TREND_MONTHS = 6
TREND_LINE = 1.0

# Against flapping at a line: crossing half needs a move of at least this many
# points, and a trend class change a slope move of at least this many points a
# month, both measured from the baseline.
HALF_MIN_MOVE = 2
TREND_MIN_SLOPE_MOVE = 0.3


def pct(share):
    """A 0 to 1 share as a percentage rounded to one decimal."""
    return round(float(share) * 100, 1)


def moved(baseline, current, points):
    """True when the value moved `points` percentage points or more."""
    return round(abs(current - baseline), 1) >= points


def crosses_half(baseline, current):
    return (baseline >= 50) != (current >= 50)


def _move_reasons(label, baseline, current, points, half=False):
    reasons = []
    if half and crosses_half(baseline, current) and moved(baseline, current, HALF_MIN_MOVE):
        reasons.append(f"{label} crossed half: {baseline}% then, {current}% now")
    elif moved(baseline, current, points):
        reasons.append(
            f"{label} moved {round(current - baseline, 1):+} points "
            f"({baseline}% then, {current}% now; the line is {points:g})"
        )
    return reasons


def _named(rows, name):
    for row in rows:
        if row["name"] == name:
            return row
    return {"name": name, "share": 0.0}


def _level_rank(rows):
    """Level rows sorted by share, highest first, ties in career order."""
    order = {level: i for i, level in enumerate(SENIORITY_ORDER)}
    return sorted(rows, key=lambda r: (-r["share"], order.get(r["level"], len(order))))


def full_months(report, rows):
    """
    The monthly rows without the month the report was made in, as the site's
    fullOnly does: the month in progress is left out unless that would leave
    fewer than two rows.
    """
    report_month = str(report.get("generated_at", ""))[:7]
    full = [row for row in rows if row["month"] < report_month]
    return full if len(full) >= 2 else list(rows)


def slope(values):
    """Least-squares slope of values against 0, 1, 2, ... (0.0 for fewer than two)."""
    n = len(values)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n
    sxx = sum((i - mean_x) ** 2 for i in range(n))
    sxy = sum((i - mean_x) * (y - mean_y) for i, y in enumerate(values))
    return sxy / sxx


def trend_class(value):
    value = round(value, 6)  # so a slope of exactly the line is not tipped over by float noise
    if value > TREND_LINE:
        return "rising"
    if value < -TREND_LINE:
        return "falling"
    return "steady"


# ---------------------------------------------------------------------------
# Direction checks: claims the text may not make when the numbers say otherwise
# ---------------------------------------------------------------------------

_WORDS = re.compile(r"[a-z']+")
_NEGATIONS = {"not", "no", "never", "nor", "without", "neither"}
_NEGATION_BRIDGES = {"longer", "yet", "been", "be", "really"}


def _words_with_negation(text):
    """(word, negated) for every word; negated when 'not', 'no longer' and the like sit just before it."""
    words = _WORDS.findall(text.lower())
    out = []
    for i, word in enumerate(words):
        prev1 = words[i - 1] if i >= 1 else ""
        prev2 = words[i - 2] if i >= 2 else ""
        negated = (
            prev1 in _NEGATIONS or prev1.endswith("n't")
            or ((prev2 in _NEGATIONS or prev2.endswith("n't")) and prev1 in _NEGATION_BRIDGES)
        )
        out.append((word, negated))
    return out


TREND_WORDS = {
    "rising": {"rising", "rise", "rises", "risen", "rose", "growing", "grow", "grows", "grew", "grown",
               "climbing", "climb", "climbs", "climbed", "surging", "surge", "surges", "surged",
               "increasing", "increase", "increases", "increased", "upward"},
    "falling": {"falling", "fall", "falls", "fell", "fallen", "declining", "decline", "declines", "declined",
                "dropping", "drop", "drops", "dropped", "decreasing", "decrease", "decreases", "decreased",
                "shrinking", "shrink", "shrinks", "shrank", "downward"},
    "steady": {"steady", "steadily", "flat", "stable", "unchanged"},
}


def trend_direction_check(signals, heading, takeaway):
    """
    The text may only describe the trend class the numbers measure. Saying the
    other classes is out ("rising" when steady); so is denying the measured
    one ("not rising" when rising). A negated other class is fine, which is
    how "Steady, not rising." stays valid while the trend is steady.
    """
    measured = signals["trend_class"]
    problems = []
    for word, negated in _words_with_negation(f"{heading} {takeaway}"):
        for cls, vocab in TREND_WORDS.items():
            if word not in vocab:
                continue
            if cls != measured and not negated:
                problems.append(f'says "{word}" but the measured trend is {measured}')
            elif cls == measured and negated:
                problems.append(f'denies "{word}" but the measured trend is {measured}')
    return "; ".join(problems) or None


# "Most" as a claim about a share, not "the most named" or "most often/likely".
_MORE_THAN_HALF = re.compile(
    r"(?<!the )\bmost\b(?! (?:often|likely|common|commonly))|\bmore than half\b|\bover half\b|\bmajority\b"
)
_LESS_THAN_HALF = re.compile(
    r"\b(?:fewer than half|less than half|under half|almost half|nearly half|just under half|a minority)\b"
)


def half_check(*keys):
    """
    A direction check for chapters whose text says which side of half a share
    is on. "Most" or "more than half" needs a share of 50 or more; "fewer than
    half", "almost half" or "nearly half" needs one under 50. With two shares
    (AI mentions and AI skills) a phrase passes when either share supports it,
    so a true sentence is never rejected; a phrase no share supports is.
    """
    def check(signals, heading, takeaway):
        text = f"{heading} {takeaway}".lower()
        values = [signals[k] for k in keys]
        problems = []
        match = _MORE_THAN_HALF.search(text)
        if match and not any(v >= 50 for v in values):
            problems.append(f'says "{match.group(0)}" but the share is under half ({", ".join(f"{v}%" for v in values)})')
        match = _LESS_THAN_HALF.search(text)
        if match and not any(v < 50 for v in values):
            problems.append(f'says "{match.group(0)}" but the share is half or more ({", ".join(f"{v}%" for v in values)})')
        return "; ".join(problems) or None
    return check


# ---------------------------------------------------------------------------
# The chapters
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Example:
    situation: str
    decision: str  # keep | edit | rewrite
    heading: str
    takeaway: str


@dataclass(frozen=True)
class Chapter:
    id: str
    about: str
    labels: dict  # signal name -> plain description for the prompt
    signals: Callable[[dict], dict]
    crossed: Callable[[dict, dict], list]
    examples: list = field(default_factory=list)
    direction_check: Optional[Callable[[dict, str, str], Optional[str]]] = None


# AI 1 ----------------------------------------------------------------------

def _ai_mentions_signals(report):
    ai = report["ai"]
    return {
        "ai_keyword_share": pct(ai["with_ai_keyword"]["share"]),
        "ai_skill_share": pct(ai["with_ai_skill"]["share"]),
    }


def _ai_mentions_crossed(b, c):
    return (_move_reasons("The share of postings that mention AI", b["ai_keyword_share"], c["ai_keyword_share"], 5, half=True)
            + _move_reasons("The share that names a specific AI skill", b["ai_skill_share"], c["ai_skill_share"], 5, half=True))


# AI 2 ----------------------------------------------------------------------

def _ai_skills_signals(report):
    ai = report["ai"]
    overall = [row["name"] for row in ai["top_skills"] if row["name"] not in OVERALL_SKIPPED]
    return {
        "top_ai_skills": [row["name"] for row in ai["top_ai_skills"][:3]],
        "top_overall_skills": overall[:3],
    }


def _ai_skills_crossed(b, c):
    reasons = []
    if b["top_ai_skills"] != c["top_ai_skills"]:
        reasons.append(f"The three most named AI skills changed or reordered: {', '.join(b['top_ai_skills'])} then, "
                       f"{', '.join(c['top_ai_skills'])} now")
    if set(b["top_overall_skills"]) != set(c["top_overall_skills"]):
        reasons.append(f"The top three skills overall changed: {', '.join(b['top_overall_skills'])} then, "
                       f"{', '.join(c['top_overall_skills'])} now")
    return reasons


# AI 3 ----------------------------------------------------------------------

def _titles_signals(report):
    return {"ordinary_title_share": pct(report["ai"]["title_type"]["general"]["share"])}


def _titles_crossed(b, c):
    return _move_reasons("The share of AI postings with an ordinary title",
                         b["ordinary_title_share"], c["ordinary_title_share"], 7, half=True)


# AI 4 ----------------------------------------------------------------------

def _ai_level_signals(report):
    ranked = _level_rank(report["ai"]["seniority"])[:2]
    return {
        "top_two_levels": sorted((row["level"] for row in ranked), key=SENIORITY_ORDER.index),
        "top_two_share": round(sum(pct(row["share"]) for row in ranked), 1),
    }


def _ai_level_crossed(b, c):
    reasons = []
    if set(b["top_two_levels"]) != set(c["top_two_levels"]):
        reasons.append(f"The two largest levels changed: {' and '.join(b['top_two_levels'])} then, "
                       f"{' and '.join(c['top_two_levels'])} now")
    reasons += _move_reasons("The combined share of the two largest levels", b["top_two_share"], c["top_two_share"], 7)
    return reasons


# AI 5 ----------------------------------------------------------------------

def _depth_signals(report):
    buckets = {row["bucket"]: row["share"] for row in report["ai"]["skill_depth"]}
    return {
        "one_or_two_share": pct(buckets.get("1-2", 0.0)),
        "six_or_more_share": pct(buckets.get("6-10", 0.0) + buckets.get("11+", 0.0)),
    }


def _depth_crossed(b, c):
    return (_move_reasons("The share of AI postings listing one or two AI terms",
                          b["one_or_two_share"], c["one_or_two_share"], 7, half=True)
            + _move_reasons("The share listing six or more AI terms",
                            b["six_or_more_share"], c["six_or_more_share"], 5))


# AI 6 ----------------------------------------------------------------------

def _pay_signals(report):
    diff = report["ai"]["salary"]["avg_diff_pct"]
    return {"avg_pay_diff": None if diff is None else round(float(diff), 1)}


def _pay_crossed(b, c):
    old, new = b["avg_pay_diff"], c["avg_pay_diff"]
    if old is None and new is None:
        return []
    if old is None or new is None:
        return [f"The average pay difference is {'no longer' if new is None else 'now'} measured "
                f"({old} then, {new} now)"]
    reasons = []
    if (old >= 0) != (new >= 0):
        reasons.append(f"The average pay difference changed direction: {old:+}% then, {new:+}% now")
    elif moved(old, new, 5):
        reasons.append(f"The average pay difference moved {round(new - old, 1):+} points "
                       f"({old:+}% then, {new:+}% now; the line is 5)")
    return reasons


# Production 1 --------------------------------------------------------------

def _production_share_signals(report):
    return {"production_share": pct(report["production"]["requires"]["share"])}


def _production_share_crossed(b, c):
    return _move_reasons("The share of postings that ask for production work",
                         b["production_share"], c["production_share"], 5, half=True)


# Production 2 --------------------------------------------------------------

DEPLOYMENT_AREA = "Deployment & Serving"


def _work_vs_tool_signals(report):
    areas = report["production"]["areas"]
    tool_led = [row["area"] for row in areas if row["tool_share"] > row["practice_share"]]
    deploy = next((row for row in areas if row["area"] == DEPLOYMENT_AREA), {"practice_share": 0.0, "tool_share": 0.0})
    return {
        "tool_led_areas": len(tool_led),
        "tool_led_area_names": tool_led,
        "deployment_work_share": pct(deploy["practice_share"]),
        "deployment_tool_share": pct(deploy["tool_share"]),
        "deployment_gap": round(pct(deploy["practice_share"]) - pct(deploy["tool_share"]), 1),
    }


def _work_vs_tool_crossed(b, c):
    reasons = []
    if b["tool_led_areas"] != c["tool_led_areas"]:
        reasons.append(f"The number of areas where a tool is named more than the work changed: "
                       f"{b['tool_led_areas']} then, {c['tool_led_areas']} now")
    if moved(b["deployment_gap"], c["deployment_gap"], 7):
        reasons.append(f"The deployment gap (work minus tool) moved {round(c['deployment_gap'] - b['deployment_gap'], 1):+} "
                       f"points ({b['deployment_gap']} then, {c['deployment_gap']} now; the line is 7)")
    return reasons


# Production 3 --------------------------------------------------------------

def _cloud_signals(report):
    prod = report["production"]
    clouds = sorted(prod["clouds"], key=lambda r: (-r["share"], r["name"]))
    tools = sorted(prod["tools"], key=lambda r: (-r["share"], r["name"]))
    top_cloud = clouds[0] if clouds else {"name": None, "share": 0.0}
    top_tool = tools[0] if tools else {"name": None, "share": 0.0}
    return {
        "top_cloud": top_cloud["name"],
        "top_cloud_share": pct(top_cloud["share"]),
        "top_other_tool": top_tool["name"],
        "top_other_tool_share": pct(top_tool["share"]),
        "cloud_lead": round(pct(top_cloud["share"]) - pct(top_tool["share"]), 1),
    }


def _cloud_crossed(b, c):
    reasons = []
    if b["top_cloud"] != c["top_cloud"]:
        reasons.append(f"The most named cloud changed: {b['top_cloud']} then, {c['top_cloud']} now")
    if b["cloud_lead"] > 0 and c["cloud_lead"] <= 0:
        reasons.append(f"The cloud's lead over the most named other tool disappeared: {b['cloud_lead']} points then, "
                       f"{c['cloud_lead']} now ({c['top_other_tool']} at {c['top_other_tool_share']}%)")
    elif moved(b["cloud_lead"], c["cloud_lead"], 7):
        reasons.append(f"The cloud's lead over the most named other tool moved {round(c['cloud_lead'] - b['cloud_lead'], 1):+} "
                       f"points ({b['cloud_lead']} then, {c['cloud_lead']} now; the line is 7)")
    return reasons


# Production 4 --------------------------------------------------------------

def _production_level_signals(report):
    rows = report["production"]["seniority"]
    ranked = _level_rank(rows)
    by_level = {row["level"]: pct(row["share"]) for row in rows}
    intern, senior = by_level.get("Intern", 0.0), by_level.get("Senior", 0.0)
    return {
        "top_level": ranked[0]["level"] if ranked else None,
        "top_level_share": pct(ranked[0]["share"]) if ranked else 0.0,
        "intern_share": intern,
        "senior_share": senior,
        "senior_intern_gap": round(senior - intern, 1),
    }


def _production_level_crossed(b, c):
    reasons = []
    if b["top_level"] != c["top_level"]:
        reasons.append(f"The level with the highest share changed: {b['top_level']} then, {c['top_level']} now")
    if moved(b["senior_intern_gap"], c["senior_intern_gap"], 7):
        reasons.append(f"The gap between interns and seniors moved {round(c['senior_intern_gap'] - b['senior_intern_gap'], 1):+} "
                       f"points ({b['senior_intern_gap']} then, {c['senior_intern_gap']} now; the line is 7)")
    return reasons


# Production 5 --------------------------------------------------------------

def _trend_signals(report):
    rows = full_months(report, report["production"]["monthly"])[-TREND_MONTHS:]
    shares = [float(row["share"]) * 100 for row in rows]
    value = slope(shares)
    return {
        "trend_class": trend_class(value),
        "trend_slope": round(value, 2),
        "trend_months": [row["month"] for row in rows],
        "trend_low": round(min(shares), 1) if shares else 0.0,
        "trend_high": round(max(shares), 1) if shares else 0.0,
    }


def _trend_crossed(b, c):
    slope_moved = round(abs(c["trend_slope"] - b["trend_slope"]), 2) >= TREND_MIN_SLOPE_MOVE
    if b["trend_class"] != c["trend_class"] and slope_moved:
        return [f"The six month trend changed class: {b['trend_class']} then ({b['trend_slope']:+} points a month), "
                f"{c['trend_class']} now ({c['trend_slope']:+} points a month)"]
    return []


CHAPTERS = [
    Chapter(
        id="ai-mentions",
        about=("How many Data Scientist postings mention AI at all, and how many name a specific AI skill "
               "such as LLMs or RAG rather than only the word AI."),
        labels={
            "ai_keyword_share": "share of all postings that mention AI (%)",
            "ai_skill_share": "share of all postings that name a specific AI skill (%)",
        },
        signals=_ai_mentions_signals,
        crossed=_ai_mentions_crossed,
        direction_check=half_check("ai_keyword_share", "ai_skill_share"),
        examples=[
            Example("The share that mentions AI rose a little and the share naming a specific skill is still a bit under half.",
                    "keep",
                    "Most postings mention AI. Almost half name a specific skill.",
                    "The share that names a specific skill is the number to plan around: it is how often the job itself asks for AI work."),
            Example("The share naming a specific skill passed half, and most postings still mention AI.",
                    "edit",
                    "Most postings mention AI. More than half name a specific skill.",
                    "The share that names a specific skill is the number to plan around: it is how often the job itself asks for AI work."),
            Example("Fewer than half of postings now mention AI at all, and about a third name a specific skill.",
                    "rewrite",
                    "Fewer than half mention AI. Fewer still name a skill.",
                    "AI is part of a minority of these jobs. Where it does appear, the skill it names is what to plan around."),
        ],
    ),
    Chapter(
        id="ai-skills",
        about=("Which AI skills postings name most often, and whether the long standing basics (Python, "
               "machine learning, SQL) still lead the skills overall."),
        labels={
            "top_ai_skills": "the three most named AI skills, in order",
            "top_overall_skills": "the three most named skills overall, in order",
        },
        signals=_ai_skills_signals,
        crossed=_ai_skills_crossed,
        examples=[
            Example("Generative AI and NLP swapped places, but the same three AI skills lead and Python, machine learning and SQL still lead overall.",
                    "keep",
                    "The skills behind the word.",
                    "AI skills are being added to the job, not swapped in for it."),
            Example("Large language models now sit among the three most named skills overall, beside Python and machine learning.",
                    "edit",
                    "The skills behind the word.",
                    "AI skills are being added to the job, and one now sits among the most asked for."),
            Example("Large language models now lead every skill overall, ahead of Python and SQL.",
                    "rewrite",
                    "Large language models now lead the list of skills.",
                    "Working with large language models is now asked for more often than the long standing basics."),
        ],
    ),
    Chapter(
        id="titles",
        about=("Whether postings that mention AI carry an ordinary title such as Data Scientist, or put AI, "
               "machine learning or generative AI in the title itself."),
        labels={"ordinary_title_share": "share of postings that mention AI with an ordinary title (%)"},
        signals=_titles_signals,
        crossed=_titles_crossed,
        direction_check=half_check("ordinary_title_share"),
        examples=[
            Example("The share with an ordinary title fell a little, and most postings that mention AI still carry one.",
                    "keep",
                    "The job title rarely says AI.",
                    "Search by AI job titles and you miss most of the jobs that ask for AI."),
            Example("The share with an ordinary title dropped to a little above half.",
                    "edit",
                    "The job title often does not say AI.",
                    "Search by AI job titles and you miss many of the jobs that ask for AI."),
            Example("Fewer than half of the postings that mention AI now carry an ordinary title.",
                    "rewrite",
                    "More of the jobs now say AI in the title.",
                    "Searching by AI job titles now finds most of the jobs that ask for AI, though not all of them."),
        ],
    ),
    Chapter(
        id="ai-level",
        about="Which seniority levels the postings that mention AI are for, read from the job title.",
        labels={
            "top_two_levels": "the two largest levels among postings that mention AI",
            "top_two_share": "their combined share of postings that mention AI (%)",
        },
        signals=_ai_level_signals,
        crossed=_ai_level_crossed,
        examples=[
            Example("Mid-level and senior are still the two largest levels; their combined share fell by several points.",
                    "keep",
                    "AI shows up at every level.",
                    "AI postings are spread across levels much like all Data Scientist postings."),
            Example("Senior and staff level are now the two largest levels, and junior roles are still there.",
                    "edit",
                    "AI shows up at every level, most often at senior.",
                    "AI postings lean toward senior roles, though every level still asks for it."),
            Example("Senior and staff level now make up most postings that mention AI, and junior roles are rare.",
                    "rewrite",
                    "AI is now asked mostly of senior people.",
                    "Most postings that mention AI are now for senior and staff level roles, so AI work is expected after some years of experience."),
        ],
    ),
    Chapter(
        id="depth",
        about=("How many different AI terms a posting that mentions AI lists, from one or two to six or more. "
               "The word AI on its own counts as a term, so these are terms, not skills."),
        labels={
            "one_or_two_share": "share of postings that mention AI listing one or two AI terms (%)",
            "six_or_more_share": "share listing six or more AI terms (%)",
        },
        signals=_depth_signals,
        crossed=_depth_crossed,
        direction_check=half_check("one_or_two_share"),
        examples=[
            Example("The share listing one or two AI terms fell by several points but is still well above half.",
                    "keep",
                    "Most list one or two AI terms. A few ask for depth.",
                    "Postings that list six or more read like roles built around AI, not roles with AI added."),
            Example("The share listing six or more AI terms grew clearly, while one or two is still the usual ask.",
                    "edit",
                    "Most list one or two AI terms. More now ask for depth.",
                    "Postings that list six or more read like roles built around AI, not roles with AI added."),
            Example("Fewer than half now list one or two AI terms; three or more is now the usual ask.",
                    "rewrite",
                    "Most AI postings now list several AI terms.",
                    "AI is becoming a larger part of these roles, not a single line in the list of requirements."),
        ],
    ),
    Chapter(
        id="pay",
        about=("How the advertised median salary of postings that mention AI compares with postings at the "
               "same level that do not, averaged over levels. Few postings state a salary."),
        labels={"avg_pay_diff": "average difference in advertised median pay, AI against no AI, same level (%)"},
        signals=_pay_signals,
        crossed=_pay_crossed,
        examples=[
            Example("The average difference moved by several points, and postings that mention AI still advertise a somewhat higher median.",
                    "keep",
                    "Pay: a difference, not a premium.",
                    "Few postings state a salary, so read this as a signal, not a measurement."),
            Example("The average difference narrowed to almost nothing.",
                    "edit",
                    "Pay: about the same either way.",
                    "Few postings state a salary, so read this as a signal, not a measurement."),
            Example("Postings that mention AI now advertise a lower median than those at the same level that do not.",
                    "rewrite",
                    "Pay: postings that mention AI advertise less.",
                    "Few postings state a salary, so read this as a signal. For now the gap runs the other way."),
        ],
    ),
    Chapter(
        id="production-share",
        about=("How many Data Scientist postings ask for production work: deploying models, serving them, "
               "automating the pipeline and monitoring what runs."),
        labels={"production_share": "share of all postings that ask for production work (%)"},
        signals=_production_share_signals,
        crossed=_production_share_crossed,
        direction_check=half_check("production_share"),
        examples=[
            Example("The share asking for production work moved by several points and is still a little under half.",
                    "keep",
                    "Nearly half ask you to ship the model.",
                    "Building the model is only part of the job. Many employers also expect you to run it."),
            Example("The share asking for production work passed half.",
                    "edit",
                    "More than half ask you to ship the model.",
                    "Building the model is only part of the job. Many employers also expect you to run it."),
            Example("The share asking for production work fell to about a quarter.",
                    "rewrite",
                    "About one in four ask you to ship the model.",
                    "Running models in production is part of some of these jobs, but most stop at building the model."),
        ],
    ),
    Chapter(
        id="work-vs-tool",
        about=("Whether postings ask for production work itself or name a specific tool for it, area by area. "
               "Deployment is the area with by far the most demand."),
        labels={
            "tool_led_areas": "number of production areas where a tool is named more often than the work",
            "tool_led_area_names": "those areas",
            "deployment_work_share": "share of all postings asking for deployment or serving (%)",
            "deployment_tool_share": "share naming a deployment tool such as FastAPI or Flask (%)",
            "deployment_gap": "deployment work share minus deployment tool share (points)",
        },
        signals=_work_vs_tool_signals,
        crossed=_work_vs_tool_crossed,
        examples=[
            Example("One more area now names the tool more often than the work, but deployment still shows a wide gap.",
                    "keep",
                    "For deployment, they ask for the work, not the tool.",
                    "What they are hiring for is someone who can get a model running and keep it running."),
            Example("The deployment gap narrowed, though the work is still asked for far more often than any tool.",
                    "edit",
                    "For deployment, they ask for the work more than the tool.",
                    "What they are hiring for is someone who can get a model running and keep it running."),
            Example("For deployment, a tool is now named about as often as the work.",
                    "rewrite",
                    "For deployment, they now name the tool as often as the work.",
                    "More employers say which serving tools they use, so knowing one of them matters as much as knowing the work."),
        ],
    ),
    Chapter(
        id="cloud",
        about=("Which cloud platforms postings name (AWS, Azure, Databricks, Google Cloud and the managed ML "
               "services), and how the most named one compares with every other production tool."),
        labels={
            "top_cloud": "the most named cloud platform",
            "top_cloud_share": "its share of all postings (%)",
            "top_other_tool": "the most named production tool that is not a cloud platform",
            "top_other_tool_share": "its share of all postings (%)",
            "cloud_lead": "the cloud's lead over that tool (points)",
        },
        signals=_cloud_signals,
        crossed=_cloud_crossed,
        examples=[
            Example("AWS is still the most named cloud, and its lead over every other tool shrank by several points but stays wide.",
                    "keep",
                    "Cloud is the one tool they do name.",
                    "If a posting names any tool for production work, it is most likely a cloud platform."),
            Example("The cloud's lead over other tools narrowed a lot, though a cloud platform is still named most.",
                    "edit",
                    "Cloud is the tool they name most often.",
                    "If a posting names a tool for production work, a cloud platform is the most likely one."),
            Example("Docker is now named more often than any cloud platform.",
                    "rewrite",
                    "Containers have overtaken cloud as the tool they name.",
                    "If a posting names a tool for production work, it is now most likely Docker, ahead of any cloud platform."),
        ],
    ),
    Chapter(
        id="production-level",
        about=("How the share of postings at each level that ask for production work changes from intern "
               "to director. Each level is its own group."),
        labels={
            "top_level": "the level with the highest share asking for production work",
            "top_level_share": "that level's share (%)",
            "intern_share": "share of intern postings asking for production work (%)",
            "senior_share": "share of senior postings asking for production work (%)",
            "senior_intern_gap": "senior share minus intern share (points)",
        },
        signals=_production_level_signals,
        crossed=_production_level_crossed,
        examples=[
            Example("Tech leads still have the highest share, and the gap between interns and seniors narrowed by several points.",
                    "keep",
                    "The ask grows from intern to tech lead.",
                    "The more senior the hands-on role, the more you are expected to own the model after the notebook."),
            Example("Staff level now has the highest share, a little above tech leads.",
                    "edit",
                    "The ask grows from intern to staff level.",
                    "The more senior the hands-on role, the more you are expected to own the model after the notebook."),
            Example("Interns and seniors are now asked for production work about equally often.",
                    "rewrite",
                    "The ask is much the same at every level.",
                    "Production work is now expected of newcomers about as often as of senior people, so it is worth learning early."),
        ],
    ),
    Chapter(
        id="trend",
        about=("Whether the share of postings that ask for production work is rising, steady or falling, "
               "measured as the trend over the last six full months."),
        labels={
            "trend_class": "the six month trend: rising, steady or falling (more than one point a month either way)",
            "trend_slope": "the trend in points per month",
            "trend_months": "the months measured",
            "trend_low": "lowest monthly share in those months (%)",
            "trend_high": "highest monthly share in those months (%)",
        },
        signals=_trend_signals,
        crossed=_trend_crossed,
        direction_check=trend_direction_check,
        examples=[
            Example("The trend is still steady, moving by less than a point a month.",
                    "keep",
                    "Steady, not rising.",
                    "It has been close to half of the job for as long as I have been counting."),
            Example("The trend turned from steady to falling by a little more than a point a month.",
                    "edit",
                    "Not rising. Now slowly falling.",
                    "It was close to half of the job for a long time and is now slipping a little."),
            Example("The trend turned from steady to rising by about two points a month.",
                    "rewrite",
                    "Rising, month after month.",
                    "More postings each month ask you to run the models you build, not only to build them."),
        ],
    ),
]

BY_ID = {chapter.id: chapter for chapter in CHAPTERS}
CHAPTER_IDS = [chapter.id for chapter in CHAPTERS]
