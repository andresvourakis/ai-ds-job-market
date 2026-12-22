"""
Skill keywords and categories for job market analysis.
Uses lemmatization for robust keyword matching.
"""
import re
from collections import Counter
import nltk
nltk.download('wordnet', quiet=True)
from nltk.stem import WordNetLemmatizer

# Initialize the WordNet lemmatizer
lemmatizer = WordNetLemmatizer()

# ============================================================================
# KEYWORD_GROUPS: Aggregated skill counting
# ============================================================================
# Design rationale: Group related skills together to avoid fragmentation in top skills.
# Example: ('SQL', 'SQL Server', 'PostgreSQL', 'MySQL') → all count as "SQL"
# Why? We want "SQL skills mentioned in 300 jobs", not split across 4 entries.
#
# Structure: List of tuples (first item = canonical name, rest = variations)
# When adding: Group semantically similar skills that represent the same core competency
# ============================================================================
keyword_groups = [
    ('Machine Learning', 'ML'), ('Python', 'Python3'), ('R',), ('RStudio',), ('SQL', 'SQL Server', 'PostgreSQL', 'MySQL'),
    ('NoSQL',), ('BigQuery', 'Google BigQuery'), ('GCP', 'Google Cloud Platform', 'Google Cloud'),
    ('AWS', 'Amazon Web Services'), ('ETL', 'ELT'), ('Tableau', 'Tableau Desktop', 'Tableau Server'), ('PowerBI', 'Power BI'),
    ('Looker',), ('Looker Studio',), ('Google Sheets', 'Google Spreadsheets'), ('Excel', 'Microsoft Excel', 'Excel VBA', 'Spreadsheets'),
    ('Omni',), ('Steep',), ('LightDash',), ('Evidence',), ('Hex',), ('Mode',), ('Preset',), ('Metabase',), ('ThoughtSpot',),
    ('Databricks',), ('Spark', 'Apache Spark', 'PySpark'), ('Pytorch',), ('Tensorflow',),
    ('A/B Testing', 'experiments', 'Experimental Design', 'A/B Test', 'A/B'), ('Statistical Models',), ('ggplot', 'ggplot2'), ('matplotlib',),
    ('Pandas',), ('Seaborn',), ('GenAI', 'Generative AI'), ('ChatGPT', 'Chat GPT'), ('Deep Learning', 'DL'),
    ('NLP', 'Natural Language Processing'), ('AI', 'Artificial Intelligence'), ('LLMs', 'Large Language Models'), ('sLMs', 'Small Language Models'),
    ('Java',), ('Scala',), ('Julia',), ('C++',), ('C#',), ('MATLAB',), ('SAS',), ('TypeScript',), ('Keras',), ('Scikit-learn',),
    ('XGBoost',), ('LightGBM',), ('H2O.ai',), ('CatBoost',), ('Hadoop',), ('Hive',), ('Kafka',), ('Flink',), ('Storm',), ('Presto',),
    ('HBase',), ('Cassandra',), ('MongoDB',), ('Redis',), ('Azure', 'Azure Data Lake'), ('Azure Machine Learning', 'Azure ML'), ('Amazon S3',),
    ('Amazon Redshift',), ('Google Cloud AI Platform',), ('IBM Watson',), ('D3.js',), ('Plotly',), ('QlikView',), ('Vertex AI',),
    ('MicroStrategy',), ('Snowflake',), ('Teradata',), ('Alteryx',), ('KNIME',), ('Docker',), ('Kubernetes', 'K8s'),
    ('Jenkins',), ('Git', 'GitHub', 'Bitbucket'), ('Airflow',), ('Luigi',), ('MLflow',), ('TensorBoard',),
    ('Jupyter Notebook',), ('Zeppelin Notebooks',), ('Anaconda', 'Conda'), ('Supervised Learning',), ('Unsupervised Learning',),
    ('Reinforcement Learning',), ('Feature Engineering',),
    ('Model Deployment', 'Deploying Models', 'Deploy Models', 'Deploying Machine Learning Models', 'Deploy Machine Learning Models',
     'Deploying ML Models', 'Deploy ML Models', 'Models into Production', 'Models in Production', 'Productionize', 'Productionalize'),
    ('Model Monitoring', 'Monitoring Models', 'Monitor Models', 'Model Performance Monitoring'),
    ('Transfer Learning',),
    ('Evaluation', 'Model Evaluation'), ('RAG', 'Retrieval Augmented Generation', 'Retrieval-Augmented Generation'),
    ('Vector Database', 'Vector DB', 'Embeddings Database'), ('Embeddings', 'Embedding Models'),
    ('Prompt Engineering',), ('Fine-tuning', 'Model Fine-tuning'),
    ('RLHF', 'Reinforcement Learning from Human Feedback'), ('DPO', 'Direct Preference Optimization'), ('Guardrails', 'AI Guardrails', 'LLM Guardrails'),
    ('LLM Observability', 'AI Observability'), ('Tracing', 'LLM Tracing'),
    ('AI Agents', 'LLM Agents', 'Agentic AI'), ('Orchestration', 'LLM Orchestration'),
    ('LangChain',), ('LlamaIndex', 'Llama Index'), ('Pinecone',), ('Weaviate',), ('Chroma', 'ChromaDB'),
    ('vLLM',), ('Hugging Face', 'HuggingFace'), ('OpenAI', 'Open AI', 'OpenAI API'), ('Anthropic',),
    ('Semantic Search',), ('Context Window',), ('Token Optimization',), ('Hallucination Detection',),
    ('Inference Optimization',), ('Model Quantization',), ('LoRA', 'Low-Rank Adaptation'),
    ('Semantic Layer', 'Semantic Model', 'Semantic Modeling', 'Semantic Layer Model'),
    ('Agentic Analytics', 'Agent-Based Analytics', 'Agent Based Analytics', 'Agent-driven Analytics', 'Agent Driven Analytics'),
    ('Ontology', 'Ontologies'),
    ('Context Engineering', 'Context Design', 'Context Management', 'Prompt Context Engineering'),
    ('AI Workflow', 'AI Workflows', 'LLM Workflow', 'LLM Workflows', 'GenAI Workflow', 'GenAI Workflows'),
    ('Claude Code',),
    ('Codex', 'OpenAI Codex'),
    ('MCP', 'Model Context Protocol'), ('A2A', 'Agent to Agent'), ('LangGraph',), ('ADK', 'Agent Development Kit', 'Google ADK'),
    ('Agents SDK', 'OpenAI Agents SDK'), ('AutoML', ), ('Foundation Models',),

    # --- AI providers, models, coding tools and frameworks (added 2026-12-22) -
    # Spellings read from real postings (docs/ai_keyword_audit.md). Matching
    # ignores capitals, so never list a variation that differs only by case.
    # A bare "Copilot" or "Foundry" names several products, so neither is listed.
    # "Bedrock" is listed bare but counts only under CONTEXT_RULES; a posting
    # from the tool's own maker does not count (OWN_COMPANY_RULES).
    ('Azure OpenAI', 'Azure Open AI', 'Azure OpenAI Service'),
    ('Amazon Bedrock', 'AWS Bedrock', 'Bedrock'),
    ('GPT', 'GPTs', 'GPT-3', 'GPT-3.5', 'GPT-4', 'GPT-4o', 'GPT-5'),
    ('Claude',), ('Gemini', 'Google Gemini'),
    ('Llama', 'Llama 2', 'Llama2', 'Llama 3', 'Llama3', 'Meta Llama'),
    ('Mistral', 'Mistral AI'),
    ('GitHub Copilot', 'GitHub Co-pilot'), ('Cursor', 'Cursor AI'),
    ('CrewAI', 'Crew AI'), ('AutoGen', 'Auto Gen'), ('Semantic Kernel',),
    ('LangSmith',), ('Langfuse',), ('Ragas',), ('DeepEval', 'Deep Eval'),
    ('DSPy',),
    ('Neo4j',), ('Palantir Foundry', "Palantir's Foundry", 'Palantir'),

    # --- Production / MLOps skills (ML in Production page) -----------------
    # Practices describe the work (deploying, monitoring, CI/CD); tools name
    # the stack. lib/production.py decides which is which and which count
    # toward the "requires production skills" headline. Phrases are spelled
    # the way postings write them; plurals are handled by lemmatization.
    ('MLOps', 'ML Ops', 'Machine Learning Operations'),
    ('Model Serving', 'Real-time Inference', 'Batch Inference'),
    ('Production-Ready',),
    ('Containerization', 'Containerized', 'Containerize'), ('Infrastructure as Code',),
    ('CI/CD', 'Continuous Integration', 'Continuous Deployment', 'Continuous Delivery'),
    ('Experiment Tracking',), ('Model Registry', 'Model Versioning'),
    ('ML Pipelines', 'Machine Learning Pipelines', 'Training Pipelines', 'End-to-end Machine Learning'),
    ('Drift Detection', 'Data Drift', 'Model Drift', 'Concept Drift'),
    ('Model Retraining', 'Retraining'),
    ('FastAPI',), ('Flask',), ('AWS Lambda',), ('Terraform',),
    ('GitHub Actions',), ('GitLab CI',),
    ('Weights & Biases', 'wandb'), ('DVC',),
    ('Kubeflow',), ('Dagster',), ('Prefect',), ('Metaflow',),
    ('Arize',),
    ('SageMaker', 'Amazon SageMaker'),
]

