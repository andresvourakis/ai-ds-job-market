"""
Checks that the keyword lists agree with each other and that the matcher's
one-off rules do what docs/ai_keyword_audit.md says they do.

Fails when a name in keyword_categories, PRODUCTION_CATEGORIES or the AI areas
(lib/ai.py) is not a keyword; when the AI areas and general terms, minus the
shown-only tools, differ from the "Artificial Intelligence" list; when a
shown-only tool counts as an AI skill; when two spellings differ only by
capitals (the matcher ignores case); and when a short example sentence is not
matched as the audit decided (longest spelling wins, R, Bedrock, a tool's own
maker, bare Copilot and Foundry).

Plain Python, no pytest, no network and no data file. Prints one line per
check and exits 1 if any fails.

Usage:
    poetry run python check_keywords.py
"""

import sys
from collections import defaultdict

from analyse_job_market import (
    CONTEXT_RULES,
    OWN_COMPANY_RULES,
    _form_to_canonical,
    extract_skills_per_job,
    keyword_categories,
    keyword_groups,
)
from lib import production
from lib.ai import AI_AREAS, GENERAL_AI_TERMS, SHOWN_ONLY_TOOLS, area_skills, counted_ai_skills

FAILURES = []

AI_CATEGORY = "Artificial Intelligence"

# Known errors in keyword_categories, found 2026-12-22 and waiting for Andres's
# decision: names that match no keyword group. Allowed here so a new one fails.
KNOWN_CATEGORY_ERRORS = {"TensorFlow", "A/B test", "GitLab", "Visual Studio Code", "Spark MLlib", "LLM Alignment"}

CANONICAL = {group[0] for group in keyword_groups}
VARIATIONS = {v for group in keyword_groups for v in group[1:]}


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def skills(text, company=None):
    """The skills one posting would count."""
    return extract_skills_per_job([text], keyword_groups, [company])[1][0]


# ---------------------------------------------------------------------------
# The lists use real keywords and agree with each other
# ---------------------------------------------------------------------------

def check_lists():
    # keyword_categories may name a variation on purpose (SQL Server, PostgreSQL ...).
    for category, names in keyword_categories.items():
        bad = [n for n in names if n not in CANONICAL and n not in VARIATIONS and n not in KNOWN_CATEGORY_ERRORS]
        check(f"category {category}: every name is a keyword", not bad, f"not keywords: {bad}")

    production_names = (production.all_production_skills() | set(production.CROSS_CUTTING_PRACTICES)
                        | set(production.HEADLINE_PLATFORMS))
    bad = sorted(n for n in production_names if n not in CANONICAL)
    check("production areas: every name is a canonical keyword", not bad, f"not canonical: {bad}")

    ai_names = area_skills() | set(GENERAL_AI_TERMS) | set(SHOWN_ONLY_TOOLS)
    bad = sorted(n for n in ai_names if n not in CANONICAL)
    check("AI areas: every name is a canonical keyword", not bad, f"not canonical: {bad}")

    bad = sorted(set(SHOWN_ONLY_TOOLS) - area_skills())
    check("AI areas: every shown-only tool sits in an area", not bad, f"in no area: {bad}")

    all_area_names = [n for area in AI_AREAS.values() for n in area["practices"] + area["tools"]]
    dupes = sorted({n for n in all_area_names if all_area_names.count(n) > 1} | (set(all_area_names) & set(GENERAL_AI_TERMS)))
    check("AI areas: no name in two places", not dupes, f"repeated: {dupes}")

    ai_list = set(keyword_categories[AI_CATEGORY]) - KNOWN_CATEGORY_ERRORS
    want = counted_ai_skills()
    check("AI areas + general terms - shown-only == the Artificial Intelligence list", ai_list == want,
          f"only in the AI list: {sorted(ai_list - want)}; only in the areas: {sorted(want - ai_list)}")

    in_list = sorted(set(SHOWN_ONLY_TOOLS) & set(keyword_categories[AI_CATEGORY]))
    check("shown-only tools are not in the Artificial Intelligence list", not in_list, f"in the list: {in_list}")

    check("Vertex AI stays a production skill", "Vertex AI" in production.all_production_skills()
          and "Vertex AI" in production.HEADLINE_PLATFORMS)

    bad = sorted(set(OWN_COMPANY_RULES) - CANONICAL)
    check("own-company rules name canonical keywords", not bad, f"not canonical: {bad}")
    bad = sorted(form for form in CONTEXT_RULES if form not in _form_to_canonical)
    check("context rules name matched forms", not bad, f"not forms: {bad}")


def check_capitals():
    """The matcher ignores case, so two spellings that differ only by capitals are one."""
    seen = defaultdict(list)
    for group in keyword_groups:
        for spelling in group:
            seen[spelling.lower()].append(spelling)
    dupes = {k: v for k, v in seen.items() if len(v) > 1}
    check("no two spellings differ only by capitals", not dupes, f"{dupes}")


# ---------------------------------------------------------------------------
# Matching behaviour on short example sentences
# ---------------------------------------------------------------------------

def counts(label, text, skill, company=None):
    found = skills(text, company)
    check(f"{label}: {text!r} counts {skill}", skill in found, f"found {sorted(found)}")


def not_counts(label, text, skill, company=None):
    found = skills(text, company)
    check(f"{label}: {text!r} does not count {skill}", skill not in found, f"found {sorted(found)}")


def only(label, text, expected, company=None):
    found = skills(text, company)
    check(f"{label}: {text!r} counts only {sorted(expected)}", found == set(expected), f"found {sorted(found)}")


