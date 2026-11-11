"""Keyword matching shared by the PubMed query builder and the RSS filter.

Two kinds of keyword rules, combined with OR:

* `keywords`: a paper matches if any phrase appears in its title/abstract.
* `keyword_combinations`: each combination is a list of word groups; a paper
  matches if EVERY group has at least one word present. Used for "AI applied
  to drug discovery" = (AI words) AND (drug words), which plain OR keywords
  cannot express.

A trailing `*` means "starts with": `foundation model*` also matches
"foundation models". Without `*`, the phrase must appear as whole words.
PubMed supports the same `*` truncation in quoted [Title/Abstract] phrases.
"""

import re
from typing import Iterable


def _term_pattern(term: str) -> re.Pattern:
    t = term.strip().lower()
    if t.endswith("*"):
        return re.compile(r"(?<![a-z0-9])" + re.escape(t[:-1]))
    return re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])")


def text_matches(text: str, keywords: Iterable[str], combinations: Iterable = ()) -> bool:
    """True if the text satisfies any plain keyword or any combination."""
    low = (text or "").lower()
    for kw in keywords or []:
        if _term_pattern(kw).search(low):
            return True
    for combo in combinations or []:
        groups = _groups(combo)
        if groups and all(any(_term_pattern(t).search(low) for t in g) for g in groups):
            return True
    return False


def pubmed_clause(keywords: Iterable[str], combinations: Iterable = ()) -> str:
    """The keyword part of a PubMed query (without surrounding parentheses)."""
    parts = [f'("{kw}"[Title/Abstract])' for kw in keywords or []]
    for combo in combinations or []:
        groups = _groups(combo)
        if not groups:
            continue
        anded = " AND ".join(
            "(" + " OR ".join(f'"{t}"[Title/Abstract]' for t in g) + ")" for g in groups
        )
        parts.append(f"({anded})")
    return " OR ".join(parts)


def _groups(combo) -> list:
    """Accept a pydantic model, a dict, or a bare list of groups."""
    if hasattr(combo, "all_of"):
        groups = combo.all_of
    elif isinstance(combo, dict):
        groups = combo.get("all_of") or []
    else:
        groups = combo or []
    return [[t for t in g if t and t.strip()] for g in groups if g]
