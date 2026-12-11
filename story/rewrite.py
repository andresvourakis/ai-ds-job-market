"""
One model call per chapter whose numbers clearly changed, and the checks its
answer must pass before it can be published.

The call goes to the Anthropic Messages API through the official SDK with a
JSON schema as the output format, so the answer is {"decision", "heading",
"takeaway"}. The model is told to change as little as possible: keep the
text word for word when it is still true, make the smallest edit that fixes
it, and rewrite only when the claim no longer holds.

Cost limits, Andres's standing rules for every paid call: a hard max_tokens,
no SDK retries (the client is made with max_retries=0 and a 60 second
timeout, in story/__init__.py), one usage line per call on stderr, and one
explicit retry here. A refusal, a cut-off answer, unparseable output, an SDK
error or a failed check all count as a failed attempt; two failed attempts
raise StoryError and the export stops without writing anything.
"""

import json
import re
import sys
import time

MODEL = "claude-opus-5-5"
MAX_TOKENS = 2000  # the answer is a few dozen tokens; the rest is room for the model's thinking
EFFORT = "low"
ATTEMPTS = 2

HEADING_MAX = 70
TAKEAWAY_MAX = 160
MAX_SENTENCES = 2
DECISIONS = ("keep", "edit", "rewrite")

BANNED_WORDS = [
    "buzzword", "buzzwords", "hype", "hyped", "hyping", "just", "merely", "actually", "simply",
    "revolution", "revolutionary", "revolutionize", "revolutionise", "game-changer", "game changer",
    "game-changing", "skyrocket", "skyrockets", "skyrocketed", "skyrocketing",
    "explode", "explodes", "exploded", "exploding", "explosive", "booming", "boom",
]
_BANNED = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in BANNED_WORDS) + r")\b", re.IGNORECASE)

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": list(DECISIONS)},
        "heading": {"type": "string"},
        "takeaway": {"type": "string"},
    },
    "required": ["decision", "heading", "takeaway"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = f"""You keep the chapter headings of a weekly report on Data Scientist job postings true to its data. Each chapter has a heading and one takeaway sentence. The numbers behind this chapter have clearly changed since its text was written. Decide whether the heading and takeaway still fit the numbers now.

Change as little as possible.
- If both are still true, answer "keep" and return them word for word.
- If a small word change makes them true again, answer "edit" and make only that change.
- Answer "rewrite" only when the claim no longer holds, and say plainly what the numbers now show.

Writing rules:
- Plain words a reader with no context understands. Calm and factual, no hype.
- Never frame employers as using AI as a buzzword or as not knowing what they want.
- No digits. The exact numbers appear in the text below the heading. Words such as "half" or "most" are fine when true.
- No em dashes or en dashes.
- Heading at most {HEADING_MAX} characters, takeaway at most {TAKEAWAY_MAX} characters, at most two sentences each.
- Never use these words: {", ".join(BANNED_WORDS)}.

Answer with the JSON object only."""


class StoryError(Exception):
    """A chapter needed new text and could not get valid text in two attempts."""


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def sentence_count(text):
    text = text.strip()
    if not text:
        return 0
    ends = len(re.findall(r"[.!?](?=\s|$)", text))
    return ends if text[-1] in ".!?" else ends + 1


def text_problems(label, text, limit):
    """The writing rules for one piece of text: everything validate checks except the chapter's claims."""
    if not isinstance(text, str) or not text.strip():
        return [f"{label} is empty"]
    problems = []
    if len(text) > limit:
        problems.append(f"{label} is {len(text)} characters, the limit is {limit}")
    if sentence_count(text) > MAX_SENTENCES:
        problems.append(f"{label} has more than {MAX_SENTENCES} sentences")
    if re.search(r"\d", text):
        problems.append(f"{label} contains a digit")
    if "—" in text or "–" in text or " - " in text:
        problems.append(f"{label} uses a dash as punctuation")
    for match in _BANNED.finditer(text):
        problems.append(f'{label} uses the banned word "{match.group(0)}"')
    return problems


def validate(chapter, current_signals, result, old_entry=None):
    """
    Every reason the answer cannot be published; an empty list means it can.
    `old_entry` is the text the model was shown, needed for the rule that a
    "keep" returns it word for word.
    """
    if not isinstance(result, dict):
        return ["the answer is not a JSON object"]
    problems = []
    decision = result.get("decision")
    heading = result.get("heading")
    takeaway = result.get("takeaway")
    if decision not in DECISIONS:
        problems.append(f"decision must be one of {', '.join(DECISIONS)}, got {decision!r}")
    if decision == "keep" and old_entry is not None and (
            heading != old_entry.get("heading") or takeaway != old_entry.get("takeaway")):
        problems.append('decision is "keep" but the text differs from the current text; keep must return it word for word')
    problems += text_problems("heading", heading, HEADING_MAX)
    problems += text_problems("takeaway", takeaway, TAKEAWAY_MAX)
    if chapter.direction_check and isinstance(heading, str) and isinstance(takeaway, str):
        verdict = chapter.direction_check(current_signals, heading, takeaway)
        if verdict:
            problems.append(f"the text contradicts the numbers now: {verdict}")
    return problems


# ---------------------------------------------------------------------------
# The prompt
# ---------------------------------------------------------------------------

def _value(value):
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) if value else "none"
    return "not measured" if value is None else str(value)