# ============================================================================
# KEYWORD_CATEGORIES: Granular skill organization
# ============================================================================
# Design rationale: Show specific skills within categories for detailed breakdown.
# Example: "Data Storage and Databases": ['SQL Server', 'PostgreSQL', 'MySQL']
# Why separate here? In categories, we want granularity to see which specific tools appear.
#
# Key difference from keyword_groups:
# - keyword_groups: Aggregate for counting (SQL + PostgreSQL + MySQL = "SQL")
# - keyword_categories: Separate for categorization (show each database system)
#
# When adding: Use canonical name from keyword_groups, place in appropriate category
# ============================================================================
keyword_categories = {
    "Programming Languages": [
        'Python', 'R', 'SQL',
        'Java', 'Scala', 'Julia', 'C++', 'C#', 'MATLAB', 'SAS', 'TypeScript'
    ],
    "Data Storage and Databases": [
        'SQL Server', 'PostgreSQL', 'MySQL', 'NoSQL', 'BigQuery',
        'Amazon S3', 'Amazon Redshift', 'Snowflake', 'Teradata',
        'HBase', 'Cassandra', 'MongoDB', 'Redis', 'Azure Data Lake'
    ],
    "Data Processing and ETL": [
        'ETL', 'Databricks', 'Spark',
        'Hadoop', 'Kafka', 'Airflow', 'Luigi', 'Alteryx', 'KNIME',
        'Hive', 'Flink', 'Storm', 'Presto'
    ],
    "Data Visualization": [
        'Tableau', 'PowerBI',
        'Looker', 'Looker Studio', 'Google Sheets',
        'Excel', 'D3.js',
        'Plotly', 'ggplot', 'matplotlib', 'Seaborn', 'QlikView',
        'MicroStrategy', 'Omni', 'Steep', 'LightDash', 'Evidence',
        'Hex', 'Mode', 'Preset', 'Metabase', 'ThoughtSpot'
    ],
    "ML/DL Frameworks and Libraries": [
        'TensorFlow', 'Pytorch', 'Keras', 'Scikit-learn', 'XGBoost',
        'LightGBM', 'H2O.ai', 'CatBoost', 'Spark MLlib'
    ],
    "Cloud Platforms": [
        'GCP', 'AWS',
        'Azure', 'Google Cloud AI Platform', 'IBM Watson', 'Azure Machine Learning'
    ],
    "Development Tools": [
        'RStudio', 'Jupyter Notebook', 'Zeppelin Notebooks', 'Anaconda',
        'Visual Studio Code', 'Git', 'Bitbucket', 'GitLab'
    ],
    "DevOps and MLOps": [
        'Docker', 'Kubernetes', 'Jenkins', 'MLflow', 'TensorBoard',
        'Model Deployment', 'Model Monitoring'
    ],
    "Core Data Science Skills": [
        'Machine Learning', 'Deep Learning', 'A/B test',
        'Statistical Models',
        'Supervised Learning', 'Unsupervised Learning', 'Reinforcement Learning',
        'Feature Engineering', 'Transfer Learning'
    ],
    "Artificial Intelligence": [
        'GenAI', 'ChatGPT', 'AI', 'LLMs', 'sLMs',
        'NLP', 'RAG', 'Vector Database', 'Embeddings',
        'Prompt Engineering', 'Fine-tuning', 'RLHF', 'DPO', 'LLM Alignment',
        'Semantic Layer', 'Agentic Analytics', 'Ontology',
        'Context Engineering', 'AI Workflow', 'Claude Code', 'Codex',
        'Guardrails', 'LLM Observability', 'Tracing', 'AI Agents', 'Orchestration',
        'LangChain', 'LlamaIndex', 'Pinecone', 'Weaviate', 'Chroma',
        'vLLM', 'Hugging Face', 'OpenAI', 'Anthropic', 'Semantic Search',
        'Context Window', 'Token Optimization', 'Hallucination Detection',
        'Inference Optimization', 'Model Quantization', 'LoRA', 'MCP', 'A2A',
        'LangGraph', 'ADK', 'Agents SDK', 'AutoML', 'Foundation Models',
        'Azure OpenAI', 'Amazon Bedrock', 'GPT', 'Claude', 'Gemini', 'Llama',
        'Mistral', 'GitHub Copilot', 'Cursor', 'CrewAI', 'AutoGen',
        'Semantic Kernel', 'LangSmith', 'Langfuse', 'Ragas', 'DeepEval', 'DSPy'
    ]
}

