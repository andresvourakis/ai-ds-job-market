# AI in the Data Science Job Market

<a href="https://ai-in-ds.streamlit.app/" target="_blank"><img src="https://static.streamlit.io/badges/streamlit_badge_black_white.svg" alt="Open in Streamlit"></a>
<a href="https://futureproofds.com" target="_blank"><img src="https://img.shields.io/badge/Future_Proof_DS-website-blue" alt="Future Proof DS"></a>
<a href="https://huggingface.co/datasets/futureproofds/ai-ds-job-market" target="_blank"><img src="https://img.shields.io/badge/🤗%20Dataset-Hugging%20Face-yellow" alt="Dataset on Hugging Face"></a>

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

## Data

The dataset contains thousands of Data Science job postings collected via Google's Jobs API. Each posting includes title, company, location, full description, salary (when available), posting date, and schedule type.

The dataset is refreshed weekly by an automated scraper and published to Hugging Face:
[futureproofds/ai-ds-job-market](https://huggingface.co/datasets/futureproofds/ai-ds-job-market).
The dashboard downloads `jobs_merged.json.gz` from there at startup (cached for 6 hours), so
nothing needs to be committed to this repo when the data changes. To develop against a specific
file, drop it at `data/jobs_merged.json` and it takes precedence.

## How Skill Extraction Works

Job descriptions are matched against 167 curated keyword groups (279 phrasings in all) in `analyse_job_market.py`. Each group maps variations of a skill to a canonical name (e.g., "PostgreSQL", "psql" → "SQL"). Both original and NLTK-lemmatized forms are matched to handle plurals and word variations. A few ambiguous words ("orchestration", "guardrails", "tracing") only count when an AI term such as "LLM" or "agent" appears next to them; see `docs/ai_keyword_audit.md`.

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

## Tech Stack

- **[Streamlit](https://streamlit.io/)**: Dashboard framework
- **[Pandas](https://pandas.pydata.org/)**: Data manipulation
- **[Plotly](https://plotly.com/python/)**: Interactive charts
- **[NLTK](https://www.nltk.org/)**: Lemmatization for keyword matching

## License

MIT - see [LICENSE](LICENSE).
