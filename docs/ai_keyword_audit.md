# AI keyword audit

How the AI keywords on the AI in Data Science page were validated, and the one rule that came out of it.

**Re-run any check with:**

    poetry run python audit_ai_keywords.py "<canonical name>" --samples 20
    poetry run python audit_ai_keywords.py "<canonical name>" --rejected --samples 20   # what a context rule drops

**Method:**
- Read a random sample of real matched snippets for each keyword, taken from the deduplicated Data Scientist postings.
- Judge whether each match means what the keyword claims.
- Keep keywords at roughly 90% precision or better, the same bar as `production_keyword_audit.md`.

**Audit details:** run on 2026-10-20, on 7,756 deduplicated postings. 20 matches were sampled per keyword.

## Kept as is (precision at or above the bar)

- **100% precision:** LLMs, GenAI, NLP, RAG, AI Agents, Prompt Engineering, LangChain, LangGraph, Embeddings, Hugging Face, Foundation Models, Anthropic, MCP, Ontology, Claude Code, Semantic Search, Context Engineering, LlamaIndex, AI Workflow, Pinecone, ChatGPT, RLHF, Codex, A2A, LoRA, ADK, AutoML, Weaviate, Chroma, sLMs, Vector Database.
- **Anthropic:** almost all matches are the word "Claude". All 20 meant the model, and no person named Claude turned up.
- **Fine-tuning:** 17 of 19. Misses are "fine tuning parameters/prompts". Kept, but watch it.
- **Semantic Layer:** 14 of 19. "Semantic modeling" sometimes means knowledge graphs. It counts toward the AI headline, but it rarely is the only AI skill in a posting.

## Context rule: Orchestration, Guardrails, Tracing

Bare, these are ordinary words. Without a rule, their precision was:

| Word | Precision without a rule | What the misses were |
|---|---|---|
| orchestration | 10 of 20 | Airflow, dbt, Dagster and Kubernetes orchestration |
| tracing | 12 of 20 | Data lineage, blockchain forensics, SRE distributed tracing, "tracing its roots" |
| guardrails | 16 of 20 | Experiment guardrail metrics, compliance guardrails |

Every correct match had an unambiguous AI term nearby. So `CONTEXT_RULES` in `analyse_job_market.py` counts a bare form only when a support term appears within `CONTEXT_WINDOW` (100) characters.

**Support terms:**
- **orchestration:** `AI_SUPPORT_TERMS`, i.e. LLM, large language model, agent(s), agentic, GenAI / gen AI / generative AI, foundation model, RAG, LangChain, LangGraph, Langfuse, LangSmith, LLMOps.
  - Deliberately excluded: "tool", "prompt", "model" and a bare "AI". "AI/ML pipeline orchestration" is still Airflow.
- **guardrails, tracing:** `AI_SAFETY_TERMS`, which is the list above plus a bare "AI", artificial intelligence, responsible AI / RAI, hallucination(s), OpenAI, Anthropic, Claude, GPT, jailbreak(s).
  - The audit of dropped matches found real AI guardrails phrased as "AI driven products ... safety guardrails" and "Anthropic, Azure OpenAI ... guardrails". Experiment guardrails had none of these terms nearby.

Qualified variants ("LLM Orchestration", "AI Guardrails", "LLM Guardrails", "LLM Tracing") are longer forms and always count.

**Result after the rule** (both directions audited):

| Word | Postings counted | Kept matches about AI | Dropped matches not about AI |
|---|---|---|---|
| Orchestration | 269 | 19 of 20 | 19 of 20 |
| Guardrails | 112 | 20 of 20 | about 16 of 20 (a few real AI guardrails lost, slightly conservative) |
| Tracing | 12 | 12 of 12 | 10 of 10 |

**Effect on the headline** ("postings naming a specific AI skill", 2026-10-20 data):
- It falls from 46.1% to 44.1%.
- Removing the three words entirely would give 44.0%. When they are about AI, the posting nearly always names another AI skill as well.

## Known gaps (not fixed)

- **Spellings the keyword list misses:** "Gen AI" with a space, "computer vision", "object detection" and "OCR". These are about 1 in 10 of the postings whose only match is a bare "AI".
- **"AI agents" covers only three phrases:** "AI agents", "LLM agents" and "agentic AI". It misses "agentic workflows", "multi-agent" and "build agents". A broad phrase set finds AI agent language in 15% of postings, against 9% for the keyword.
- **BI tools named with ordinary words** (not an AI keyword):
  - "Evidence" was 0 of 20 correct.
  - "Mode" was 5 of 20; most misses are one template line, "multi mode communications".
  - "Omni" was 12 of 20; the misses are "omni channel".

## 2026-12-22: providers, models, coding tools, R and the one-off rules

**Data:** 10,124 deduplicated postings (the Hugging Face copy of 2026-12-22). 20 matches sampled per keyword, or all when fewer.

**Added:** Azure OpenAI, Amazon Bedrock, GPT, Claude, Gemini, Llama, Mistral, GitHub Copilot, Cursor, CrewAI, AutoGen, Semantic Kernel, LangSmith, Langfuse, Ragas, DeepEval, DSPy (all AI skills), plus Neo4j and Palantir Foundry (shown only, not AI skills) and R.

**Changed:**
- "OpenAI API" became OpenAI, which also counts "Open AI" and "OpenAI API".
- Anthropic no longer counts "Claude"; Claude is its own keyword.
- ChatGPT gave "GPT-3" and "GPT-4" to GPT and gained "Chat GPT".
- LlamaIndex gained "Llama Index", so it is not counted as Llama.

