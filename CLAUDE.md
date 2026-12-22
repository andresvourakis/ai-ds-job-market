# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A two-page Streamlit dashboard built on Data Science job postings: how AI has disrupted the Data Science job market (skill extraction and categorization), and how often roles now require ML in Production skills (deployment, serving, monitoring, CI/CD, cloud platforms).

## Commands

```bash
make install   # Install dependencies (Poetry, Python ^3.10)
make run       # Run the dashboard
```

## Architecture

- **app.py** — Entrypoint. Registers the two pages with `st.navigation`; each page is a script in `views/`.
- **views/ai_in_data_science.py** — The AI page: skill frequency analysis (top 20 + AI skills), AI disruption analysis (seniority breakdown, salary comparison, skill combinations), interactive job explorer with skill highlighting, summary metrics.
- **views/ml_in_production.py** — The ML in Production page: how often Data Scientist postings require production skills (headline), practices vs named tools by area, top practices and tools, cloud platforms, seniority, monthly trend, and a job explorer limited to production jobs. Sections live in `sections/production_*.py`.
- **lib/data.py** — Shared, cached pipeline both pages start from (`load_dashboard_data`: load -> process -> dedupe; `extract_skills_cached`).
- **analyse_job_market.py** — Core business logic: skill extraction, data deduplication, keyword definitions.
- **lib/production.py** — Logic for the ML in Production page: production skill categories (practices vs tools), the "requires production skills" headline rule, and the calculations behind each chart. Scope rule: a skill belongs here if it would still matter when the model is XGBoost instead of an LLM; LLM-specific skills stay on the AI page.
- **production_report.py** — Prints every number behind the ML in Production page without Streamlit (same pipeline as the dashboard). **audit_production_keywords.py** shows real matched snippets per production keyword so precision can be judged by a human; decisions are recorded in `docs/production_keyword_audit.md`.
- **Data**: `lib/data.py` downloads `jobs_merged.json.gz` (~9.3k raw jobs, ~6k after dedup; title, company, location, description, metadata) from the Hugging Face dataset repo `futureproofds/ai-ds-job-market`, cached with a 6-hour TTL. A local `data/jobs_merged.json` (gitignored) takes precedence for development. The dataset is produced weekly by a GitHub Actions workflow in the scraper repo (`../ds-google-job-search`, github.com/andresvourakis/ds-google-job-search); the data file is not committed to this repo.
- **.streamlit/config.toml** — Theme configuration (blue/gray color scheme).

## Key Concepts

- **Skill extraction** uses a single pre-compiled regex built from `keyword_groups` in `analyse_job_market.py`. Both original and NLTK-lemmatized forms are included in the pattern (e.g., "AI Agents" and "ai agent") so plural/variant matching works without runtime lemmatization. Hyphens and slashes are replaced with spaces in both descriptions and keyword forms before matching, so "CI/CD", "Fine-tuning" and "fine tuning" all match the same skill. The core function is `extract_skills_per_job()` which returns both aggregate counts and per-job skill sets in one pass.
- **Context rules**: a few ambiguous bare words ("orchestration", "guardrails", "tracing", "bedrock") only count when an unambiguous AI term (for "bedrock", also an AWS term) appears within 100 characters (`CONTEXT_RULES` and `iter_skill_matches()` in `analyse_job_market.py`). Every page goes through `extract_skills_per_job()`, so the rule applies everywhere. **audit_ai_keywords.py** shows matched (or, with `--rejected`, dropped) snippets per AI keyword; decisions are recorded in `docs/ai_keyword_audit.md`.
- **`keyword_groups`** maps skill variations to canonical names (e.g., "postgresql", "psql" → "SQL"). **`keyword_categories`** organizes skills into display categories for the UI. These two serve different purposes: groups aggregate for counting, categories separate for display. `keyword_categories["Artificial Intelligence"]` is the one list that decides what counts as an AI skill. The matcher ignores capitals and treats hyphens and slashes as spaces, so never list a variation that differs only by case.
- **One-off rules**, each one named constant in `analyse_job_market.py` with a short comment: `R_PATTERN` (R is one letter, so it counts only as a capital R next to a language or statistics word), `OWN_COMPANY_RULES` (a posting does not count its own employer's name as a skill, but a maker's products still count; every caller passes the company names to `extract_skills_per_job`), and the `bedrock` entry in `CONTEXT_RULES`.
- **lib/ai.py** groups the AI skills into areas with practices and tools kept apart (mirrors `PRODUCTION_CATEGORIES`), plus the general terms and the shown-only tools (Vertex AI, Neo4j, Palantir Foundry: shown in an area, never counted as AI skills). Display only; exported as `method.ai_areas`.
- **check_keywords.py** (repo root, plain Python, no data needed): fails when a list names something that is not a keyword, when the AI areas and the Artificial Intelligence list drift apart, on capitals-only variations, and when the example sentences for the one-off rules stop matching as audited. Run it after any keyword change.
- **Deduplication** in `clean_data()` matches on title + company + first half of description to identify semantic duplicates.

## The story package

`story/` keeps the chapter headings and takeaways of the job market pages on futureproofds.com true to the data. `export_report.py` calls it after the self-check and writes its result into `report.json` under `story`. Each week code compares each chapter's numbers with the numbers its text was written for; only when a line is crossed does that one chapter go to a model, which may keep, edit or rewrite the text. If any chapter has no valid text after two tries, the export stops before writing any file. The rule table is in the README, "How the chapter headings are decided".

- **story/chapters.py**: the eleven chapters, the numbers each heading depends on, the clear-change lines, the prompt examples and the direction checks.
- **story/rewrite.py**: the one model call per changed chapter and the checks its answer must pass.
- **story/seed.json**: the starting text per chapter. An edit here reaches the page without a model call, and is checked like a model's answer.
- **check_story.py** (repo root): plain Python checks of the rules, the answer checks and every path through `update_story`, including the abort path. The model is a stub.

Flags on `export_report.py`:

- `--story-dry-run`: show which chapters would go to the model and why; no model calls, no files written. Cannot be combined with `--upload`.
- `--story-force CHAPTER_ID`: send one chapter to the model even if no line was crossed. One paid call, for testing.
- `--previous-report PATH`: read the previous `report.json` from a file instead of Hugging Face.

Checks make no paid calls: `check_story.py` and `--story-dry-run` never touch the network or the Anthropic API. Only a real export with a crossed line, or `--story-force`, calls the model.

Cost guardrails in `story/rewrite.py`, kept for every paid call: a hard `max_tokens` (`MAX_TOKENS`), no SDK retries (the client in `story/__init__.py` is made with `max_retries=0` and a 60 second timeout), one usage line per call on stderr (tokens, elapsed, stop reason), and one explicit retry only. The weekly workflow needs the `ANTHROPIC_API_KEY` secret.
