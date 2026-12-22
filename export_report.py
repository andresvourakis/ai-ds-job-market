"""
Export every number behind both dashboard pages as three small JSON files.

The job market pages on futureproofds.com tell the same story as this
dashboard, but they cannot run Python, so they read these files instead
(schema_version 1 for all three; the contracts live in the site repo's plan
for the job market page):

  - report.json: every headline, chart series, monthly trend and keyword list
    the pages show.
  - postings_stats.json: one compact row per deduplicated posting with no
    text about it (date, level, skill ids, flags, title type bits, salary),
    so the pages can filter and recount every chart.
  - postings_list.json: title, company, location and link per posting, in the
    same row order, for the pages' explorer. No descriptions, no ids.

Every number comes from the same functions the dashboard calls (process_jobs
-> clean_data -> extract_skills_per_job, build_ai_jobs_df, lib/production.py,
lib/titles.py), over the full dataset with no date filter, so the pages and
the dashboard cannot disagree. Shares are fractions from 0 to 1 rounded to
four decimals. Before writing, a self-check recounts report.json's headline
figures from the stats rows and fails the run if any differ, so the stats file
can always rebuild the report. The weekly workflow
(.github/workflows/weekly_report.yml) runs this after the Monday scrape and
publishes the three files next to the dataset on Hugging Face. Nothing the
Streamlit app reads is touched.

report.json also carries the story's chapter headings and takeaways
(`story`, built by the story/ package). After the self-check and before any
file is written, the last published report.json is read back from Hugging
Face so each chapter's text can be compared with the numbers it was written
for; only a chapter whose numbers clearly changed gets one model call. If
that fails twice the run stops here, so nothing is written or published.

Usage:
    poetry run python export_report.py [--out output/report] [--upload] [--no-check]
        [--story-dry-run] [--story-force CHAPTER_ID] [--previous-report PATH]
"""

import argparse
import ast
import inspect
import json
import logging
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pandas as pd
import streamlit  # noqa: F401  (imported first so its loggers exist, see below)

# lib.data caches with @st.cache_data; outside Streamlit that logs "No runtime
# found" warnings. Silenced by name, as in production_report.py.
for _name in ("streamlit.runtime.caching.cache_data_api",
              "streamlit.runtime.scriptrunner_utils.script_run_context"):
    logging.getLogger(_name).setLevel(logging.ERROR)

from analyse_job_market import (  # noqa: E402
    CONTEXT_RULES,
    CONTEXT_WINDOW,
    _form_to_canonical,
    clean_data,
    extract_skills_per_job,
    keyword_categories,
    keyword_groups,
)
from lib import production  # noqa: E402
from lib.ai import AI_AREAS, GENERAL_AI_TERMS, SHOWN_ONLY_TOOLS  # noqa: E402
from lib.data import build_ai_jobs_df, fetch_job_data, process_jobs  # noqa: E402
from lib.titles import (  # noqa: E402
    categorize_title_type,
    extract_ai_specialization,
    normalize_job_title,
)
from story import CHAPTER_IDS, StoryError, format_table, update_story  # noqa: E402

SCHEMA_VERSION = 1
DATASET_URL = "https://huggingface.co/datasets/futureproofds/ai-ds-job-market"
REPO_URL = "https://github.com/andresvourakis/ai-ds-job-market"
HF_REPO_ID = os.getenv("HF_DATASET_REPO", "futureproofds/ai-ds-job-market")
PREVIOUS_REPORT_URL = f"https://huggingface.co/datasets/{HF_REPO_ID}/resolve/main/report.json"

# The cities the scraper searches, one after the other. Copied from the
# `locations` list in the scraper repo (ds-google-job-search,
# dsgooglejobsearch/search.py); keep the two in step.
CITIES = [
    "New York, NY",
    "San Francisco, CA",
    "Seattle, WA",
    "Austin, TX",
    "Boston, MA",
    "Chicago, IL",
    "Los Angeles, CA",
    "Denver, CO",
    "Atlanta, GA",
    "Washington, DC",
]

