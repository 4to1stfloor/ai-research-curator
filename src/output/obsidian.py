"""Obsidian markdown exporter."""

from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models import Paper, ProcessedPaper
from ..paper.figure_labels import figure_label


PAPER_NOTE_TEMPLATE = """---
title: "{title}"
authors: {authors}
journal: "{journal}"
date: {pub_date}
doi: "{doi}"
url: "{url}"
tags: [{tags}]
created: {created}
type: paper
---

# {title}

## 메타데이터
- **저널**: {journal}
- **출판일**: {pub_date}
- **저자**: {authors_str}
- **DOI**: [{doi}]({doi_url})
- **링크**: [논문 보기]({url})

## 한 줄 요약
{one_line_summary}

---

## 📝 요약 (Summary)

{summary}

---

## 📖 Abstract 영-한 번역

{translation}

---

## 📊 Figures

{figures}

---

## 🔍 Figure 해설

{figure_explanation}

---

## 관련 논문
-

## 메모
-

"""

DAILY_DIGEST_TEMPLATE = """---
title: "논문 다이제스트 - {date}"
date: {date}
type: digest
papers: {paper_count}
tags: [논문, 다이제스트, {year}년{month}월]
---

# 논문 다이제스트 - {date}

> {paper_count}개의 논문을 요약했습니다.

## 논문 목록

{paper_list}

---

## 상세 내용

{paper_details}
"""


