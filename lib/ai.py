"""
AI areas: the AI keywords grouped the way lib/production.py groups the
production ones, each area with its practices (the work a posting asks for)
and its tools (the named stack) kept apart, so a page can show tools only.

This is a display structure. What counts as an AI skill is still decided by
keyword_categories["Artificial Intelligence"] in analyse_job_market.py, and
check_keywords.py fails if the two drift apart. Agreed with Andres on
2026-12-22.
"""

AI_AREAS = {
    "Retrieval": {
        "practices": ["RAG", "Embeddings", "Semantic Search", "Vector Database"],
        "tools": ["Pinecone", "Weaviate", "Chroma", "LlamaIndex"],
    },
    "Agents & Orchestration": {
        "practices": ["AI Agents", "Orchestration", "AI Workflow", "Agentic Analytics"],
        "tools": ["LangChain", "LangGraph", "ADK", "Agents SDK", "MCP", "A2A", "CrewAI", "AutoGen",
                  "Semantic Kernel"],
    },
    "Prompting & Context": {
        "practices": ["Prompt Engineering", "Context Engineering", "Context Window", "Token Optimization"],
        "tools": ["DSPy"],
    },
    "Model Tuning & Serving": {
        "practices": ["Fine-tuning", "RLHF", "DPO", "LoRA", "Model Quantization", "Inference Optimization",
                      "AutoML"],
        "tools": ["Hugging Face", "vLLM"],
    },
    "Quality & Safety": {
        "practices": ["Guardrails", "LLM Observability", "Tracing", "Hallucination Detection"],
        "tools": ["LangSmith", "Langfuse", "Ragas", "DeepEval"],
    },
    "Data Modelling": {
        "practices": ["Semantic Layer", "Ontology"],
        "tools": ["Neo4j", "Palantir Foundry"],
    },
    "Providers": {
        "practices": [],
        "tools": ["OpenAI", "Anthropic", "Vertex AI", "Amazon Bedrock", "Azure OpenAI"],
    },
    "Models": {
        "practices": [],
        "tools": ["GPT", "Claude", "Gemini", "Llama", "Mistral", "ChatGPT"],
    },
    "Coding Tools": {
        "practices": [],
        "tools": ["Claude Code", "Codex", "GitHub Copilot", "Cursor"],
    },
}

# AI skills that belong to no single area.
GENERAL_AI_TERMS = ["AI", "GenAI", "LLMs", "sLMs", "NLP", "Foundation Models"]

# Shown in their area but never counted as AI skills: postings also name them
# for non-AI work. Vertex AI stays a production skill (lib/production.py).
SHOWN_ONLY_TOOLS = ["Vertex AI", "Neo4j", "Palantir Foundry"]


def area_skills():
    """Every practice and tool across the areas, shown-only tools included."""
    skills = set()
    for area in AI_AREAS.values():
        skills.update(area["practices"])
        skills.update(area["tools"])
    return skills


def counted_ai_skills():
    """What should count as an AI skill: the areas plus the general terms, minus the shown-only tools."""
    return (area_skills() | set(GENERAL_AI_TERMS)) - set(SHOWN_ONLY_TOOLS)