def clean_data(jobs_df):
    """
    Clean and filter job data.
    Adjusted for current project's data structure (job_id, posted_at fields).
    """
    # Create a composite key for semantic deduplication
    # Uses title + company + first half of description to catch true duplicates
    # even if job_id differs (e.g., reposts, relists)
    jobs_df['description_prefix'] = jobs_df['description'].fillna('').apply(
        lambda x: x[:len(x)//2] if x else ''
    )

    # Remove duplicate rows based on title + company + description prefix
    jobs_df = jobs_df.drop_duplicates(subset=['title', 'company_name', 'description_prefix'])

    # Drop the temporary column
    jobs_df = jobs_df.drop(columns=['description_prefix'])

    return jobs_df

def _build_skill_regex(keyword_groups):
    """
    Pre-compile a single regex and lookup table for all skill matching.
    Includes both original and lemmatized forms for each keyword variation.

    Returns:
        (compiled_regex, form_to_canonical) where form_to_canonical maps
        each lowercased matched form to its canonical skill name.
    """
    form_to_canonical = {}
    all_forms = []

    for group in keyword_groups:
        canonical_name = group[0]
        # Skip single-letter skills to avoid false matches (R has its own
        # pattern, R_PATTERN below)
        if len(canonical_name) <= 1:
            continue

        for keyword in group:
            # Descriptions get hyphens/slashes replaced with spaces before matching
            # (see extract_skills_per_job), so keyword forms need the same treatment
            # or "CI/CD" and "Fine-tuning" would never match anything.
            lower = re.sub(r'[-/]', ' ', keyword.lower())
            lemmatized = ' '.join([lemmatizer.lemmatize(w) for w in lower.split()])
            for form in (lower, lemmatized):
                if form not in form_to_canonical:
                    form_to_canonical[form] = canonical_name
                    all_forms.append(form)

    # Sort longest first so regex matches longer variants before shorter ones
    all_forms.sort(key=len, reverse=True)
    pattern = re.compile(
        r'\b(?:' + '|'.join(re.escape(f) for f in all_forms) + r')\b',
        re.IGNORECASE
    )
    return pattern, form_to_canonical

# Pre-compile at module load (runs once)
_skill_regex, _form_to_canonical = _build_skill_regex(keyword_groups)

# ============================================================================
# CONTEXT_RULES: ambiguous bare words that only count next to an AI term
# ============================================================================
# Some AI keywords are ordinary words when they stand alone. A precision audit
# (docs/ai_keyword_audit.md, 2026-10-20) found bare "orchestration" was about
# AI only 10 of 20 times (the rest: Airflow / Kubernetes orchestration),
# "tracing" 12 of 20 (data lineage, blockchain, SRE tracing) and "guardrails"
# 16 of 20 (experiment and compliance guardrails). Every correct match had an
# unambiguous AI term nearby, so a bare form only counts when one appears
# within CONTEXT_WINDOW characters. Qualified forms ("LLM Orchestration",
# "AI Guardrails", "LLM Tracing") are separate, longer variants and always count.
#
# AI_SUPPORT_TERMS is deliberately strict: "tool", "prompt", "model" or a bare
# "AI" are not enough ("AI/ML pipeline orchestration" is still a data pipeline).
# Keys are matched forms (lowercased, hyphens/slashes as spaces), including the
# lemmatized form, since either can be what the regex returns.
AI_SUPPORT_TERMS = re.compile(
    r'\b(?:llms?|large language models?|agents?|agentic|gen ai|genai|generative ai'
    r'|foundation models?|rag|langchain|langgraph|langfuse|langsmith|llmops)\b',
    re.IGNORECASE,
)
# Guardrails and tracing also count next to a bare "AI" and a few safety and
# observability terms: the audit of dropped matches found real AI guardrails
# phrased as "AI driven products ... safety guardrails", "hallucinations ...
# guardrails", "Anthropic, Azure OpenAI ... guardrails" and "AI observability
# ... tracing", while the false positives (experiment guardrail metrics, data
# lineage, blockchain tracing) had none of these nearby. Orchestration keeps
# the strict list: "AI/ML pipeline orchestration" is still Airflow.
AI_SAFETY_TERMS = re.compile(
    AI_SUPPORT_TERMS.pattern
    + r'|\b(?:ai|artificial intelligence|responsible ai|rai|hallucinations?|openai|anthropic|claude|gpt|jailbreaks?)\b',
    re.IGNORECASE,
)
# Bare "bedrock" is also an ordinary word ("the bedrock of our product"), so it
# counts only near an AI or AWS term; "Amazon Bedrock" and "AWS Bedrock" always
# count (audit 2026-12-22).
BEDROCK_SUPPORT_TERMS = re.compile(
    AI_SUPPORT_TERMS.pattern
    + r'|\b(?:aws|amazon|sagemaker|vertex ai|hugging face|huggingface|ragas|deepeval)\b',
    re.IGNORECASE,
)
CONTEXT_WINDOW = 100
CONTEXT_RULES = {
    'orchestration': AI_SUPPORT_TERMS,
    'guardrails': AI_SAFETY_TERMS,
    'guardrail': AI_SAFETY_TERMS,
    'tracing': AI_SAFETY_TERMS,
    'bedrock': BEDROCK_SUPPORT_TERMS,
}

# R is one letter, so the shared regex skips it (it would match by accident).
# It counts as a capital R standing alone (not R&D, R-squared, R_US, R.E.D. or
# part of a word) with a language or statistics word within R_CONTEXT_WINDOW
# characters, or right after a lead-in phrase (R_LEAD_IN). Approved by Andres
# and audited on 2026-12-22.
R_PATTERN = re.compile(r"(?<![\w&.'-])R(?![\w&'-]|\.\w|\s+&)")
R_CONTEXT_TERMS = re.compile(
    r'\b(?:python|sql|sas|scala|java|julia|matlab|stata|spss|tidyverse|shiny|rstudio'
    r'|pandas|pyspark|spark|ggplot2?|dplyr|programming|scripting|coding|languages?'
    r'|packages?|statistical|mathematical software)\b',
    re.IGNORECASE,
)
R_CONTEXT_WINDOW = 45
# A lead-in phrase right before the R ("experience with R") also counts, with
# no context word needed.
R_LEAD_IN = re.compile(
    r'\b(?:knowledge of|experience (?:in|with|using)|proficiency (?:in|with)|proficient in|using)\s+$',
    re.IGNORECASE,
)

# A posting from the company that makes a tool is not asking for that tool as a
# skill: it is the employer. Skill -> words in the employer's name (whole words,
# any case). One line per tool; decided by Andres on 2026-12-22.
OWN_COMPANY_RULES = {
    'OpenAI': ('openai',),
    'Anthropic': ('anthropic',),
    'Gemini': ('google', 'alphabet', 'deepmind', 'gemini'),
    'GitHub Copilot': ('github', 'microsoft'),
    'Cursor': ('cursor', 'anysphere'),
    'Palantir Foundry': ('palantir',),
}
_OWN_COMPANY_PATTERNS = {
    skill: re.compile(r'\b(?:' + '|'.join(re.escape(w) for w in words) + r')\b', re.IGNORECASE)
    for skill, words in OWN_COMPANY_RULES.items()
}


def is_own_company(skill, company):
    """True if the employer is the maker of this skill's tool (OWN_COMPANY_RULES)."""
    pattern = _OWN_COMPANY_PATTERNS.get(skill)
    return bool(pattern and isinstance(company, str) and pattern.search(company))


def iter_skill_matches(desc, company=None):
    """
    Yield every keyword match in a description as
    (canonical_name, matched_form, start, end, counted).

    counted is False when the match is an ambiguous bare form (CONTEXT_RULES)
    with no supporting AI term within CONTEXT_WINDOW characters, an R without a
    language word nearby (R_PATTERN), or a tool named by its own maker's posting
    (OWN_COMPANY_RULES, when company is given). Offsets refer to the normalized
    text (hyphens and slashes replaced by spaces), which has the same length as
    the original description.
    """
    if not desc:
        return
    # Replace hyphens/slashes with spaces so "AI-powered" and "AI/ML" match
    normalized = re.sub(r'[-/]', ' ', desc)
    for m in _skill_regex.finditer(normalized):
        form = m.group(0).lower()
        canonical = _form_to_canonical[form]
        counted = True
        support = CONTEXT_RULES.get(form)
        if support is not None:
            window = normalized[max(0, m.start() - CONTEXT_WINDOW):m.end() + CONTEXT_WINDOW]
            counted = bool(support.search(window))
        if is_own_company(canonical, company):
            counted = False
        yield canonical, form, m.start(), m.end(), counted
    # R reads the raw text: hyphens matter here ("R-squared").
    for m in R_PATTERN.finditer(desc):
        window = desc[max(0, m.start() - R_CONTEXT_WINDOW):m.end() + R_CONTEXT_WINDOW]
        lead_in = desc[max(0, m.start() - R_CONTEXT_WINDOW):m.start()]
        counted = bool(R_CONTEXT_TERMS.search(window) or R_LEAD_IN.search(lead_in))
        yield 'R', 'R', m.start(), m.end(), counted


def extract_skills_per_job(descriptions, keyword_groups, companies=None):
    """
    Extract skills from job descriptions using a single pre-compiled regex
    (see iter_skill_matches for the context, R and own-company rules).
    Returns both per-job skill sets and aggregate counts in a single pass.

    Args:
        descriptions: List of job description strings
        keyword_groups: List of tuples containing keyword variations
        companies: Optional list of employer names, one per description, for
            OWN_COMPANY_RULES. Every page passes it so all apply the rule.

    Returns:
        (skill_counts, per_job_skills) where:
        - skill_counts: Counter with aggregate skill frequencies
        - per_job_skills: List of sets, one per description, with canonical skill names
    """
    skill_counts = Counter()
    per_job_skills = []
    if companies is None:
        companies = [None] * len(descriptions)

    for desc, company in zip(descriptions, companies):
        if not desc or desc == '':
            per_job_skills.append(set())
            continue

        found_skills = {canonical for canonical, _, _, _, counted in iter_skill_matches(desc, company) if counted}

        per_job_skills.append(found_skills)
        for skill in found_skills:
            skill_counts[skill] += 1

    return skill_counts, per_job_skills
