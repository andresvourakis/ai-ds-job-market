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

## Check ambiguous terms outside data science

    poetry run python audit_ai_keywords.py Tracing --us-preview
    poetry run python audit_ai_keywords.py Tracing --us-preview --rejected

These two commands show what the same rules keep and drop across occupations.
For example, look for tracing in clinical work or orchestration in event planning.
The [Jobs API](https://thejobsapi.com/) supplies 500 shared US postings refreshed
daily at midnight UTC. No key is required. The command prints the refresh time so
you can check both runs used the same sample.

Review the snippets by hand. A match outside data science can be genuine. Keep
these counts separate from dashboard estimates and the precision figures below.
The audit reads up to five pages in memory and leaves the dataset unchanged.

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
- `OWN_COMPANY_RULES`: a posting is not asking for its own employer's name as a skill, but a maker's products still count (decided by Andres on 2026-12-22). So OpenAI does not count in OpenAI's postings, Anthropic in Anthropic's, Gemini in an employer named Gemini (Gemini Industries), Cursor in Cursor's or Anysphere's, and Palantir Foundry in Palantir's. ChatGPT in OpenAI's postings, Claude in Anthropic's, Gemini in Google's and GitHub Copilot in GitHub's and Microsoft's all count. Names match as whole words, so Capgemini is not Gemini.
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
| Gemini | 106 | 18 of 20 | Google describing its own product ("Powered by Gemini, we are developing..."), a market description ("an AI assistant like ChatGPT, Claude, Gemini") |
| Llama | 77 | 20 of 20 | |
| Mistral | 22 | 20 of 20 | |
| GitHub Copilot | 92 | 19 of 20 | A company listing the tools its product integrates with |
| Cursor | 97 | 19 of 20 | Cursor named as a client company |
| CrewAI, AutoGen, Semantic Kernel, LangSmith, Langfuse | 86, 61, 61, 33, 28 | 20 of 20 each | |
| Ragas, DeepEval, DSPy | 17, 15, 9 | all correct | |
| Neo4j | 71 | 20 of 20 | Mostly graph database work, which is why it is shown only |
| Palantir Foundry | 141 | 19 of 20 | Palantir named as a company. 7 of the 20 were a bare "Palantir" |
| LlamaIndex | 106 | 20 of 20 | |

**Both directions of the rules:**
- **Bare "bedrock":** kept in 94 postings, 20 of 20 sampled about AWS. Rejected in 7: 6 were right ("the bedrock of our product", an investor, Bedrock Robotics), 1 was a real "toAWS Bedrock" with the space missing.
- **R:** a first, narrower word list missed about 100 postings, so it was widened to the list above. The wider words and phrases add 76 postings; 20 of 20 sampled were real R ("statistical/mathematical software (e.g. R)", "working knowledge of R", "experience using R for analytics"). 31 postings still have a lone R and no counted R. 15 of 20 sampled were real R ("data pipelines in R", "toolkits such as R, Scikit-learn", "the R ecosystem", and lead-ins glued to the word before, like "mathematicsExperience with R"); the other 5 were right to drop ("R espect" and "R: Remarkable" value lists, R Systems, "R\&D"). So R still misses roughly 25 postings (under 1% of its count).
- **Own company:** drops OpenAI in 21 postings, Anthropic 14, Gemini 4 (Gemini Industries), Cursor 1, Palantir Foundry 0. A first version also dropped Gemini in Google's postings and GitHub Copilot in GitHub's and Microsoft's; limiting the rule to the employer's own name gives back 19 Gemini postings (87 to 106) and 5 GitHub Copilot postings (87 to 92). The Gemini and GitHub Copilot rows above were re-sampled after that change.

**Effect on the headlines** (main against this change, same data):
- Mention AI: 69.29% to 69.40%. Name an AI skill: 44.99% to 45.34%.
- R enters the top skills at 5th (3,565 postings, 35.2%).
- Requires production skills is unchanged at 44.69%.
- Names a production tool: 41.04% to 40.98%. "AWS Bedrock" and "Azure OpenAI" are longer matches now, so they no longer also count AWS (12 postings) and Azure (16).
- Git: 1,245 to 1,189, because "GitHub Copilot" no longer also counts GitHub.

- **Scikit-learn:** "sklearn" added as a spelling (Andres, 2026-12-22). It adds 46 postings (1,438 to 1,484); 20 of 20 sampled were the library ("pandas, numpy, sklearn, tensorflow"). No headline moves.

**Known gaps (not fixed, noted for later by Andres on 2026-12-22):**
- ChatGPT in hiring notices such as "do not use AI tools (like ChatGPT) during interviews": about 4 of 20 sampled. This is most of why ChatGPT is below the bar.
- A tool named while describing the market, not asked for as a skill ("AI search such as ChatGPT and Gemini is reshaping..."): about 2 of 20 for ChatGPT.
- Anthropic named as a customer or an investment: 3 of 20.
- A product mentioned in its maker's own posting without being a skill ask ("Powered by Gemini, we are developing..." in a Google posting).
- R misses about 25 postings with no listed word or lead-in nearby (see above).
