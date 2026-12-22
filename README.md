# AI in the Data Science Job Market

<a href="https://ai-in-ds.streamlit.app/" target="_blank"><img src="https://static.streamlit.io/badges/streamlit_badge_black_white.svg" alt="Open in Streamlit"></a>
<a href="https://futureproofds.com" target="_blank"><img src="https://img.shields.io/badge/Future_Proof_DS-website-blue" alt="Future Proof DS"></a>
<a href="https://huggingface.co/datasets/futureproofds/ai-ds-job-market" target="_blank"><img src="https://img.shields.io/badge/🤗%20Dataset-Hugging%20Face-yellow" alt="Dataset on Hugging Face"></a>

**The live report, updated every week:** [futureproofds.com/job-market](https://futureproofds.com/job-market)

What skills do Data Scientists actually need right now? This dashboard answers that by extracting and categorizing skills from thousands of real job postings, with a focus on how AI is reshaping the role.

![Dashboard Preview](assets/dashboard_preview.png)

## What You'll Find

- **Top skills employers are hiring for**: ranked by frequency across all postings
- **Skills by category**: Programming, Cloud, ML/DL, AI/GenAI, and more
- **AI disruption analysis**: what % of DS roles now require AI skills, which seniority levels are most affected, and the salary premium for AI-skilled candidates
- **Interactive job explorer**: browse individual postings with matched skills highlighted

## Getting Started

### Prerequisites

- Python 3.10+
- [Poetry](https://python-poetry.org/docs/#installation)

### Installation

```bash
git clone https://github.com/andresvourakis/ai-ds-job-market.git
cd ai-ds-job-market
make install
```

### Pages

- **AI in Data Science**: how AI skills show up in Data Scientist postings.
- **ML in Production**: how often postings require production skills (deploying, serving, monitoring, CI/CD) and which cloud platforms companies ask for. Keyword decisions are documented in `docs/production_keyword_audit.md`.

### Running the Dashboard

```bash
make run
```

Opens at `http://localhost:8501`.

### Exporting the report

```bash
poetry run python export_report.py
```

Writes three files to `output/report/`, using the same pipeline as the dashboard:

- `report.json`: every number both pages show, plus the keyword lists and rules.
- `postings_stats.json`: one compact row per posting with no text about it (date, level, skill ids, flags, title type, salary), so the site can filter and recount every chart.
- `postings_list.json`: title, company, location and link per posting, in the same order, for the site's explorer. No descriptions.

Before writing, a self-check recounts the report's headline figures from the stats rows and stops the run if any differ (`--no-check` skips it). A weekly workflow (`.github/workflows/weekly_report.yml`) runs the export every Monday after the scrape and publishes the three files to the Hugging Face dataset, where the job market pages on futureproofds.com read them.

### How the chapter headings are decided

The job market pages tell the report as a story in 11 chapters, each with a heading and one takeaway sentence. The numbers refresh every week, so a heading could stop being true. `report.json` carries the current text under `story`, and the `story/` package keeps it in step with the data.

Each chapter's text is stored with the numbers it was written for. Every week, code compares today's numbers with those, not with last week's, so a slow drift is caught too. If no line below is crossed, the text stays exactly as it is and no model is called. That is the normal week. If a line is crossed, that one chapter goes to an AI model (Claude, through the Anthropic API) with its current text, the old and new numbers, the reason, and three examples. The model may keep the text, change a word or two, or rewrite it, and is told to change as little as possible.

"Points" means percentage points. A rewrite is considered when:

| Chapter | Line |
| --- | --- |
| AI mentions | The share mentioning AI, or the share naming a specific AI skill, moves 5 points, or crosses half while moving at least 2 points |
| The skills | The three most named AI skills change or reorder, or Python, machine learning and SQL stop being the top three overall |
| Job titles | The share of AI postings with an ordinary title moves 7 points, or crosses half while moving at least 2 points |
| Level | The two largest levels change, or their combined share moves 7 points |
| Depth | The share listing one or two AI terms moves 7 points, or crosses half while moving at least 2 points, or the share listing six or more moves 5 points |
| Pay | The average pay difference moves 5 points or changes direction |
| Production | The share asking for production work moves 5 points, or crosses half while moving at least 2 points |
| Work vs tool | The number of areas where a tool is named more than the work changes, or the deployment gap moves 7 points |
| Cloud | The most named cloud changes, or its lead over the most named other tool moves 7 points or disappears |
| Production level | The level with the highest share changes, or the gap between interns and seniors moves 7 points |
| Over time | The trend over the last six full months changes class (rising, steady or falling, more than 1 point a month either way) and the slope moves at least 0.3 points a month |

"Moves N points" means N points or more away from the number the text was written for. The extra 2 points on crossing half, and 0.3 points a month on the trend, stop a number that sits right at a line from sending the chapter to the model every week. The lines live in `story/chapters.py`; the starting text is `story/seed.json`, used for any chapter that has no published text yet and again whenever its text in `seed.json` is edited, so a hand edit there always reaches the page without a model call. Edited seed text is checked like a model's answer; if the numbers contradict it, the run stops instead of publishing it.

Every answer is checked in code before it can be published: plain words, no digits (the numbers live in the text below the heading), no dashes as punctuation, a heading of at most 70 characters and a takeaway of at most 160, at most two sentences each, none of a short list of hype words, and no claim the numbers contradict (for example, the trend text may not say "rising" while the trend is steady, and "most" needs a share of half or more). A refusal, a cut-off or malformed answer, an error, or a failed check counts as a failed attempt, and the chapter gets one more try with the problems listed.

It is all or nothing. If a chapter still has no valid text after two tries, the run stops before any file is written, so nothing is published that week and last week's pages stay up.

Each call has a hard output cap, a 60 second timeout and no automatic retries, and its token use is printed. To see what a run would do without calling anything or writing files:

```bash
poetry run python export_report.py --story-dry-run
poetry run python check_story.py   # the rules, checks and abort path, with no network or API calls
```

## Data

The dataset contains thousands of Data Science job postings collected via Google's Jobs API. Each posting includes title, company, location, full description, salary (when available), posting date, and schedule type.

The dataset is refreshed weekly by an automated scraper and published to Hugging Face:
[futureproofds/ai-ds-job-market](https://huggingface.co/datasets/futureproofds/ai-ds-job-market).
The dashboard downloads `jobs_merged.json.gz` from there at startup (cached for 6 hours), so
nothing needs to be committed to this repo when the data changes. To develop against a specific
file, drop it at `data/jobs_merged.json` and it takes precedence.

## How Skill Extraction Works

Job descriptions are matched against 186 curated keyword groups (323 phrasings in all) in `analyse_job_market.py`. Each group maps variations of a skill to a canonical name (e.g., "PostgreSQL", "psql" → "SQL"). Both original and NLTK-lemmatized forms are matched to handle plurals and word variations. A few ambiguous words ("orchestration", "guardrails", "tracing", "bedrock") only count when an AI term such as "LLM" or "agent" (for "bedrock", also an AWS term) appears next to them. A handful of one-off rules each live in one place in that file: R has its own pattern (a capital R next to a language or statistics word), and a posting from the company that makes a tool (OpenAI, Anthropic, Google for Gemini, GitHub and Microsoft for GitHub Copilot, Cursor, Palantir) does not count toward that tool. See `docs/ai_keyword_audit.md`.

Skills are organized into 10 categories:

| Category | Examples |
|---|---|
| Programming Languages | Python, R, SQL, Java, Scala |
| Data Storage & Databases | PostgreSQL, MongoDB, Snowflake, Redis |
| Data Processing & ETL | Spark, Kafka, Airflow, Databricks |
| Data Visualization | Tableau, Power BI, Looker, Plotly |
| ML/DL Frameworks | PyTorch, TensorFlow, Scikit-learn, XGBoost |
| Cloud Platforms | AWS, GCP, Azure |
| Development Tools | Git, Jupyter Notebook, Anaconda |
| DevOps & MLOps | Docker, Kubernetes, MLflow |
| Core Data Science | Machine Learning, A/B Testing, Feature Engineering |
| Artificial Intelligence | LLMs, GenAI, RAG, Prompt Engineering, LangChain |

The AI skills are also grouped into nine areas in `lib/ai.py` (Retrieval, Agents & Orchestration, Prompting & Context, Model Tuning & Serving, Quality & Safety, Data Modelling, Providers, Models, Coding Tools), each with its practices and tools kept apart, as `lib/production.py` does for production skills. Vertex AI, Neo4j and Palantir Foundry are shown in their area but do not count as AI skills. `check_keywords.py` checks that every list uses real keywords and that the areas match the Artificial Intelligence category.

## Tech Stack

- **[Streamlit](https://streamlit.io/)**: Dashboard framework
- **[Pandas](https://pandas.pydata.org/)**: Data manipulation
- **[Plotly](https://plotly.com/python/)**: Interactive charts
- **[NLTK](https://www.nltk.org/)**: Lemmatization for keyword matching

## License

MIT - see [LICENSE](LICENSE).