**Not listed on purpose:** a bare "Copilot" (Microsoft Copilot, Copilot Studio, "AI copilots") and a bare "Foundry" (Microsoft's Foundry, agencies).

**One-off rules**, each one named constant in `analyse_job_market.py`:
- `R_PATTERN`: a capital R standing alone (not R&D, R-squared, R_US, R.E.D. or part of a word), counted only with a language or statistics word within 45 characters (`R_CONTEXT_TERMS`: Python, SQL, SAS, Scala, Java, Julia, MATLAB, Stata, SPSS, tidyverse, Shiny, RStudio, pandas, PySpark, Spark, ggplot, dplyr, programming, scripting, coding, language(s), package(s), statistical, "mathematical software") or right after a lead-in phrase (`R_LEAD_IN`: "knowledge of", "experience in", "experience with", "experience using", "proficiency in", "proficient in", "proficiency with", "using").
- `OWN_COMPANY_RULES`: a posting from the tool's maker does not count toward that tool (OpenAI, Anthropic, Gemini for Google, Alphabet, DeepMind and employers named Gemini, GitHub Copilot for GitHub and Microsoft, Cursor for Cursor and Anysphere, Palantir Foundry for Palantir). Names match as whole words, so Capgemini is not Gemini.
- `CONTEXT_RULES["bedrock"]`: "Amazon Bedrock" and "AWS Bedrock" always count. A bare "bedrock" counts only near `AI_SUPPORT_TERMS` or AWS, Amazon, SageMaker, Vertex AI, Hugging Face, Ragas or DeepEval.
- Shown only (`lib/ai.py`): Vertex AI, Neo4j and Palantir Foundry sit in their AI area but are not AI skills. Vertex AI stays a production skill.

**Precision:**

| Keyword | Postings counted | Correct of sampled | Misses |
|---|---|---|---|
| R | 3,565 | 20 of 20, plus 20 of 20 of the matches only the wider words and phrases add | |
| OpenAI | 168 | 19 of 20 | A news line about OpenAI |
| Anthropic | 46 | 17 of 20 | Anthropic named as a customer or an investment |
| Azure OpenAI | 60 | 20 of 20 | |
| Amazon Bedrock | 164 | 20 of 20 | |
| GPT | 150 | 19 of 20 | "JLL GPT", an internal product name |
| ChatGPT | 68 | 12 of 20 | "Do not use ChatGPT in interviews" (4), OpenAI's own postings (2), AI search as a market (2) |
| Claude | 183 | 18 of 20 | Anthropic's own posting, Claude as a place users search |
| Gemini | 87 | 20 of 20 | |
| Llama | 77 | 20 of 20 | |
| Mistral | 22 | 20 of 20 | |
| GitHub Copilot | 87 | 20 of 20 | |
| Cursor | 97 | 19 of 20 | Cursor named as a client company |
| CrewAI, AutoGen, Semantic Kernel, LangSmith, Langfuse | 86, 61, 61, 33, 28 | 20 of 20 each | |
| Ragas, DeepEval, DSPy | 17, 15, 9 | all correct | |
| Neo4j | 71 | 20 of 20 | Mostly graph database work, which is why it is shown only |
| Palantir Foundry | 141 | 19 of 20 | Palantir named as a company. 7 of the 20 were a bare "Palantir" |
| LlamaIndex | 106 | 20 of 20 | |

**Both directions of the rules:**
- **Bare "bedrock":** kept in 94 postings, 20 of 20 sampled about AWS. Rejected in 7: 6 were right ("the bedrock of our product", an investor, Bedrock Robotics), 1 was a real "toAWS Bedrock" with the space missing.
- **R:** a first, narrower word list missed about 100 postings, so it was widened to the list above. The wider words and phrases add 76 postings; 20 of 20 sampled were real R ("statistical/mathematical software (e.g. R)", "working knowledge of R", "experience using R for analytics"). 31 postings still have a lone R and no counted R. 15 of 20 sampled were real R ("data pipelines in R", "toolkits such as R, Scikit-learn", "the R ecosystem", and lead-ins glued to the word before, like "mathematicsExperience with R"); the other 5 were right to drop ("R espect" and "R: Remarkable" value lists, R Systems, "R\&D"). So R still misses roughly 25 postings (under 1% of its count).
- **Own company:** dropped OpenAI in 21 postings, Anthropic 14, Gemini 23 (Google 19, Gemini Industries 4), GitHub Copilot 5, Cursor 1, Palantir Foundry 0.

**Effect on the headlines** (main against this change, same data):
- Mention AI: 69.29% to 69.40%. Name an AI skill: 44.99% to 45.22%.
- R enters the top skills at 5th (3,565 postings, 35.2%).
- Requires production skills is unchanged at 44.69%.
- Names a production tool: 41.04% to 40.98%. "AWS Bedrock" and "Azure OpenAI" are longer matches now, so they no longer also count AWS (12 postings) and Azure (16).
- Git: 1,245 to 1,189, because "GitHub Copilot" no longer also counts GitHub.

**Known gaps (not fixed):**
- The own-company rule covers the listed tools only. Claude still counts in 6 Anthropic postings, ChatGPT in 2 OpenAI postings.
- ChatGPT is below the bar: many mentions are interview rules or AI search as a market, not a skill.
- R misses about 25 postings with no listed word or lead-in nearby (see above).