# Career order, the same list the seniority chart on the production page uses.
SENIORITY_ORDER = ['Intern', 'Junior', 'Mid', 'Senior', 'Staff+', 'Tech Lead', 'Manager', 'Director+']

# The salary section compares levels in this order; Intern is left out there.
SALARY_LEVELS = ['Junior', 'Mid', 'Senior', 'Staff+', 'Tech Lead', 'Manager', 'Director+']

DEDUPE_RULE = (
    "Two postings count as one when they have the same title, the same company "
    "and the same first half of the description, so reposts and relists are counted once."
)

AI_CATEGORY = "Artificial Intelligence"


def share(count, total):
    return round(count / total, 4) if total else 0.0


def count_share(count, total):
    return {"count": int(count), "share": share(count, total)}


# ---------------------------------------------------------------------------
# Source
# ---------------------------------------------------------------------------

def build_source(df, raw_postings, metadata):
    dated = df['posted_at_date'].dropna()
    return {
        "query": metadata.get("query", "Data Scientist"),
        "country": metadata.get("location", "United States"),
        "cities": CITIES,
        "first_posting_date": dated.min().strftime("%Y-%m-%d") if len(dated) else None,
        "last_posting_date": dated.max().strftime("%Y-%m-%d") if len(dated) else None,
        "raw_postings": raw_postings,
        "postings": len(df),
        "dated_postings": int(len(dated)),
        "companies": int(df['company_name'].nunique()),
        "dataset_url": DATASET_URL,
        "repo_url": REPO_URL,
    }


# ---------------------------------------------------------------------------
# AI page (sections/metrics.py, top_skills.py, ai_titles.py, skill_analysis.py,
# salary.py)
# ---------------------------------------------------------------------------

def build_salary(df, ai_jobs_df):
    """The salary section's logic: same thresholds, same levels, same average."""
    result = {
        "share_with_salary": share(int(df['salary_mid'].notna().sum()), len(df)),
        "ai_n": 0,
        "non_ai_n": 0,
        "avg_diff_pct": None,
        "by_level": [],
    }

    jobs_with_salary = ai_jobs_df[ai_jobs_df['salary_mid'].notna()].copy()
    non_ai_jobs = df[~df.index.isin(ai_jobs_df.index)]
    non_ai_with_salary = non_ai_jobs[non_ai_jobs['salary_mid'].notna()].copy()
    result["ai_n"] = len(jobs_with_salary)
    result["non_ai_n"] = len(non_ai_with_salary)

    if len(jobs_with_salary) < 20 or len(non_ai_with_salary) < 10:
        return result

    jobs_with_salary['seniority'] = jobs_with_salary['title'].apply(lambda t: normalize_job_title(t)[0])
    non_ai_with_salary['seniority'] = non_ai_with_salary['title'].apply(lambda t: normalize_job_title(t)[0])

    rows = []
    for seniority in SALARY_LEVELS:
        ai_sen = jobs_with_salary[jobs_with_salary['seniority'] == seniority]
        non_ai_sen = non_ai_with_salary[non_ai_with_salary['seniority'] == seniority]
        if len(ai_sen) >= 3 and len(non_ai_sen) >= 3:
            ai_median = ai_sen['salary_mid'].median()
            non_ai_median = non_ai_sen['salary_mid'].median()
            rows.append({
                "level": seniority,
                "ai_median": round(float(ai_median)),
                "non_ai_median": round(float(non_ai_median)),
                "diff_pct": float((ai_median - non_ai_median) / non_ai_median * 100),
                "ai_n": len(ai_sen),
                "non_ai_n": len(non_ai_sen),
            })

    if rows:
        # Average of the per-level differences, as the dashboard's metric does.
        result["avg_diff_pct"] = round(sum(r["diff_pct"] for r in rows) / len(rows), 2)
        for r in rows:
            r["diff_pct"] = round(r["diff_pct"], 2)
    result["by_level"] = rows
    return result