# Every spelling in the 2026-12-22 keyword spec, in a plain sentence.
SPELLINGS = {
    "OpenAI": ["OpenAI", "Open AI", "OpenAI API"],
    "Anthropic": ["Anthropic"],
    "Azure OpenAI": ["Azure OpenAI", "Azure Open AI", "Azure OpenAI Service"],
    "Amazon Bedrock": ["Amazon Bedrock", "AWS Bedrock"],
    "GPT": ["GPT", "GPTs", "GPT-3", "GPT-3.5", "GPT-4", "GPT-4o", "GPT-5"],
    "ChatGPT": ["ChatGPT", "Chat GPT"],
    "Claude": ["Claude"],
    "Gemini": ["Gemini", "Google Gemini"],
    "Llama": ["Llama", "Llama 2", "Llama2", "Llama 3", "Llama3", "Meta Llama"],
    "Mistral": ["Mistral", "Mistral AI"],
    "GitHub Copilot": ["GitHub Copilot", "GitHub Co-pilot"],
    "Cursor": ["Cursor", "Cursor AI"],
    "CrewAI": ["CrewAI", "Crew AI"],
    "AutoGen": ["AutoGen", "Auto Gen"],
    "Semantic Kernel": ["Semantic Kernel"],
    "LangSmith": ["LangSmith"],
    "Langfuse": ["Langfuse"],
    "Ragas": ["Ragas"],
    "DeepEval": ["DeepEval", "Deep Eval"],
    "DSPy": ["DSPy"],
    "Neo4j": ["Neo4j"],
    "Palantir Foundry": ["Palantir Foundry", "Palantir's Foundry", "Palantir"],
    "LlamaIndex": ["LlamaIndex", "Llama Index"],
}


def check_spellings():
    for skill, spellings in SPELLINGS.items():
        for spelling in spellings:
            only("spelling", f"Experience with {spelling} is a plus.", {skill})


def check_longest_wins():
    only("longest wins", "You will build with Claude Code daily.", {"Claude Code"})
    only("longest wins", "Build chat apps on Azure OpenAI.", {"Azure OpenAI"})
    only("longest wins", "Familiar with OpenAI Codex.", {"Codex"})
    only("longest wins", "Build agents with the OpenAI Agents SDK.", {"Agents SDK"})
    only("longest wins", "Experience with Llama Index.", {"LlamaIndex"})
    only("Chat GPT is ChatGPT", "Use Chat GPT to draft queries.", {"ChatGPT"})


def check_bare_words():
    only("bare Copilot is not counted", "Use Copilot to write code.", set())
    only("bare Foundry is not counted", "Join our data foundry team.", set())
    only("bare Foundry is not counted", "Build apps in Foundry.", set())


def check_own_company():
    # The employer's own name does not count; its products do.
    not_counts("own company", "Help customers adopt OpenAI models.", "OpenAI", "OpenAI")
    counts("own company", "Help customers adopt OpenAI models.", "OpenAI", "Acme Corp")
    counts("own company: products count", "Grow adoption of ChatGPT Enterprise.", "ChatGPT", "OpenAI")
    not_counts("own company", "Research on Anthropic's safety work.", "Anthropic", "Anthropic PBC")
    counts("own company: products count", "People rely on Claude every day.", "Claude", "Anthropic")
    for company in ["Google", "Google LLC", "DeepMind", "Capgemini"]:
        counts("own company: Gemini counts", "Evaluate Gemini on new tasks.", "Gemini", company)
    not_counts("own company", "Evaluate Gemini on new tasks.", "Gemini", "Gemini Industries")
    for company in ["GitHub, Inc.", "Microsoft Corporation"]:
        counts("own company: products count", "Measure GitHub Copilot adoption.", "GitHub Copilot", company)
    for company in ["Cursor", "Anysphere"]:
        not_counts("own company", "Grow usage of Cursor.", "Cursor", company)
    not_counts("own company", "Deploy Palantir Foundry for clients.", "Palantir Foundry", "Palantir Technologies")
    counts("own company", "Deploy Palantir Foundry for clients.", "Palantir Foundry", "Booz Allen")
    # The rule is per keyword: an OpenAI posting still counts Python and LLMs.
    only("own company applies to its name only", "Use Python and LLMs at OpenAI.", {"Python", "LLMs"}, "OpenAI")


def check_r():
    for text in ["Python, R, SQL", "statistical software (e.g. R, SAS)", "Proficient in Python/R",
                 "Strong R programming skills", "Build R Shiny dashboards", "Experience with Python and R.",
                 "statistical/mathematical software (e.g. R)", "Working knowledge of R is a plus.",
                 "Build data pipelines using R."]:
        counts("R", text, "R")
    for text in ["Our R&D team uses Python daily.", "R & D work in Python", "R Systems is a leading digital product engineering company",
                 "Job code R_US123, Python required", "Report R-squared from Python models", "Use RStudio and Python",
                 "Contact R. Smith about the role.", "Key R esponsibilities"]:
        not_counts("R", text, "R")
    not_counts("R needs a language word nearby", "Section R covers the benefits we offer to all staff.", "R")


def check_bedrock():
    for text in ["Build on Amazon Bedrock.", "Deploy models with AWS Bedrock.", "Use Bedrock and SageMaker on AWS.",
                 "Build LLM apps on Bedrock.", "Ship agents on Bedrock with LangChain."]:
        counts("Bedrock", text, "Amazon Bedrock")
    for text in ["Data quality is the bedrock of our product.", "Trust is the bedrock of every team we build."]:
        not_counts("Bedrock", text, "Amazon Bedrock")


if __name__ == "__main__":
    check_lists()
    check_capitals()
    check_spellings()
    check_longest_wins()
    check_bare_words()
    check_own_company()
    check_r()
    check_bedrock()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed:")
        for name in FAILURES:
            print(f"  {name}")
        sys.exit(1)
    print("All keyword checks passed")