def _numbers(chapter, signals):
    return "\n".join(f"- {chapter.labels.get(name, name)}: {_value(value)}" for name, value in signals.items())


def build_user_message(chapter, old_entry, current_signals, reasons):
    examples = "\n".join(
        f"{i}. Situation: {ex.situation}\n   Answer: {ex.decision}. Heading: \"{ex.heading}\" Takeaway: \"{ex.takeaway}\""
        for i, ex in enumerate(chapter.examples, 1)
    )
    flagged = "\n".join(f"- {reason}" for reason in reasons)
    written = old_entry.get("written_at", "unknown")
    return f"""Chapter: {chapter.id}
What it is about: {chapter.about}

Current heading: "{old_entry['heading']}"
Current takeaway: "{old_entry['takeaway']}"

Numbers when this text was written ({written}):
{_numbers(chapter, old_entry.get('baseline', {}))}

Numbers now:
{_numbers(chapter, current_signals)}

What code flagged:
{flagged}

Examples for this chapter (situations, not today's data):
{examples}"""


# ---------------------------------------------------------------------------
# The call
# ---------------------------------------------------------------------------

def _usage_line(entry):
    return (f"story: {entry['chapter']} attempt {entry['attempt']}: model={entry['model']} "
            f"input_tokens={entry['input_tokens']} output_tokens={entry['output_tokens']} "
            f"elapsed={entry['elapsed_s']}s stop_reason={entry['stop_reason']}"
            + (f" error={entry['error']}" if entry.get("error") else ""))


def _attempt(chapter, user_message, client, attempt):
    """One call. Returns (parsed answer or None, problem or None, usage entry)."""
    started = time.monotonic()
    usage = {"chapter": chapter.id, "attempt": attempt, "model": MODEL,
             "input_tokens": None, "output_tokens": None, "elapsed_s": None, "stop_reason": None}
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        )
    except Exception as exc:  # any SDK or network error is a failed attempt, never a silent pass
        usage["elapsed_s"] = round(time.monotonic() - started, 2)
        usage["error"] = type(exc).__name__
        print(_usage_line(usage), file=sys.stderr)
        return None, f"the call failed: {type(exc).__name__}: {exc}", usage

    usage["elapsed_s"] = round(time.monotonic() - started, 2)
    tokens = getattr(response, "usage", None)
    usage["input_tokens"] = getattr(tokens, "input_tokens", None)
    usage["output_tokens"] = getattr(tokens, "output_tokens", None)
    usage["stop_reason"] = getattr(response, "stop_reason", None)
    print(_usage_line(usage), file=sys.stderr)

    if usage["stop_reason"] == "refusal":
        return None, "the model refused", usage
    if usage["stop_reason"] == "max_tokens":
        return None, f"the answer was cut off at max_tokens={MAX_TOKENS}", usage
    text = next((block.text for block in (response.content or []) if getattr(block, "type", None) == "text"), None)
    if not text:
        return None, "the answer had no text", usage
    try:
        parsed = json.loads(text)
    except ValueError as exc:
        return None, f"the answer is not valid JSON: {exc}", usage
    return parsed, None, usage


def rewrite_chapter(chapter, old_entry, current_signals, reasons, client):
    """
    Ask the model whether this chapter's text still fits and return
    {"decision", "heading", "takeaway", "usage": [one entry per call]}.
    At most two calls; raises StoryError when neither gives a valid answer.
    """
    base_message = build_user_message(chapter, old_entry, current_signals, reasons)
    message = base_message
    usage_log = []
    failures = []
    for attempt in range(1, ATTEMPTS + 1):
        parsed, problem, usage = _attempt(chapter, message, client, attempt)
        usage_log.append(usage)
        problems = [problem] if problem else validate(chapter, current_signals, parsed, old_entry)
        if not problems:
            return {"decision": parsed["decision"], "heading": parsed["heading"],
                    "takeaway": parsed["takeaway"], "usage": usage_log}
        if not problem:
            print(f"story: {chapter.id} attempt {attempt} rejected: {'; '.join(problems)}", file=sys.stderr)
        failures.append(f"attempt {attempt}: " + "; ".join(problems))
        message = (base_message + "\n\nYour previous answer was rejected:\n"
                   + "\n".join(f"- {p}" for p in problems)
                   + "\nAnswer again and follow every rule.")
    error = StoryError(f"{chapter.id}: no valid text after {ATTEMPTS} attempts ({' | '.join(failures)})")
    error.usage = usage_log
    raise error