def build_ai(df, skill_counts, ai_jobs_df):
    n = len(df)
    n_ai = len(ai_jobs_df)
    ai_skills = keyword_categories.get(AI_CATEGORY, [])
    ai_set = set(ai_skills)

    has_specific = ai_jobs_df['ai_skills'].apply(lambda skills: any(s != 'AI' for s in skills))
    n_specific = int(has_specific.sum())

    # Top skills overall; ties broken by name so the file is stable run to run.
    top_skills = sorted(skill_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:25]

    # Same ranking as the AI chart in sections/top_skills.py (bare "AI" excluded).
    top_ai = sorted(
        [(skill, skill_counts.get(skill, 0)) for skill in ai_skills if skill != 'AI'],
        key=lambda x: x[1],
        reverse=True,
    )[:15]

    levels = ai_jobs_df['title'].apply(lambda t: normalize_job_title(t)[0])
    level_counts = levels.value_counts()

    title_types = ai_jobs_df['title'].apply(categorize_title_type)
    n_general = int((title_types == 'General').sum())
    n_specialized = int((title_types == 'AI-Specialized').sum())

    spec_counts = Counter()
    for title in ai_jobs_df['title']:
        for spec in extract_ai_specialization(title):
            if spec != 'General':
                spec_counts[spec] += 1

    pairs = Counter()
    for skills_list in ai_jobs_df['ai_skills']:
        if len(skills_list) >= 2:
            sorted_skills = sorted(skills_list)
            for i in range(len(sorted_skills)):
                for j in range(i + 1, len(sorted_skills)):
                    pairs[(sorted_skills[i], sorted_skills[j])] += 1

    depth_bins = pd.cut(
        ai_jobs_df['ai_skill_count'],
        bins=[1, 3, 6, 11, float('inf')],
        labels=['1-2', '3-5', '6-10', '11+'],
        right=False,
    )
    depth_counts = depth_bins.value_counts().sort_index()

    # Monthly: dated postings only, months with enough postings to be stable.
    ai_keyword = pd.Series(df.index.isin(ai_jobs_df.index), index=df.index)
    ai_specific = pd.Series(df.index.isin(ai_jobs_df.index[has_specific.values]), index=df.index)
    dated = df['posted_at_date'].notna()
    month = df.loc[dated, 'posted_at_date'].dt.to_period("M")
    monthly = pd.DataFrame({
        "keyword": ai_keyword[dated],
        "specific": ai_specific[dated],
    }).groupby(month).agg(postings=("keyword", "size"), keyword=("keyword", "mean"), specific=("specific", "mean"))
    monthly = monthly[monthly['postings'] >= production.MIN_POSTINGS_PER_MONTH]

    return {
        "with_ai_keyword": count_share(n_ai, n),
        "with_ai_skill": count_share(n_specific, n),
        "only_bare_ai": count_share(n_ai - n_specific, n),
        "avg_ai_skills_per_ai_posting": round(float(ai_jobs_df['ai_skill_count'].mean()), 4) if n_ai else 0.0,
        "top_skills": [
            {"name": name, "count": int(count), "share": share(count, n), "is_ai": name in ai_set}
            for name, count in top_skills
        ],
        "top_ai_skills": [
            {"name": name, "count": int(count), "share": share(count, n)}
            for name, count in top_ai
        ],
        "seniority": [
            {"level": level, "count": int(level_counts.get(level, 0)), "share": share(int(level_counts.get(level, 0)), n_ai)}
            for level in SENIORITY_ORDER
        ],
        "title_type": {
            "general": count_share(n_general, n_ai),
            "specialized": count_share(n_specialized, n_ai),
        },
        "specializations": [
            {"name": name, "count": count, "share": share(count, n_specialized)}
            for name, count in sorted(spec_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "skill_pairs": [
            {"a": a, "b": b, "count": count, "share": share(count, n_ai)}
            for (a, b), count in pairs.most_common(10)
        ],
        "skill_depth": [
            {"bucket": str(bucket), "count": int(count), "share": share(int(count), n_ai)}
            for bucket, count in depth_counts.items()
        ],
        "salary": build_salary(df, ai_jobs_df),
        "monthly": [
            {"month": str(m), "postings": int(row.postings),
             "ai_keyword_share": round(float(row.keyword), 4), "ai_skill_share": round(float(row.specific), 4)}
            for m, row in monthly.iterrows()
        ],
    }


# ---------------------------------------------------------------------------
# ML in Production page (lib/production.py, sections/production_*.py)
# ---------------------------------------------------------------------------

def skill_rows(prod_df, skills):
    """Count and share per skill, high to low (ties by name), zero counts dropped."""
    n = len(prod_df)
    counts = Counter()
    for found in prod_df['production_skills']:
        for skill in found:
            if skill in skills:
                counts[skill] += 1
    return [
        {"name": name, "count": count, "share": share(count, n)}
        for name, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def build_production(prod_df):
    n = len(prod_df)

    # The gap chart leaves out the platform category (no practices by design)
    # and puts the largest practice share first.
    summary = production.category_summary(prod_df)
    summary = summary[summary['category'] != production.CLOUD_CATEGORY]
    summary = summary.sort_values('practice_share', ascending=False)

    clouds = {row["name"]: row for row in skill_rows(prod_df, set(production.CLOUD_PLATFORMS))}
    cloud_rows = []
    for name in production.CLOUD_PLATFORMS:
        row = clouds.get(name, {"name": name, "count": 0, "share": 0.0})
        cloud_rows.append({**row, "counts_toward_headline": name in production.HEADLINE_PLATFORMS})
    cloud_rows.sort(key=lambda r: (-r["count"], r["name"]))

    breakdown = production.seniority_breakdown(prod_df).set_index('seniority')
    trend = production.monthly_trend(prod_df)

    return {
        "requires": count_share(int(prod_df['requires_production'].sum()), n),
        "names_tool_share": share(int(prod_df['names_tool'].sum()), n),
        "areas": [
            {"area": row.category, "practice_share": round(row.practice_share / 100, 4),
             "tool_share": round(row.tool_share / 100, 4)}
            for row in summary.itertuples()
        ],
        "practices": skill_rows(prod_df, production.practice_skills()),
        "tools": skill_rows(prod_df, production.tool_skills() - set(production.CLOUD_PLATFORMS)),
        "clouds": cloud_rows,
        "seniority": [
            {"level": level, "postings": int(breakdown.loc[level, 'postings']),
             "share": round(float(breakdown.loc[level, 'share']) / 100, 4)}
            for level in SENIORITY_ORDER if level in breakdown.index
        ],
        "monthly": [
            {"month": row.month, "postings": int(row.postings), "share": round(float(row.share) / 100, 4)}
            for row in trend.itertuples()
        ],
    }


# ---------------------------------------------------------------------------
# Method: read from the code's own structures so it cannot drift
# ---------------------------------------------------------------------------

def _regex_terms(pattern):
    """The alternatives of a \\b(?:a|b|c)\\b pattern, with an optional trailing s shown as (s)."""
    terms = []
    for group in re.findall(r"\\b\(\?:(.*?)\)\\b", pattern):
        for term in group.split("|"):
            term = re.sub(r"s\?$", "(s)", term)
            if term not in terms:
                terms.append(term)
    return terms


def _seniority_rules():
    """
    The (level, pattern) list inside normalize_job_title, read from its source
    so the published rules are the ones the code runs. Patterns are split into
    their alternatives; the first rule that matches wins, and Mid is also the
    default when none matches.
    """
    tree = ast.parse(inspect.getsource(normalize_job_title).lstrip())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "rules" for t in node.targets):
            rules = ast.literal_eval(node.value)
            return [{"level": level, "patterns": pattern.split("|")} for level, pattern in rules]
    raise RuntimeError("Could not find the seniority rules in lib/titles.py")


def build_method():
    groups = {group[0]: list(group) for group in keyword_groups}

    context = {}
    for form, support in CONTEXT_RULES.items():
        skill = _form_to_canonical.get(form, form)
        rule = context.setdefault(skill, {"skill": skill, "window_chars": CONTEXT_WINDOW, "nearby_terms": []})
        for term in _regex_terms(support.pattern):
            if term not in rule["nearby_terms"]:
                rule["nearby_terms"].append(term)

    return {
        "dedupe_rule": DEDUPE_RULE,
        "keyword_groups": len(keyword_groups),
        "keyword_variants": sum(len(group) for group in keyword_groups),
        "categories": [{"name": name, "skills": list(skills)} for name, skills in keyword_categories.items()],
        # Only names with a keyword group: a category name without one never matches.
        "ai_skills": [
            {"name": name, "variants": groups[name]}
            for name in keyword_categories.get(AI_CATEGORY, []) if name in groups
        ],
        "production_areas": [
            {"area": area, "practices": list(c["practices"]), "tools": list(c["tools"])}
            for area, c in production.PRODUCTION_CATEGORIES.items()
        ],
        # Display only: shown_only tools sit in their area but are not AI skills.
        "ai_areas": [
            {"area": area, "practices": list(c["practices"]), "tools": list(c["tools"]),
             "shown_only": [t for t in c["tools"] if t in SHOWN_ONLY_TOOLS]}
            for area, c in AI_AREAS.items()
        ],
        "ai_general_terms": list(GENERAL_AI_TERMS),
        "context_rules": list(context.values()),
        "seniority_rules": _seniority_rules(),
    }


# ---------------------------------------------------------------------------
# Posting files: stats rows for the recounts, the list for the explorer
# ---------------------------------------------------------------------------

# Bits of a stats row's `flags`, as the postings_stats.json contract defines them.
FLAG_AI_KEYWORD = 1
FLAG_AI_SKILL = 2
FLAG_REQUIRES_PRODUCTION = 4
FLAG_MODEL_DEPLOYMENT = 8
FLAG_NAMES_TOOL = 16

# One bit per entry, lowest bit first; the names extract_ai_specialization returns.
TITLE_TYPES = ["GenAI", "LLM", "NLP", "Agentic AI", "Machine Learning", "AI"]

# Query parameters that only say where a click came from. utm_* goes everywhere;
# the others are the tracking keys seen in the data (Greenhouse's gh_src,
# LinkedIn's trackingId and refId) plus the ad click ids. Ambiguous keys such
# as source, src and ref stay: on some job boards they are part of the link.
TRACKING_KEYS = {"gh_src", "trackingid", "refid", "gclid", "fbclid", "msclkid"}


def _is_tracking_key(key):
    # Some links carry "&amp;" in place of "&", so the key reads "amp;utm_source".
    key = key.lower()
    if key.startswith("amp;"):
        key = key[len("amp;"):]
    return key.startswith("utm_") or key in TRACKING_KEYS


def clean_link(link):
    """
    The link without tracking parameters. The query string is filtered piece
    by piece and rejoined as it was, so the encoding of the parameters that
    stay is untouched. If the result is not a usable http(s) URL, the
    original is kept: a long link beats a broken one.
    """
    if not link:
        return None
    try:
        parts = urlsplit(link)
        kept = [p for p in parts.query.split("&") if p and not _is_tracking_key(p.split("=", 1)[0])]
        cleaned = urlunsplit(parts._replace(query="&".join(kept)))
        check = urlsplit(cleaned)
    except ValueError:
        return link
    if check.scheme not in ("http", "https") or not check.netloc:
        return link
    return cleaned


def posting_link(apply_options, share_link):
    for opt in apply_options or []:
        if isinstance(opt, dict) and opt.get("link"):
            return clean_link(opt["link"])
    return clean_link(share_link) or None


def stats_skills(skill_counts):
    """Every skill that matches at least once, most frequent first (ties by name); the index is its id."""
    return [name for name, count in sorted(skill_counts.items(), key=lambda kv: (-kv[1], kv[0])) if count > 0]


def stats_kinds(skills):
    """
    Each skill's kind: 1 for the Artificial Intelligence category, 2 for a
    production practice, tool or cloud platform, 0 for the rest. A skill in
    both groups counts as AI.
    """
    ai_set = set(keyword_categories.get(AI_CATEGORY, []))
    production_set = production.all_production_skills()
    return [1 if name in ai_set else 2 if name in production_set else 0 for name in skills]


def build_stats(df, per_job_skills, ai_jobs_df, prod_df, skills, generated_at):
    """One row per posting: [date, level, [skill ids], flags, title_type_bits, salary_mid]."""
    skill_id = {name: i for i, name in enumerate(skills)}
    level_id = {level: i for i, level in enumerate(SENIORITY_ORDER)}
    title_bit = {name: 1 << i for i, name in enumerate(TITLE_TYPES)}

    # The same AI tests build_ai uses: any AI-category skill, and any besides bare "AI".
    ai_skills_by_idx = ai_jobs_df['ai_skills'].to_dict()

    rows = []
    for (idx, job), found in zip(df.iterrows(), per_job_skills):
        date = job['posted_at_date']
        ai_found = ai_skills_by_idx.get(idx, [])

        flags = 0
        if ai_found:
            flags |= FLAG_AI_KEYWORD
        if any(s != 'AI' for s in ai_found):
            flags |= FLAG_AI_SKILL
        if prod_df.at[idx, 'requires_production']:
            flags |= FLAG_REQUIRES_PRODUCTION
        if production.mentions_model_deployment(job['description']):
            flags |= FLAG_MODEL_DEPLOYMENT
        if prod_df.at[idx, 'names_tool']:
            flags |= FLAG_NAMES_TOOL

        title_bits = 0
        for spec in extract_ai_specialization(job['title']):
            title_bits |= title_bit.get(spec, 0)

        salary = job['salary_mid']
        rows.append([
            int(date.strftime("%Y%m%d")) if pd.notna(date) else None,
            level_id[normalize_job_title(job['title'])[0]],
            sorted(skill_id[s] for s in found),
            flags,
            title_bits,
            int(round(salary)) if pd.notna(salary) else None,
        ])

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "levels": SENIORITY_ORDER,
        "skills": skills,
        "skill_kind": stats_kinds(skills),
        "title_types": TITLE_TYPES,
        "rows": rows,
    }


def build_list(df, generated_at):
    """One row per posting, in the stats file's order: [title, company, location, link]."""
    rows = [
        [job['title'], job['company_name'], job['location'], posting_link(job['apply_options'], job['share_link'])]
        for _, job in df.iterrows()
    ]
    return {"schema_version": SCHEMA_VERSION, "generated_at": generated_at, "rows": rows}


# ---------------------------------------------------------------------------
# Self-check: the stats rows must rebuild report.json's headline figures
# ---------------------------------------------------------------------------

def check_stats(report, stats):
    """
    Recount report.json's headline figures from the stats rows alone and
    return one line per figure that differs (an empty list means they all
    match). This is the same recount the site does, so a mismatch here would
    be a filter on the page disagreeing with a headline number.
    """
    rows = stats["rows"]
    skills = stats["skills"]
    levels = stats["levels"]
    skill_id = {name: i for i, name in enumerate(skills)}
    skill_sets = [set(r[2]) for r in rows]
    n = len(rows)
    ai, prod = report["ai"], report["production"]
    problems = []

    def expect(label, got, want):
        if got != want:
            problems.append(f"{label}: stats give {got}, report.json has {want}")

    def count_flag(bit):
        return sum(1 for r in rows if r[3] & bit)

    def count_skill(name):
        i = skill_id.get(name)
        return 0 if i is None else sum(1 for s in skill_sets if i in s)

    expect("postings", n, report["source"]["postings"])

    n_ai = count_flag(FLAG_AI_KEYWORD)
    n_specific = count_flag(FLAG_AI_SKILL)
    expect("with_ai_keyword", n_ai, ai["with_ai_keyword"]["count"])
    expect("with_ai_skill", n_specific, ai["with_ai_skill"]["count"])
    expect("only_bare_ai", n_ai - n_specific, ai["only_bare_ai"]["count"])
    expect("production requires", count_flag(FLAG_REQUIRES_PRODUCTION), prod["requires"]["count"])
    expect("names_tool_share", share(count_flag(FLAG_NAMES_TOOL), n), prod["names_tool_share"])

    # Top skills count the phrase match only, so Model Deployment is its skill id here.
    for row in ai["top_skills"]:
        expect(f"top skill {row['name']}", count_skill(row["name"]), row["count"])

    # The practices chart counts Model Deployment by phrase or by the broad pattern.
    deploy_id = skill_id.get("Model Deployment")
    practices = {}
    for name in production.practice_skills():
        if name == "Model Deployment":
            count = sum(1 for r, s in zip(rows, skill_sets) if deploy_id in s or r[3] & FLAG_MODEL_DEPLOYMENT)
        else:
            count = count_skill(name)
        if count:
            practices[name] = count
    expect("production practices", practices, {row["name"]: row["count"] for row in prod["practices"]})

    ai_rows = [r for r in rows if r[3] & FLAG_AI_KEYWORD]
    level_counts = Counter(levels[r[1]] for r in ai_rows)
    for row in ai["seniority"]:
        expect(f"AI seniority {row['level']}", level_counts.get(row["level"], 0), row["count"])

    n_general = sum(1 for r in ai_rows if r[4] == 0)
    expect("title_type general", n_general, ai["title_type"]["general"]["count"])
    expect("title_type specialized", len(ai_rows) - n_general, ai["title_type"]["specialized"]["count"])

    months = Counter(f"{r[0] // 10000:04d}-{r[0] // 100 % 100:02d}" for r in rows if r[0] is not None)
    monthly = {m: c for m, c in months.items() if c >= production.MIN_POSTINGS_PER_MONTH}
    expect("AI monthly postings", monthly, {row["month"]: row["postings"] for row in ai["monthly"]})
    expect("production monthly postings", monthly, {row["month"]: row["postings"] for row in prod["monthly"]})

    return problems


# ---------------------------------------------------------------------------

def write_json(path, data, indent=None):
    with path.open("w", encoding="utf-8") as f:
        if indent:
            json.dump(data, f, indent=indent, ensure_ascii=False)
        else:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))


