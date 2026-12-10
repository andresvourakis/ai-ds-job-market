"""
Export every number behind both dashboard pages as two small JSON files.

The job market page on futureproofds.com tells the same story as this
dashboard, but it cannot run Python, so it reads these files instead:

  - report.json: every headline, chart series, monthly trend and keyword list
    the page shows (schema_version 1; the contract lives in the site repo's
    plan for the job market page).
  - postings_slim.json: one short row per deduplicated posting (title,
    company, location, level, date, matched skills, link) for the page's
    explorer. No descriptions.

Every number comes from the same functions the dashboard calls (process_jobs
-> clean_data -> extract_skills_per_job, build_ai_jobs_df, lib/production.py,
lib/titles.py), over the full dataset with no date filter, so the page and the
dashboard cannot disagree. Shares are fractions from 0 to 1 rounded to four
decimals. The weekly workflow (.github/workflows/weekly_report.yml) runs this
after the Monday scrape and publishes both files next to the dataset on
Hugging Face. Nothing the Streamlit app reads is touched.

Usage:
    poetry run python export_report.py [--out output/report] [--upload]
"""

import argparse
import ast
import inspect
import json
import logging
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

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
from lib.data import build_ai_jobs_df, fetch_job_data, process_jobs  # noqa: E402
from lib.titles import (  # noqa: E402
    categorize_title_type,
    extract_ai_specialization,
    normalize_job_title,
)

SCHEMA_VERSION = 1
DATASET_URL = "https://huggingface.co/datasets/futureproofds/ai-ds-job-market"
REPO_URL = "https://github.com/andresvourakis/ai-ds-job-market"
HF_REPO_ID = os.getenv("HF_DATASET_REPO", "futureproofds/ai-ds-job-market")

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
        "context_rules": list(context.values()),
        "seniority_rules": _seniority_rules(),
    }


# ---------------------------------------------------------------------------
# Postings for the explorer
# ---------------------------------------------------------------------------

def posting_link(apply_options, share_link):
    for opt in apply_options or []:
        if isinstance(opt, dict) and opt.get("link"):
            return opt["link"]
    return share_link or None


def build_postings(df, per_job_skills, prod_df):
    ai_set = set(keyword_categories.get(AI_CATEGORY, []))
    rows = []
    for (idx, job), skills in zip(df.iterrows(), per_job_skills):
        date = job['posted_at_date']
        rows.append({
            "id": job['job_id'],
            "title": job['title'],
            "company": job['company_name'],
            "location": job['location'],
            "level": normalize_job_title(job['title'])[0],
            "date": date.strftime("%Y-%m-%d") if pd.notna(date) else None,
            "ai_skills": sorted(s for s in skills if s in ai_set),
            "production_skills": list(prod_df.at[idx, 'production_skills']),
            "link": posting_link(job['apply_options'], job['share_link']),
        })
    return rows


# ---------------------------------------------------------------------------

def build(out_dir):
    data = fetch_job_data()
    raw_jobs = data["jobs"]
    df = clean_data(process_jobs(raw_jobs))

    skill_counts, per_job_skills = extract_skills_per_job(df['description'].tolist(), keyword_groups)
    ai_jobs_df = build_ai_jobs_df(df, per_job_skills, set(keyword_categories.get(AI_CATEGORY, [])))
    prod_df = production.build_production_jobs_df(df, per_job_skills)

    report = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": build_source(df, len(raw_jobs), data.get("search_metadata", {})),
        "ai": build_ai(df, skill_counts, ai_jobs_df),
        "production": build_production(prod_df),
        "method": build_method(),
    }
    postings = build_postings(df, per_job_skills, prod_df)

    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "report.json"
    postings_path = out_dir / "postings_slim.json"
    with report_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    with postings_path.open("w", encoding="utf-8") as f:
        json.dump(postings, f, ensure_ascii=False, separators=(",", ":"))
    return report, report_path, postings_path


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
    parser.add_argument("--out", default="output/report", help="Folder for report.json and postings_slim.json")
    parser.add_argument("--upload", action="store_true", help="Publish both files to the Hugging Face dataset repo")
    args = parser.parse_args()

    report, report_path, postings_path = build(Path(args.out))
    src, ai, prod = report["source"], report["ai"], report["production"]
    print(f"Postings: {src['postings']:,} (raw {src['raw_postings']:,})")
    print(f"AI keyword: {ai['with_ai_keyword']['share']:.1%}, AI skill: {ai['with_ai_skill']['share']:.1%}")
    print(f"Requires production skills: {prod['requires']['share']:.1%}")
    for p in (report_path, postings_path):
        print(f"Wrote {p} ({p.stat().st_size / 1024:,.0f} KB)")

    if args.upload:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        upload([report_path, postings_path], f"Weekly report {stamp}: {src['postings']} postings")
        print(f"Published to https://huggingface.co/datasets/{HF_REPO_ID}")
