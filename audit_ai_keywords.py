"""
Precision audit for AI keywords (AI in Data Science page): show real snippets
around each match so a human can judge whether the keyword means what we think.

For words under a context rule (analyse_job_market.CONTEXT_RULES), R's own
pattern or the own-company rule, --rejected shows the matches the rule throws
away, to check it is not dropping real ones. A few skills outside the AI list
that have their own rule (EXTRA_SKILLS) can be audited by name too.

Usage:
    poetry run python audit_ai_keywords.py                        # every AI skill
    poetry run python audit_ai_keywords.py Orchestration          # one skill (canonical name)
    poetry run python audit_ai_keywords.py Orchestration --rejected
    poetry run python audit_ai_keywords.py R --samples 20
    poetry run python audit_ai_keywords.py Tracing --us-preview --rejected
    poetry run python audit_ai_keywords.py --samples 30 --data path/to/jobs_merged.json[.gz]

Decisions are recorded in docs/ai_keyword_audit.md.
"""

import argparse
import gzip
import json
import logging
import random
import re
from urllib.parse import urlencode
from urllib.request import urlopen

import pandas as pd
import streamlit  # noqa: F401  (imported first so its loggers exist; silenced below)

for _name in ("streamlit.runtime.caching.cache_data_api",
              "streamlit.runtime.scriptrunner_utils.script_run_context"):
    logging.getLogger(_name).setLevel(logging.ERROR)

from analyse_job_market import clean_data, iter_skill_matches, keyword_categories  # noqa: E402
from lib.data import fetch_job_data, process_jobs  # noqa: E402

CONTEXT_CHARS = 90
AI_SKILLS = [s for s in keyword_categories["Artificial Intelligence"] if s != "AI"]
# Not AI skills, but matched by a one-off rule worth auditing the same way.
EXTRA_SKILLS = ["R", "Neo4j", "Palantir Foundry"]


def load_postings(path=None):
    """Deduplicated postings, from the dashboard's data source or a given file."""
    if path:
        raw = open(path, "rb").read()
        data = json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)
    else:
        data = fetch_job_data()
    return clean_data(process_jobs(data["jobs"]))


def load_us_preview():
    """Use one daily cross-occupation sample to check ambiguous words outside DS."""
    params = {"limit": 100}
    jobs = []
    snapshot = None
    for _ in range(5):
        url = "https://api.thejobsapi.com/v1/demo/jobs?" + urlencode(params)
        with urlopen(url, timeout=20) as response:
            page = json.load(response)
        sample = page["sample"]
        if snapshot is None:
            snapshot = sample
        if sample != snapshot or sample["country"] != "US":
            raise ValueError("The sample changed during the audit. Run it again.")
        jobs.extend(page["jobs"])
        if not page.get("next_cursor"):
            break
        params["cursor"] = page["next_cursor"]

    if not jobs or len(jobs) != sample["size"] or len({j["id"] for j in jobs}) != len(jobs):
        raise ValueError("Incomplete or repeated sample. Run the audit again.")
    rows = [{"title": j["title"], "company_name": j["organization"], "description": j["description_text"]}
            for j in jobs if j.get("description_text")]
    if not rows:
        raise ValueError("No job descriptions in the sample.")
    df = clean_data(pd.DataFrame(rows))
    print(f"US control sample across occupations, refreshed {sample['refreshed_at']}. "
          f"{len(df)} deduplicated postings with descriptions from {len(jobs)} postings. Dashboard data excluded.")
    return df


def snippets_for(skill, df, samples, rejected=False, seed=0):
    """Random context windows around the skill's matches, one per posting."""
    hits = []
    for _, row in df.iterrows():
        desc = row["description"] or ""
        for canonical, _, start, end, counted in iter_skill_matches(desc, row["company_name"]):
            if canonical == skill and counted != rejected:
                text = re.sub(r"[-/]", " ", desc)
                window = text[max(0, start - CONTEXT_CHARS):end + CONTEXT_CHARS]
                hits.append(f"  [{row['company_name']}] ...{' '.join(window.split())}...")
                break
    random.Random(seed).shuffle(hits)
    return len(hits), hits[:samples]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("skill", nargs="?", help="Audit only this skill")
    parser.add_argument("--samples", type=int, default=15)
    parser.add_argument("--rejected", action="store_true", help="Show matches dropped by the context rule")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--us-preview", action="store_true", help="Check one skill on a daily US sample across occupations")
    source.add_argument("--data", help="Local jobs_merged.json(.gz) instead of the dashboard's data source")
    args = parser.parse_args()

    if args.skill and args.skill not in AI_SKILLS + EXTRA_SKILLS:
        raise SystemExit(f"Unknown skill {args.skill!r}. Use a canonical name:\n  "
                         + "\n  ".join(AI_SKILLS + EXTRA_SKILLS))

    if args.us_preview and not args.skill:
        parser.error("--us-preview needs one skill, for example Tracing")
    if args.us_preview:
        try:
            df = load_us_preview()
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise SystemExit(f"Could not audit the US sample: {error}") from None
    else:
        df = load_postings(args.data)
    for skill in [args.skill] if args.skill else AI_SKILLS:
        total, snippets = snippets_for(skill, df, args.samples, rejected=args.rejected)
        label = "posting" if total == 1 else "postings"
        if args.rejected:
            label += " where a rule dropped it"
        print(f"\n=== {skill}  ({total} {label}) ===")
        print("\n".join(snippets) if snippets else "  no matches")