def compute_files():
    """The three files' contents from the current data: (report, stats, posting_list)."""
    data = fetch_job_data()
    raw_jobs = data["jobs"]
    df = clean_data(process_jobs(raw_jobs))

    skill_counts, per_job_skills = extract_skills_per_job(df['description'].tolist(), keyword_groups,
                                                       df['company_name'].tolist())
    ai_jobs_df = build_ai_jobs_df(df, per_job_skills, set(keyword_categories.get(AI_CATEGORY, [])))
    prod_df = production.build_production_jobs_df(df, per_job_skills)

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "source": build_source(df, len(raw_jobs), data.get("search_metadata", {})),
        "ai": build_ai(df, skill_counts, ai_jobs_df),
        "production": build_production(prod_df),
        "method": build_method(),
    }
    skills = stats_skills(skill_counts)
    stats = build_stats(df, per_job_skills, ai_jobs_df, prod_df, skills, generated_at)
    posting_list = build_list(df, generated_at)
    return report, stats, posting_list


def load_previous_report(path=None):
    """
    The last published report.json, or None on the first run. Read from
    `path` when given, else from the Hugging Face dataset. A 404 means nothing
    has been published yet; any other failure stops the run, because seeding
    again would reset every chapter's baseline.
    """
    if path is not None:
        try:
            with Path(path).open(encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"Could not read the previous report {path}: {exc}")
    try:
        with urllib.request.urlopen(PREVIOUS_REPORT_URL, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise SystemExit(f"Could not fetch the previous report ({PREVIOUS_REPORT_URL}): HTTP {exc.code}")
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise SystemExit(f"Could not fetch the previous report ({PREVIOUS_REPORT_URL}): {exc}")


def build(out_dir, check=True, *, story_dry_run=False, story_force=None, previous_report=None, client=None):
    """
    Build and write the three files; returns (report, paths, story_log). With
    story_dry_run nothing is written and paths is empty. Every failure, the
    story's included, raises SystemExit before the first file is written.
    """
    report, stats, posting_list = compute_files()

    if check:
        problems = check_stats(report, stats)
        if problems:
            raise SystemExit(
                "Self-check failed: postings_stats.json does not rebuild report.json.\n  "
                + "\n  ".join(problems)
            )
        print("Self-check passed: the stats rows rebuild report.json's headline figures")

    previous = load_previous_report(previous_report)
    previous_story = previous.get("story") if isinstance(previous, dict) else None
    try:
        story, story_log = update_story(report, previous_story, dry_run=story_dry_run, force=story_force,
                                        client=client)
    except StoryError as exc:
        raise SystemExit(f"Story update failed: {exc}")
    report["story"] = story
    if story_dry_run:
        return report, [], story_log

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / "report.json", out_dir / "postings_stats.json", out_dir / "postings_list.json"]
    write_json(paths[0], report, indent=2)
    write_json(paths[1], stats)
    write_json(paths[2], posting_list)
    return report, paths, story_log


