"""Rank candidate papers by journal impact factor.

The weekly digest keeps `max_papers` papers. Candidates that survive the
search filters are ordered by the impact factor of their journal (highest
first) and, within the same journal tier, by publication date (newest first).

The values below are approximate Clarivate JCR journal impact factors. They
change every June; override any of them in config.yaml under
`search.journal_impact_factors` without touching code.
"""

import html
import re
from datetime import datetime
from typing import Optional

DEFAULT_IMPACT_FACTORS = {
    "Nature Medicine": 50.0,
    "Nature": 48.5,
    "Science": 45.8,
    "Cancer Cell": 44.5,
    "Cell": 42.5,
    "Nature Biotechnology": 41.7,
    "Nature Methods": 32.1,
    "Nature Genetics": 29.0,
    "Nature Machine Intelligence": 23.9,
    "Cell Stem Cell": 20.4,
    "Nature Cell Biology": 19.1,
    "Molecular Cell": 16.6,
    "Nature Communications": 15.7,
    "Advanced Science": 14.1,
    "Nucleic Acids Research": 13.1,
    "Experimental & Molecular Medicine": 12.9,
    "Science Advances": 12.5,
    "Cell Systems": 7.7,
    "Briefings in Bioinformatics": 7.7,
    "Bioinformatics": 5.4,
}


def normalize_journal(name: str) -> str:
    """Make PubMed / RSS / config spellings of a journal name comparable.

    "Bioinformatics (Oxford, England)" -> "bioinformatics"
    "Experimental &amp; molecular medicine" -> "experimental and molecular medicine"
    "Advanced science (Weinheim, Baden-Wurttemberg, Germany)" -> "advanced science"
    """
    s = html.unescape(name or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"^the\s+", "", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def build_if_table(overrides: Optional[dict] = None) -> dict:
    table = {normalize_journal(k): float(v) for k, v in DEFAULT_IMPACT_FACTORS.items()}
    for k, v in (overrides or {}).items():
        try:
            table[normalize_journal(k)] = float(v)
        except (TypeError, ValueError):
            continue
    return table


def impact_factor(journal: str, table: dict) -> float:
    """IF for a journal name in any spelling; 0.0 when unknown."""
    return table.get(normalize_journal(journal), 0.0)


def rank_by_impact_factor(papers: list, overrides: Optional[dict] = None) -> list:
    """Highest-IF journal first; newest first within the same IF."""
    table = build_if_table(overrides)

    def _key(p):
        date = p.publication_date or datetime.min
        return (-impact_factor(p.journal, table), -date.timestamp() if date != datetime.min else 0)

    return sorted(papers, key=_key)