class ObsidianExporter:
    """Export processed papers to Obsidian markdown."""

    def __init__(self, vault_path: str | Path):
        """
        Initialize Obsidian exporter.

        Args:
            vault_path: Path to Obsidian vault (or subfolder)
        """
        self.vault_path = Path(vault_path)
        self.vault_path.mkdir(parents=True, exist_ok=True)

        # Create subfolders
        self.papers_dir = self.vault_path / "papers"
        self.digests_dir = self.vault_path / "digests"
        self.figures_dir = self.vault_path / "figures"

        self.papers_dir.mkdir(exist_ok=True)
        self.digests_dir.mkdir(exist_ok=True)
        self.figures_dir.mkdir(exist_ok=True)

    def _sanitize_filename(self, title: str) -> str:
        """Create safe filename from title."""
        import re
        # Remove invalid characters
        safe = re.sub(r'[<>:"/\\|?*\[\]#^]', '', title)
        # Replace multiple spaces with single underscore
        safe = re.sub(r'\s+', ' ', safe).strip()
        # Limit length
        return safe[:100]

    def _format_tags(self, paper: Paper) -> str:
        """Generate tags for paper."""
        tags = ['논문']

        # Add journal as tag
        if paper.journal:
            journal_tag = paper.journal.replace(' ', '_')
            tags.append(journal_tag)

        # Add keywords as tags
        for kw in paper.keywords[:5]:
            kw_tag = kw.replace(' ', '_').replace('-', '_')
            tags.append(kw_tag)

        # Add source
        tags.append(paper.source.value)

        return ', '.join(tags)

    def _format_authors_yaml(self, authors: list[str]) -> str:
        """Format authors for YAML frontmatter."""
        if not authors:
            return "[]"
        authors_escaped = [f'"{a}"' for a in authors[:10]]
        return '[' + ', '.join(authors_escaped) + ']'

    def _format_translation_md(self, translations: list[dict]) -> str:
        """Format translation for markdown."""
        if not translations:
            return "*번역 없음*"

        lines = []
        for i, pair in enumerate(translations, 1):
            lines.append(f"**{i}.** {pair.get('en', '')}")
            lines.append(f"> {pair.get('ko', '')}")
            lines.append("")

        return '\n'.join(lines)

    def _format_figures_md(self, figures: list, paper_id: str) -> str:
        """Format figures for markdown and copy to vault.

        Args:
            figures: List of figure paths (str) or dicts with 'path' key
            paper_id: Paper identifier for folder naming
        """
        if not figures:
            return "*그림 없음*"

        lines = []
        paper_figures_dir = self.figures_dir / self._sanitize_filename(paper_id)
        paper_figures_dir.mkdir(exist_ok=True)

        # Every fetched figure goes into the note. A cap of 6 here left a paper
        # with 11 figures showing 6 images under 11 explanations (2026-12-09).
        for i, fig_item in enumerate(figures[:40], 1):
            try:
                # Handle both string paths and dict format from JinaContentFetcher
                if isinstance(fig_item, dict):
                    fig_path = fig_item.get('path', '')
                    fig_num = fig_item.get('figure_num', str(i))
                else:
                    fig_path = fig_item
                    fig_num = str(i)

                if not fig_path:
                    continue

                # Copy figure to vault
                src = Path(fig_path)
                if src.exists():
                    dst = paper_figures_dir / src.name
                    import shutil
                    shutil.copy2(src, dst)

                    # Create relative path for Obsidian
                    rel_path = dst.relative_to(self.vault_path)
                    lines.append(f"![[{rel_path}|{figure_label(fig_num)}]]")
                    lines.append("")
            except Exception as e:
                print(f"Error copying figure: {e}")

        return '\n'.join(lines) if lines else "*그림 없음*"

    def _extract_one_line_summary(self, summary: str) -> str:
        """Extract one-line summary from full summary."""
        # Look for "한 줄 요약" section
        if "한 줄 요약" in summary:
            start = summary.find("한 줄 요약")

            # Find the end of the header line (after ":" or first newline)
            colon_pos = summary.find(":", start)
            newline_pos = summary.find("\n", start)

            # Determine where content starts
            if colon_pos > start and (newline_pos == -1 or colon_pos < newline_pos):
                # Content might be on same line after ":"
                content_start = colon_pos + 1
            elif newline_pos > start:
                content_start = newline_pos + 1
            else:
                content_start = start + len("한 줄 요약")

            # Find the end of the content (next blank line, section, or end)
            remaining = summary[content_start:]

            # Find next section marker
            next_section = remaining.find("\n\n")
            next_header = remaining.find("\n#")
            next_dash = remaining.find("\n---")

            ends = [e for e in [next_section, next_header, next_dash] if e != -1]
            end_pos = min(ends) if ends else len(remaining)

            content = remaining[:end_pos].strip()

            # Clean up any remaining markers
            content = content.replace("### ", "").replace("## ", "").replace("# ", "")
            content = content.lstrip(":").strip()

            if content:
                return content

        # Fallback: first paragraph after "핵심 발견" or first meaningful text
        if "핵심 발견" in summary:
            # Try to get the first bullet point
            start = summary.find("핵심 발견")
            after_header = summary.find("\n", start)
            if after_header > 0:
                # Find first numbered item
                first_item = summary.find("1.", after_header)
                if first_item > 0:
                    end_item = summary.find("\n", first_item + 3)
                    if end_item > first_item:
                        item = summary[first_item:end_item].strip()
                        item = item.lstrip("1.").lstrip("**").rstrip("**").strip()
                        if item:
                            return item[:200]  # Limit length

        # Fallback: first sentence of summary
        # Remove markdown headers first
        clean_summary = summary
        for marker in ["**논문 요약:**", "### ", "## ", "# ", "**"]:
            clean_summary = clean_summary.replace(marker, "")

        sentences = clean_summary.split('.')
        for sentence in sentences:
            s = sentence.strip()
            if len(s) > 10:  # Skip very short fragments
                return s + "."

        return summary[:100] if summary else ""

    def export_paper(
        self,
        processed_paper: ProcessedPaper,
        figure_explanation: Optional[str] = None
    ) -> str:
        """
        Export a single paper to Obsidian note.

        Args:
            processed_paper: Processed paper
            figure_explanation: Optional figure explanation text

        Returns:
            Path to created note
        """
        paper = processed_paper.paper

        # Create filename
        filename = self._sanitize_filename(paper.title) + ".md"
        filepath = self.papers_dir / filename

        # Prepare content
        pub_date = paper.publication_date.strftime("%Y-%m-%d") if paper.publication_date else "unknown"
        doi_url = f"https://doi.org/{paper.doi}" if paper.doi else paper.url

        # Format figure explanation
        fig_explanation_content = figure_explanation or "*Figure 해설 없음*"

        content = PAPER_NOTE_TEMPLATE.format(
            title=paper.title.replace('"', '\\"'),
            authors=self._format_authors_yaml(paper.authors),
            journal=paper.journal,
            pub_date=pub_date,
            doi=paper.doi or "",
            url=paper.url,
            tags=self._format_tags(paper),
            created=datetime.now().strftime("%Y-%m-%d %H:%M"),
            authors_str=", ".join(paper.authors[:5]) + ("..." if len(paper.authors) > 5 else ""),
            doi_url=doi_url,
            one_line_summary=self._extract_one_line_summary(processed_paper.summary_korean),
            summary=processed_paper.summary_korean,
            translation=self._format_translation_md(processed_paper.abstract_translation),
            figures=self._format_figures_md(processed_paper.figures, paper.doi or paper.title),
            figure_explanation=fig_explanation_content
        )

        # Write file
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(content)

        print(f"Exported: {filepath}")
        return str(filepath)

    def export_daily_digest(
        self,
        processed_papers: list[ProcessedPaper]
    ) -> str:
        """
        Export daily digest note.

        Args:
            processed_papers: List of processed papers

        Returns:
            Path to created digest note
        """
        now = datetime.now()

        # Create filename
        filename = f"digest_{now.strftime('%Y%m%d')}.md"
        filepath = self.digests_dir / filename

        # Generate paper list
        paper_list_items = []
        for i, pp in enumerate(processed_papers, 1):
            paper_filename = self._sanitize_filename(pp.paper.title)
            one_line = self._extract_one_line_summary(pp.summary_korean)
            paper_list_items.append(
                f"{i}. [[papers/{paper_filename}|{pp.paper.title[:60]}...]]\n   - {one_line[:100]}"
            )

        # Generate paper details (brief)
        paper_details = []
        for i, pp in enumerate(processed_papers, 1):
            paper_filename = self._sanitize_filename(pp.paper.title)
            paper_details.append(f"""
### {i}. {pp.paper.title}

- **저널**: {pp.paper.journal}
- **상세**: [[papers/{paper_filename}|전체 보기]]

{self._extract_one_line_summary(pp.summary_korean)}

---
""")

        content = DAILY_DIGEST_TEMPLATE.format(
            date=now.strftime("%Y-%m-%d"),
            year=now.year,
            month=now.month,
            paper_count=len(processed_papers),
            paper_list='\n'.join(paper_list_items),
            paper_details='\n'.join(paper_details)
        )

        # Write file
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(content)

        print(f"Exported digest: {filepath}")
        return str(filepath)

    def export_all(
        self,
        processed_papers: list[ProcessedPaper],
        figure_explanations: Optional[dict] = None,
        create_digest: bool = True
    ) -> dict:
        """
        Export all papers and optionally create digest.

        Args:
            processed_papers: List of processed papers
            figure_explanations: Optional dict of {paper_id: figure_explanation}
            create_digest: Whether to create daily digest

        Returns:
            Dict with paper_paths and digest_path
        """
        figure_explanations = figure_explanations or {}
        result = {"paper_paths": [], "digest_path": None}

        # Export individual papers
        for pp in processed_papers:
            paper_id = pp.paper.doi or pp.paper.title
            fig_explanation = figure_explanations.get(paper_id, "")

            path = self.export_paper(pp, fig_explanation)
            result["paper_paths"].append(path)

        # Create digest
        if create_digest:
            result["digest_path"] = self.export_daily_digest(processed_papers)

        return result