def upload(paths, message):
    """Publish the files to the root of the Hugging Face dataset repo in one commit."""
    from huggingface_hub import CommitOperationAdd, HfApi

    token = os.getenv("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN is not set")
    ops = [CommitOperationAdd(path_in_repo=p.name, path_or_fileobj=str(p)) for p in paths]
    HfApi(token=token).create_commit(HF_REPO_ID, repo_type="dataset", operations=ops, commit_message=message)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default="output/report",
                        help="Folder for report.json, postings_stats.json and postings_list.json")
    parser.add_argument("--upload", action="store_true", help="Publish the three files to the Hugging Face dataset repo")
    parser.add_argument("--no-check", action="store_true",
                        help="Skip the self-check that the stats rows rebuild report.json")
    parser.add_argument("--story-dry-run", action="store_true",
                        help="Show which chapters would go to the model and why; no model calls, no files written")
    parser.add_argument("--story-force", choices=CHAPTER_IDS, metavar="CHAPTER_ID",
                        help="Send this one chapter to the model even if no line was crossed (one paid call, for testing)")
    parser.add_argument("--previous-report", metavar="PATH",
                        help="Read the previous report.json from this file instead of Hugging Face")
    args = parser.parse_args()
    if args.story_dry_run and args.upload:
        parser.error("--story-dry-run writes nothing, so it cannot be combined with --upload")

    report, paths, story_log = build(Path(args.out), check=not args.no_check, story_dry_run=args.story_dry_run,
                                     story_force=args.story_force, previous_report=args.previous_report)
    src, ai, prod = report["source"], report["ai"], report["production"]
    print(f"Postings: {src['postings']:,} (raw {src['raw_postings']:,})")
    print(f"AI keyword: {ai['with_ai_keyword']['share']:.1%}, AI skill: {ai['with_ai_skill']['share']:.1%}")
    print(f"Requires production skills: {prod['requires']['share']:.1%}")
    for p in paths:
        print(f"Wrote {p} ({p.stat().st_size / 1024:,.0f} KB)")
    if args.story_dry_run:
        print("Story dry run: no model calls, no files written")
    print(format_table(story_log, signals=args.story_dry_run))

    if args.upload:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        upload(paths, f"Weekly report {stamp}: {src['postings']} postings")
        print(f"Published to https://huggingface.co/datasets/{HF_REPO_ID}")
