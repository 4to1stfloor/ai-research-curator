"""Tell main figures from Extended Data and Supplementary figures.

"Fig. 3" and "Extended Data Fig. 3" are two different figures. Reading both
as figure "3" dropped main Figures 3-5 of a Nature paper and showed its
Extended Data figures under those numbers (2026-12-09).

A figure is identified by a key:
    "3"   main Figure 3
    "E3"  Extended Data Figure 3
    "S3"  Supplementary Figure 3 (also "Fig. S3")
"""

import re

# Text that names a figure, with the words in front of it that say which kind.
FIG_REF = re.compile(
    r'(?P<kind>Extended\s+Data\s+|Supplementa(?:ry|l)\s+)?'
    r'Fig(?:ure)?\.?\s*(?P<s>S(?=\d))?(?P<num>\d+[A-Za-z]?)',
    re.IGNORECASE,
)

# The same, anchored at the start of a legend line: "Figure 1.", "Fig. 1:",
# "Extended Data Fig. 1:". Group 1 is the name, group 2 the legend text.
LEGEND_LINE = (
    r'((?:Extended\s+Data\s+|Supplementa(?:ry|l)\s+)?(?:Figure|Fig\.?)\s*S?\d+[A-Za-z]?)'
    r'[\.:]\s*'
)

# A heading of the figure explanations: "Figure 1", "Extended Data Figure 1".
HEADING_NAME = r'(?:Extended\s+Data\s+|Supplementa(?:ry|l)\s+)?Figure\s*S?\d+'


def figure_key(text) -> str:
    """Key of the first figure named in text, or "" when none is."""
    match = FIG_REF.search(text or "")
    if not match:
        return ""
    kind = (match.group('kind') or '').lower()
    num = match.group('num')
    if kind.startswith('extended'):
        return 'E' + num
    if kind.startswith('supp') or match.group('s'):
        return 'S' + num
    return num


def _split(key) -> tuple:
    """(kind, rest) of a key. kind is "", "E" or "S"."""
    key = str(key)
    if len(key) > 1 and key[0] in 'EeSs' and key[1].isdigit():
        return key[0].upper(), key[1:]
    return "", key


def figure_label(key) -> str:
    """Name to show for a key: "Figure 3", "Extended Data Figure 3"."""
    kind, rest = _split(key)
    if kind == 'E':
        return f"Extended Data Figure {rest}"
    if kind == 'S':
        return f"Supplementary Figure {rest}"
    return f"Figure {rest}"


def figure_sort_key(key) -> tuple:
    """Main figures first, then Extended Data, then Supplementary; by number in each."""
    kind, rest = _split(key)
    match = re.match(r'(\d+)([A-Za-z]?)', rest)
    return (
        {"": 0, "E": 1, "S": 2}[kind],
        int(match.group(1)) if match else 999,
        (match.group(2) if match else '').lower(),
    )
