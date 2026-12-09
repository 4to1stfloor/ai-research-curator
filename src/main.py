"""Main pipeline for automatic paper scraping."""

import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from .config import load_config, resolve_path, AppConfig, EnvConfig
from .models import Paper, PaperSource, ProcessedPaper, ProcessingInfo
from .search.pubmed import PubMedSearcher
from .search.rss_feed import RSSFeedSearcher
from .search.biorxiv import BioRxivSearcher
from .storage.history import PaperHistoryManager
from .paper.deduplication import DeduplicationChecker
from .paper.downloader import PaperDownloader
from .paper.parser import PDFParser
from .paper.content_fetcher import PaperContentFetcher
from .paper.figure_labels import figure_key, figure_label, figure_sort_key
from .ai.llm_client import LLMClient
from .ai.summarizer import PaperSummarizer, FigureExplanationGenerator
from .ai.translator import AbstractTranslator
from .output.pdf_report import PDFReportGenerator
from .output.obsidian import ObsidianExporter

console = Console()


class PaperDigestPipeline:
    """Main pipeline for paper digest generation."""

    def __init__(
        self,
        config: AppConfig,
        env_config: EnvConfig,
        base_dir: Optional[Path] = None
    ):
        """
        Initialize pipeline.

        Args:
            config: Application configuration
            env_config: Environment configuration (API keys)
            base_dir: Base directory for relative paths
        """
        self.config = config
        self.env_config = env_config
        self.base_dir = base_dir or Path.cwd()

        # Initialize components
        self._init_components()

    def _init_components(self):
        """Initialize all pipeline components."""
        # Storage
        history_path = resolve_path(self.config.storage.history_file, self.base_dir)
        self.history_manager = PaperHistoryManager(history_path)
        self.dedup_checker = DeduplicationChecker(self.history_manager)
        # Non-research pieces found after search (page span / PDF label),
        # remembered in history so they are not re-downloaded next week.
        self._excluded_non_research: list[Paper] = []
        self._reserve_papers: list[Paper] = []

        # Searchers
        self.pubmed_searcher = PubMedSearcher(email=self.env_config.pubmed_email)
        self.rss_searcher = RSSFeedSearcher()
        self.biorxiv_searcher = BioRxivSearcher()

        # Downloader & Parser
        papers_dir = resolve_path(self.config.storage.papers_dir, self.base_dir)
        self.papers_dir = papers_dir
        # Optional institutional library proxy for subscription PDFs
        library_proxy = None
        library_proxy_browser = None
        if self.env_config.libproxy_url and self.env_config.libproxy_id and self.env_config.libproxy_password:
            from .paper.library_proxy import LibraryProxyDownloader
            library_proxy = LibraryProxyDownloader(
                proxy_base_url=self.env_config.libproxy_url,
                user_id=self.env_config.libproxy_id,
                password=self.env_config.libproxy_password,
            )
            console.print(f"[green]Library proxy configured: {self.env_config.libproxy_url}[/green]")

            # Browser-based proxy for publishers with anti-bot on PDF endpoint
            try:
                from .paper.library_proxy_browser import BrowserLibraryProxy
                browser_proxy = BrowserLibraryProxy(
                    proxy_base_url=self.env_config.libproxy_url,
                    user_id=self.env_config.libproxy_id,
                    password=self.env_config.libproxy_password,
                    download_dir=papers_dir / "browser_downloads",
                )
                if browser_proxy.is_available():
                    library_proxy_browser = browser_proxy
                    console.print("[green]Browser-based proxy available (Xvfb + Chromium)[/green]")
                else:
                    console.print("[yellow]Browser-based proxy unavailable (missing Xvfb/Chrome/selenium)[/yellow]")
            except ImportError as e:
                console.print(f"[yellow]Browser-based proxy import failed: {e}[/yellow]")

        self.downloader = PaperDownloader(
            papers_dir,
            email=self.env_config.pubmed_email,
            library_proxy=library_proxy,
            library_proxy_browser=library_proxy_browser,
        )
        self.pdf_parser = PDFParser(papers_dir / "figures")

        # Content Fetcher (for web-based content retrieval)
        self.content_fetcher = PaperContentFetcher(papers_dir / "figures")

        # Determine output base directory
        if self.config.output.output_dir:
            output_base = Path(self.config.output.output_dir).expanduser().resolve()
        else:
            output_base = None  # Use default (relative to project root)

        # Diagrams directory
        if output_base:
            self.diagrams_dir = output_base / "diagrams"
        else:
            self.diagrams_dir = resolve_path(self.config.output.reports_path, self.base_dir).parent / "diagrams"
        self.diagrams_dir.mkdir(parents=True, exist_ok=True)

        # AI Components (initialized lazily)
        self._llm_client = None
        self._summarizer = None
        self._translator = None
        self._figure_explanation_gen = None

        # Output
        if output_base:
            reports_path = output_base / "reports"
        else:
            reports_path = resolve_path(self.config.output.reports_path, self.base_dir)
        self.pdf_generator = PDFReportGenerator(reports_path)

        if self.config.output.obsidian.enabled:
            if output_base:
                obsidian_path = output_base / "obsidian"
            else:
                obsidian_path = resolve_path(self.config.output.obsidian.vault_path, self.base_dir)
            self.obsidian_exporter = ObsidianExporter(obsidian_path)
        else:
            self.obsidian_exporter = None

    @staticmethod
    def _check_claude_cli() -> bool:
        """Check if Claude CLI is available and subscription is active."""
        import subprocess
        try:
            # First check if claude command exists
            r = subprocess.run(
                ["claude", "--version"],
                capture_output=True, text=True, timeout=10
            )
            if r.returncode != 0:
                return False
            # Verify subscription/login by sending a minimal prompt
            r = subprocess.run(
                ["claude", "--print", "-p", "say ok"],
                capture_output=True, text=True, timeout=30
            )
            return r.returncode == 0 and "ok" in r.stdout.lower()
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False

    def _resolve_provider(self) -> str:
        """Resolve LLM provider. 'auto' detects available backends.

        Priority: Claude CLI → Anthropic API → Gemini API → OpenAI API → Ollama
        """
        provider = self.config.ai.llm_provider

        if provider != "auto":
            return provider

        # 1순위: Claude CLI (구독만으로 사용, API 키 불필요)
        if self._check_claude_cli():
            console.print("[green]Auto-detect: Claude CLI found → Claude 구독 사용[/green]")
            return "claude_cli"

        # 2순위: Anthropic API Key
        if self.env_config.anthropic_api_key:
            console.print("[green]Auto-detect: ANTHROPIC_API_KEY found → Claude API 사용[/green]")
            return "claude"

        # 3순위: Gemini API Key
        if self.env_config.google_api_key:
            console.print("[green]Auto-detect: GOOGLE_API_KEY found → Gemini 사용[/green]")
            return "gemini"

        # 4순위: OpenAI API Key
        if self.env_config.openai_api_key:
            console.print("[green]Auto-detect: OPENAI_API_KEY found → OpenAI 사용[/green]")
            return "openai"

        # 5순위: Ollama (로컬 LLM)
        console.print("[yellow]Auto-detect: API key 없음 → Ollama 사용[/yellow]")
        return "ollama"

    @property
    def llm_client(self) -> LLMClient:
        """Lazy initialization of LLM client."""
        if self._llm_client is None:
            provider = self._resolve_provider()

            if provider == "claude_cli":
                self._llm_client = LLMClient.from_config(provider="claude_cli")
            elif provider == "claude":
                if not self.env_config.anthropic_api_key:
                    raise ValueError("ANTHROPIC_API_KEY required for Claude")
                self._llm_client = LLMClient.from_config(
                    provider="claude",
                    anthropic_key=self.env_config.anthropic_api_key,
                    claude_config=self.config.ai.claude.model_dump()
                )
            elif provider == "openai":
                if not self.env_config.openai_api_key:
                    raise ValueError("OPENAI_API_KEY required for OpenAI")
                self._llm_client = LLMClient.from_config(
                    provider="openai",
                    openai_key=self.env_config.openai_api_key,
                    openai_config=self.config.ai.openai.model_dump()
                )
            elif provider == "ollama":
                self._llm_client = LLMClient.from_config(
                    provider="ollama",
                    ollama_config=self.config.ai.ollama.model_dump()
                )
            elif provider == "gemini":
                if not self.env_config.google_api_key:
                    raise ValueError("GOOGLE_API_KEY required for Gemini")
                self._llm_client = LLMClient.from_config(
                    provider="gemini",
                    google_key=self.env_config.google_api_key,
                    gemini_config=self.config.ai.gemini.model_dump()
                )
            else:
                raise ValueError(f"Unknown LLM provider: {provider}")

        return self._llm_client

    @property
    def summarizer(self) -> PaperSummarizer:
        if self._summarizer is None:
            self._summarizer = PaperSummarizer(self.llm_client)
        return self._summarizer

    @property
    def translator(self) -> AbstractTranslator:
        if self._translator is None:
            self._translator = AbstractTranslator(self.llm_client)
        return self._translator

    @property
    def figure_explanation_generator(self) -> FigureExplanationGenerator:
        if self._figure_explanation_gen is None:
            self._figure_explanation_gen = FigureExplanationGenerator(self.llm_client)
        return self._figure_explanation_gen

    def search_papers(self, search_multiplier: int = 10, days_lookback_override: int = None) -> list[Paper]:
        """Search for papers from all configured sources.

        Args:
            search_multiplier: Multiply max_papers by this to get more candidates
            days_lookback_override: Override days_lookback setting
        """
        all_papers = []
        search_config = self.config.search
        days = days_lookback_override or search_config.days_lookback

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:

            # PubMed
            if "pubmed" in search_config.sources:
                task = progress.add_task("Searching PubMed...", total=None)
                papers = self.pubmed_searcher.search(
                    keywords=search_config.keywords,
                    journals=search_config.journals,
                    max_papers=search_config.max_papers * search_multiplier,
                    days_lookback=days,
                    target_organism=search_config.target_organism,
                    human_category=search_config.human_category,
                    cancer_tissues=search_config.cancer_tissues,
                    keyword_combinations=search_config.keyword_combinations,
                )
                all_papers.extend(papers)
                progress.update(task, completed=True)

            # RSS
            if "rss" in search_config.sources:
                task = progress.add_task("Searching RSS feeds...", total=None)
                papers = self.rss_searcher.search(
                    keywords=search_config.keywords,
                    journals=search_config.journals,
                    max_papers=search_config.max_papers * search_multiplier,
                    days_lookback=days,
                    keyword_combinations=search_config.keyword_combinations,
                )
                all_papers.extend(papers)
                progress.update(task, completed=True)

            # bioRxiv
            if "biorxiv" in search_config.sources:
                task = progress.add_task("Searching bioRxiv...", total=None)
                papers = self.biorxiv_searcher.search(
                    keywords=search_config.keywords,
                    max_papers=search_config.max_papers * search_multiplier,
                    days_lookback=days
                )
                all_papers.extend(papers)
                progress.update(task, completed=True)

        console.print(f"[green]Found {len(all_papers)} papers total[/green]")
        return all_papers

    def filter_papers(self, papers: list[Paper]) -> list[Paper]:
        """Filter out duplicates, non-research articles, and limit to max_papers."""
        # Remove duplicates
        unique_papers = self.dedup_checker.filter_duplicates(papers)
        console.print(f"[yellow]After deduplication: {len(unique_papers)} papers[/yellow]")

        # Filter out non-research articles (Perspective, Review, Editorial, etc.)
        non_research_types = [
            "Review", "Editorial", "Comment", "Letter", "News",
            "Published Erratum", "Retracted Publication", "Biography",
            "Historical Article", "Interview", "Lecture", "Guideline",
            "Perspective", "Commentary", "Opinion", "Correspondence",
            "Correction", "Retraction", "Primer", "Viewpoint",
            # Publisher-specific labels (Nature/Cell/Science)
            "Brief Communication", "BriefCommunication",
            "News & Views", "NewsAndViews", "News and Views",
            "Research Highlight", "ResearchHighlight",
            "Q&A", "QandA", "Outlook", "Matter Arising", "MatterArising",
            "Resource",  # Nature uses this for tools/datasets, not primary research
            "Erratum",
        ]
        research_papers = []
        filtered_count = 0
        for p in unique_papers:
            is_research = True
            if p.article_type:
                for nrt in non_research_types:
                    if nrt.lower() in p.article_type.lower():
                        is_research = False
                        filtered_count += 1
                        break
            if is_research:
                research_papers.append(p)

        if filtered_count > 0:
            console.print(f"[yellow]Filtered out {filtered_count} non-research articles (Review, Perspective, etc.)[/yellow]")
        unique_papers = research_papers

        # Publisher-specific article type check (Nature uses dc.type meta tag)
        # PubMed often labels Nature's Comment/Brief Communication as just "Journal Article",
        # so we fetch the publisher page to detect the real type.
        from .search.article_type_checker import (
            detect_publisher_article_type,
            is_non_research_type,
        )

        verified = []
        publisher_filtered = 0
        for p in unique_papers:
            if p.doi and "10.1038/" in p.doi:
                pub_type = detect_publisher_article_type(p.doi, p.url)
                if pub_type:
                    if is_non_research_type(pub_type):
                        publisher_filtered += 1
                        console.print(f"[yellow]Excluded ({pub_type}): {p.title[:60]}...[/yellow]")
                        continue
                    # Update article_type with publisher's label for accuracy
                    p.article_type = pub_type
            verified.append(p)

        if publisher_filtered > 0:
            console.print(f"[yellow]Filtered out {publisher_filtered} non-research articles via publisher metadata[/yellow]")
        unique_papers = verified

        # Filter open access only (unless include_abstract_only is enabled)
        max_papers = self.config.search.max_papers
        if self.config.search.open_access_only and not self.config.search.include_abstract_only:
            open_access_papers = [p for p in unique_papers if p.is_open_access or p.pdf_url]
            console.print(f"[yellow]Open access only: {len(open_access_papers)} papers[/yellow]")
            unique_papers = open_access_papers

        # RSS candidates have not been through PubMed's organism/category/tissue
        # filter. Hold them to the same rules before they compete on IF.
        unique_papers = self._apply_target_filter_to_rss(unique_papers)

        # Rank by journal impact factor (highest first, newest first within a
        # journal) and keep the top max_papers. Previously the list order -
        # PubMed newest-first, then RSS - decided, so RSS never got a slot.
        from .search.journal_ranking import rank_by_impact_factor, build_if_table, impact_factor
        unique_papers = rank_by_impact_factor(
            unique_papers, self.config.search.journal_impact_factors
        )
        _if_table = build_if_table(self.config.search.journal_impact_factors)
        unknown = sorted({p.journal for p in unique_papers if impact_factor(p.journal, _if_table) == 0.0})
        if unknown:
            console.print(f"[yellow]No impact factor on file (ranked last): {', '.join(unknown)}[/yellow]")

        # Page-span check (Crossref). Cell Press Previews/Commentaries are
        # labeled plain "Journal Article" everywhere, but they are 2-3 printed
        # pages. Checked lazily in rank order so we only query as many DOIs as
        # we need (max_papers + a few reserves for the PDF-label check later).
        from .search.article_type_checker import (
            crossref_page_count, MAX_NON_RESEARCH_PAGES,
        )
        wanted = max_papers + 5
        checked = []
        for p in unique_papers:
            if len(checked) >= wanted:
                break
            pages = crossref_page_count(p.doi, mailto=self.env_config.pubmed_email) if p.doi else None
            if pages is not None and pages <= MAX_NON_RESEARCH_PAGES:
                console.print(f"[yellow]Excluded ({pages}-page piece, not a research article): {p.title[:60]}...[/yellow]")
                self._excluded_non_research.append(p)
                continue
            checked.append(p)
        unique_papers = checked

        # Limit to max_papers; keep the rest as reserves for backfilling when a
        # downloaded PDF turns out to be a non-research piece.
        self._reserve_papers = unique_papers[max_papers:]
        if len(unique_papers) > max_papers:
            unique_papers = unique_papers[:max_papers]
            console.print(f"[yellow]Limited to {max_papers} papers[/yellow]")

        # Log OA vs non-OA counts
        oa_count = len([p for p in unique_papers if p.is_open_access or p.pdf_url])
        non_oa_count = len(unique_papers) - oa_count
        if non_oa_count > 0:
            console.print(f"[yellow]Open access: {oa_count} | Abstract only: {non_oa_count}[/yellow]")

        return unique_papers

    _CANCER_RE = re.compile(
        r"cancer|tumou?r|carcinom|neoplas|oncolog|oncogen|leuka?emi|lymphoma|melanoma|"
        r"gliom|glioblastom|sarcoma|myeloma|metasta|malignan|blastoma", re.I)
    _HUMAN_RE = re.compile(
        r"\bhuman|patient|clinical|cohort|participant|individuals|donor|\bpeople\b|"
        r"\bwomen\b|\bmen\b|children|biops", re.I)
    _NONHUMAN_RE = re.compile(
        r"\bmice\b|\bmouse\b|murine|zebrafish|drosophila|\byeast\b|arabidopsis|"
        r"elegans|\brats?\b|bacteri|\bplants?\b", re.I)
    _TISSUE_WORDS = {
        "lung": r"lung|pulmonar|nsclc|sclc", "breast": r"breast",
        "colon": r"colon|colorectal|rectal|\bcrc\b", "stomach": r"gastric|stomach",
        "liver": r"liver|hepat", "pancreas": r"pancrea|pdac", "prostate": r"prostat",
        "brain": r"brain|gliom|glioblastom", "ovarian": r"ovar", "kidney": r"kidney|renal",
        "skin": r"skin|melanoma|cutaneous", "leukemia": r"leuka?emi", "lymphoma": r"lymphoma",
    }

    def _apply_target_filter_to_rss(self, papers: list[Paper]) -> list[Paper]:
        """Apply target_organism / human_category / cancer_tissues to RSS hits.

        PubMed hits already satisfy these through MeSH in the query. For an
        RSS hit, look it up in PubMed by DOI: if it has MeSH terms, ask PubMed
        whether it matches the same clause (exact, with MeSH explosion). If it
        is not indexed yet, fall back to a title/abstract word check. Also drops
        RSS items PubMed types as non-research (reviews etc.) and fills in a
        missing abstract from the PubMed record.
        """
        sc = self.config.search
        clause = self.pubmed_searcher.filter_clause(
            sc.target_organism, sc.human_category, sc.cancer_tissues)
        rss = [p for p in papers if p.source == PaperSource.RSS]
        if not rss:
            return papers

        records = self.pubmed_searcher.lookup_by_dois([p.doi.lower() for p in rss if p.doi])
        indexed = [r["pmid"] for r in records.values() if r["has_mesh"] and r["pmid"]]
        passing = self.pubmed_searcher.pmids_matching(indexed, clause) if clause else set(indexed)

        non_research = {"review", "systematic review", "meta-analysis", "editorial", "comment",
                        "letter", "news", "published erratum", "retraction of publication"}
        kept, dropped = [], 0
        for p in papers:
            if p.source != PaperSource.RSS:
                kept.append(p)
                continue
            rec = records.get((p.doi or "").lower())
            if rec and rec["abstract"] and len(rec["abstract"]) > len(p.abstract or ""):
                p.abstract = rec["abstract"]
            if rec and any(t.lower() in non_research for t in rec["pub_types"]):
                dropped += 1
                continue
            if rec and rec["has_mesh"]:
                ok = rec["pmid"] in passing
            else:
                ok = self._text_matches_target(p)
            if ok:
                kept.append(p)
            else:
                dropped += 1
        if dropped:
            console.print(f"[yellow]RSS: dropped {dropped} papers outside target organism/category or non-research[/yellow]")
        return kept

    def _text_matches_target(self, p: Paper) -> bool:
        sc = self.config.search
        text = f"{p.title} {p.abstract or ''}"
        orgs = set(sc.target_organism or [])
        if orgs == {"human"} and self._NONHUMAN_RE.search(text) and not self._HUMAN_RE.search(text):
            return False
        if orgs and "human" in orgs and sc.human_category:
            is_cancer = bool(self._CANCER_RE.search(text))
            cats = set(sc.human_category)
            if cats == {"cancer"} and not is_cancer:
                return False
            if cats == {"non-cancer"} and is_cancer:
                return False
        if sc.cancer_tissues and "cancer" in (sc.human_category or []):
            pats = [self._TISSUE_WORDS[t] for t in sc.cancer_tissues if t in self._TISSUE_WORDS]
            if pats and not re.search("|".join(pats), text, re.I):
                return False
        return True

    def _drop_non_research_pdfs(self, papers: list[Paper], max_papers: int) -> list[Paper]:
        """Remove papers whose PDF is labeled as a non-research piece; backfill."""
        from .search.article_type_checker import pdf_article_type_label

        def _label(p: Paper):
            return pdf_article_type_label(str(p.local_pdf_path)) if p.local_pdf_path else None

        kept = []
        for p in papers:
            label = _label(p)
            if label:
                console.print(f"[yellow]Excluded (PDF labeled '{label}', not a research article): {p.title[:60]}...[/yellow]")
                self._excluded_non_research.append(p)
            else:
                kept.append(p)

        while len(kept) < max_papers and self._reserve_papers:
            cand = self._reserve_papers.pop(0)
            console.print(f"[cyan]Backfilling with: {cand.title[:60]}...[/cyan]")
            self.download_papers([cand])
            label = _label(cand)
            if label:
                console.print(f"[yellow]Excluded (PDF labeled '{label}'): {cand.title[:60]}...[/yellow]")
                self._excluded_non_research.append(cand)
                continue
            kept.append(cand)

        return kept

    def download_papers(self, papers: list[Paper]) -> list[Paper]:
        """Download PDFs for open access papers (or non-OA if library proxy is set)."""
        console.print("[cyan]Downloading papers...[/cyan]")

        has_proxy = self.downloader.library_proxy is not None
        for paper in papers:
            # OA papers: always try. Non-OA papers: only try if library proxy
            # is configured (proxy is the only realistic way to get their PDF).
            if paper.is_open_access or paper.pdf_url:
                self.downloader.download(paper)
            elif has_proxy and paper.doi:
                self.downloader.download(paper)

        pdf_count = len([p for p in papers if p.local_pdf_path])
        console.print(f"[green]Downloaded {pdf_count} PDFs[/green]")

        return papers

    def process_papers(self, papers: list[Paper]) -> tuple[list[ProcessedPaper], dict, dict]:
        """Process papers with AI (summarize, translate).

        Content is fetched in this priority:
        1. Local PDF (if downloaded)
        2. Web-based content fetcher (PMC, bioRxiv, DOI)
        3. Abstract only (fallback)

        Returns:
            Tuple of (processed_papers, body_texts_dict, diagrams_dict)
        """
        processed = []
        body_texts = {}
        diagrams = {}

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:

            for i, paper in enumerate(papers, 1):
                task = progress.add_task(
                    f"Processing {i}/{len(papers)}: {paper.title[:40]}...",
                    total=None
                )

                # Space out requests: PMC/NCBI throttles rapid consecutive
                # requests with a reCAPTCHA interstitial, which returns 0
                # figures. A short sleep between papers keeps us under the
                # threshold. (First iteration skips the sleep.)
                if i > 1:
                    import time as _time
                    _time.sleep(5)

                # Initialize processing info for this paper
                proc_info = ProcessingInfo()

                # Fetch abstract from DOI if not available or too short (e.g., RSS source)
                if paper.doi and (not paper.abstract or len(paper.abstract) < 500):
                    fetched_abstract = self.content_fetcher.fetch_abstract_from_doi(paper.doi)
                    if fetched_abstract and len(fetched_abstract) > len(paper.abstract or ""):
                        paper.abstract = fetched_abstract
                        proc_info.add_note("DOI에서 abstract 추가 fetch")

                try:
                    body_text = ""
                    figures = []
                    figure_legends = []

                    # Always try to fetch full content. The old is_non_oa branch
                    # skipped fetch_content entirely for anything without a
                    # PMCID or local PDF — but Cell papers routinely land on
                    # PMC later, and content_fetcher already tries PMC → DOI →
                    # journal → PDF in order and falls through gracefully when
                    # none work. Skipping the whole thing meant papers like
                    # 2026-08-26 #4 (Cell, PMC-registered but no PMCID in RSS)
                    # were forced to Abstract Only for no reason.
                    if True:
                        # Method 1: Try web-based figure extraction first (more accurate)
                        console.print(f"[cyan]Fetching figures from web: {paper.title[:40]}...[/cyan]")
                        content = self.content_fetcher.fetch_content(paper)

                        if content.get("text"):
                            body_text = content.get("text", "")
                            proc_info.full_text_available = True
                            proc_info.abstract_only = False

                        figures = content.get("figures", [])
                        if figures:
                            proc_info.figures_extracted = True
                            proc_info.figures_source = content.get("source", "web")
                            proc_info.figures_count = len(figures)
                            proc_info.add_note(f"{proc_info.figures_source}에서 {len(figures)}개 Figure 추출")

                        if content.get("figure_legends"):
                            figure_legends_text = content.get("figure_legends", "")
                            for legend in figure_legends_text.split("\n\n"):
                                if legend.strip():
                                    match = re.match(
                                        r'((?:Extended Data |Supplementary )?Figure\s+S?\d+[A-Za-z]?):\s*(.+)',
                                        legend, re.DOTALL)
                                    if match:
                                        figure_legends.append({
                                            "figure_num": figure_key(match.group(1)),
                                            "legend": match.group(2).strip()
                                        })

                        # Method 2: Parse local PDF for text (not figures - web is more accurate)
                        if paper.local_pdf_path:
                            proc_info.pdf_downloaded = True
                            proc_info.add_note("PDF 다운로드 완료")

                            parsed = self.pdf_parser.parse_paper(paper, extract_figures=False)
                            pdf_text = parsed.get("text", "") or ""

                            # Take whichever source actually carries the paper.
                            # The web text is often just the landing page's
                            # abstract (Science Advances, 2026-09-23 #1: the
                            # summary had nothing from results/discussion even
                            # though the downloaded PDF held 110k chars with
                            # both sections). "Web first" made that PDF unused.
                            if pdf_text and len(pdf_text) > len(body_text) * 1.5:
                                if body_text:
                                    proc_info.add_note(
                                        f"PDF 본문 채택 ({len(pdf_text)}자 > 웹 {len(body_text)}자)"
                                    )
                                else:
                                    proc_info.add_note("PDF에서 본문 추출 완료")
                                body_text = pdf_text
                                proc_info.full_text_available = True
                                proc_info.abstract_only = False

                            if parsed.get("figure_legends"):
                                figure_legends.extend(parsed.get("figure_legends", []))
                        else:
                            proc_info.pdf_downloaded = False
                            proc_info.pdf_download_error = "PDF를 찾을 수 없음"

                        # Set final status if no figures extracted
                        if not figures:
                            proc_info.figures_extracted = False
                            if not proc_info.figures_error:
                                proc_info.figures_error = "Figure를 추출할 수 있는 소스가 없음"
                            proc_info.add_note("Figure 없음 - Abstract 기반 분석만 진행")

                        # Set abstract_only status if no body text
                        if not body_text:
                            proc_info.full_text_available = False
                            proc_info.abstract_only = True
                            proc_info.add_note("본문 없음 - Abstract만 분석")

                    # Store body text for figure explanation
                    paper_id = paper.doi or paper.title
                    body_texts[paper_id] = body_text

                    # Summarize (will use abstract-only prompt if no body_text)
                    summary = self.summarizer.summarize(paper, body_text)

                    # Translate abstract
                    translation = []
                    if self.config.ai.translate_abstract and paper.abstract:
                        translation = self.translator.translate(paper.abstract)

                    # Generate diagram if enabled
                    if self.config.ai.generate_summary_image:
                        diagram = self._generate_diagram(paper, summary)
                        if diagram:
                            diagrams[paper_id] = diagram

                    processed_paper = ProcessedPaper(
                        paper=paper,
                        summary_korean=summary,
                        abstract_translation=translation,
                        figures=figures,
                        llm_provider=self.config.ai.llm_provider,
                        processing_info=proc_info
                    )
                    processed.append(processed_paper)

                    # Log processing status
                    status_msg = proc_info.get_status_summary()
                    console.print(f"[green]Processed: {paper.title[:40]}...[/green]")
                    console.print(f"  [dim]{status_msg}[/dim]")

                except Exception as e:
                    console.print(f"[red]Error processing {paper.title[:40]}: {e}[/red]")
                    import traceback
                    traceback.print_exc()

                    # Create error processing info
                    error_info = ProcessingInfo()
                    error_info.add_note(f"처리 오류: {str(e)}")

                    # Add with minimal processing
                    processed.append(ProcessedPaper(
                        paper=paper,
                        summary_korean=f"(처리 오류 발생: {str(e)})",
                        abstract_translation=[],
                        figures=[],
                        processing_info=error_info
                    ))

                progress.update(task, completed=True)

        return processed, body_texts, diagrams

    def _generate_diagram(self, paper: Paper, summary: str) -> Optional[str]:
        """Generate a Mermaid diagram for the paper."""
        try:
            prompt = f"""Based on this paper summary, create a simple Mermaid flowchart diagram.

Paper Title: {paper.title}

Summary:
{summary}

RULES:
1. Start with 'flowchart TD' (top-down) or 'flowchart LR' (left-right)
2. Use simple node IDs like A, B, C, D, E
3. Node format: A[노드 텍스트]
4. Arrow format: A --> B (simple arrow) or A -->|라벨| B (with label)
5. Keep it simple: 4-6 nodes maximum
6. Use Korean for labels
7. Do NOT use special characters like &, --, or subgraphs
8. Do NOT include ```mermaid or ``` markers

Example:
flowchart TD
    A[입력 데이터] --> B[전처리]
    B --> C[분석]
    C --> D[결과]
"""
            diagram = self.llm_client.generate(prompt)

            # Clean up: extract Mermaid code from response
            diagram = diagram.strip()

            # If response contains code block markers, extract content between them
            code_block_match = re.search(r'```(?:mermaid)?\s*((?:flowchart|graph)[\s\S]*?)```', diagram, re.IGNORECASE)
            if code_block_match:
                diagram = code_block_match.group(1).strip()
            else:
                # No code block markers, try to find flowchart/graph directly
                flowchart_match = re.search(r'((?:flowchart|graph)\s+(?:TD|LR|TB|RL|BT)[\s\S]*?)(?:\n\n[A-Za-z]|$)', diagram, re.IGNORECASE)
                if flowchart_match:
                    diagram = flowchart_match.group(1).strip()
                else:
                    # Fallback: remove markdown markers at start/end
                    diagram = re.sub(r'^```(?:mermaid)?\s*', '', diagram)
                    diagram = re.sub(r'\s*```$', '', diagram)
                    diagram = diagram.strip()

            # Fix common Mermaid syntax issues
            # Fix: "A -- label --> B" to "A -->|label| B"
            diagram = re.sub(r'(\w+)\s*--\s*([^->\n]+)\s*-->\s*(\w+)', r'\1 -->|\2| \3', diagram)
            # Fix: "A & B --> C" to separate lines
            diagram = re.sub(r'(\w+)\s*&\s*(\w+)\s*-->\s*(\w+)', r'\1 --> \3\n    \2 --> \3', diagram)
            # Remove any remaining problematic characters
            diagram = diagram.replace('&', '')

            # Fix: Quote node text with spaces or special chars for Korean support
            def quote_node_text(match):
                prefix = match.group(1)  # Node ID and bracket type
                text = match.group(2)    # Node text
                suffix = match.group(3)  # Closing bracket
                # If text has spaces or special chars and not already quoted
                if ' ' in text and not (text.startswith('"') and text.endswith('"')):
                    text = f'"{text}"'
                return f'{prefix}{text}{suffix}'

            # Match node patterns: A[text], A{text}, A(text), A((text))
            diagram = re.sub(r'(\w+\[)([^\]]+)(\])', quote_node_text, diagram)
            diagram = re.sub(r'(\w+\{)([^\}]+)(\})', quote_node_text, diagram)
            diagram = re.sub(r'(\w+\()([^\)]+)(\))', quote_node_text, diagram)

            # Validate it's a mermaid diagram
            if 'flowchart' in diagram.lower() or 'graph' in diagram.lower():
                # Save to file
                paper_id = self._sanitize_filename(paper.title[:50])
                diagram_path = self.diagrams_dir / f"{paper_id}.md"
                with open(diagram_path, 'w', encoding='utf-8') as f:
                    f.write(f"# Diagram: {paper.title}\n\n```mermaid\n{diagram}\n```")

                console.print(f"[green]Generated diagram for: {paper.title[:40]}...[/green]")
                return diagram

        except Exception as e:
            console.print(f"[yellow]Diagram generation error: {e}[/yellow]")

        return None

    def _sanitize_filename(self, title: str) -> str:
        """Create safe filename from title."""
        safe = re.sub(r'[<>:"/\\|?*]', '', title)
        safe = re.sub(r'\s+', '_', safe)
        return safe[:50]

    def generate_figure_explanations(
        self,
        processed_papers: list[ProcessedPaper],
        body_texts: dict
    ) -> dict:
        """Generate figure explanations for papers."""
        explanations = {}

        if not self.config.ai.generate_summary_image:
            return explanations

        console.print("[cyan]Generating figure explanations...[/cyan]")

        for pp in processed_papers:
            paper_id = pp.paper.doi or pp.paper.title
            try:
                # Check if paper has figures
                has_figures = bool(pp.figures)

                # Extract figure legends from body text
                body_text = body_texts.get(paper_id, "")
                body_legends = []
                if body_text:
                    body_legends = self.figure_explanation_generator.extract_figure_legends(body_text)

                # Skip if no figures and no legends
                if not has_figures and not body_legends:
                    continue

                explanation = self.explain_figures(pp.paper, pp.summary_korean, pp.figures, body_legends)
                if not explanation:
                    continue
                explanations[paper_id] = explanation
                console.print(f"[green]Generated figure explanation for: {pp.paper.title[:40]}...[/green]")

            except Exception as e:
                console.print(f"[yellow]Figure explanation error: {e}[/yellow]")

        return explanations

    # Figures explained in one LLM call. A Nature paper can carry 5 main and 11
    # Extended Data figures; one reply for all of them runs into the output limit.
    FIGURES_PER_CALL = 8

    def explain_figures(self, paper, summary: str, figures: list, body_legends: list) -> str:
        """Explanation text for one paper's figures, or "" when there is nothing to explain.

        Legends come from the fetched figures' captions (PMC/journal page: the full
        <figcaption>, 1000-3000 chars) and, where a figure has none, from legends
        found in the body text. Figures are identified by key ("3", "E3", "S3"), so
        an Extended Data figure never takes the place of the main figure with the
        same number.
        """
        fetched_keys = {
            str(fig.get('figure_num', '?')) for fig in (figures or []) if isinstance(fig, dict)
        }
        legend_map = {}

        # First pass: body text legends (fallback). An Extended Data or
        # Supplementary legend is used only for a figure that was fetched: a
        # mention in running text ("see Extended Data Fig. 3.") also matches the
        # pattern and is not a legend.
        for l in body_legends or []:
            key = str(l['figure_num'])
            if not key:
                continue
            if figure_sort_key(key)[0] != 0 and key not in fetched_keys:
                continue
            legend_map[key] = l['legend']

        # Second pass: fetched captions override (higher quality, longer)
        for fig in figures or []:
            if isinstance(fig, dict) and fig.get('caption'):
                legend_map[str(fig.get('figure_num', '?'))] = fig['caption']

        # No legend → do NOT fabricate one. Skip entirely; the figure
        # section will still render the images with just a title placeholder.
        # (Previously we told the LLM to "guess based on the summary" which
        # is exactly the kind of hallucination we want to avoid.)
        if not legend_map:
            if figures:
                console.print(
                    f"[yellow]Skipping figure explanation for {paper.title[:40]}: "
                    f"no legend extracted from PMC/journal/body text[/yellow]"
                )
            return ""

        # Main figures first, then Extended Data, then Supplementary; each kind
        # in calls of at most FIGURES_PER_CALL figures.
        items = sorted(legend_map.items(), key=lambda kv: figure_sort_key(kv[0]))
        groups = []
        for item in items:
            kind = figure_sort_key(item[0])[0]
            if groups and groups[-1][0] == kind and len(groups[-1][1]) < self.FIGURES_PER_CALL:
                groups[-1][1].append(item)
            else:
                groups.append((kind, [item]))

        parts = []
        for _, group in groups:
            legend_text = "\n\n---\n\n".join(f"{figure_label(num)}: {text}" for num, text in group)
            part = self.figure_explanation_generator.generate_explanation(paper, summary, legend_text)
            if part and part.strip():
                parts.append(part.strip())
            else:
                # generate_explanation returns "" when the LLM replied with
                # meta-commentary instead of figure content. Don't store it
                # and don't log it as a success — the report would silently
                # show images with no text and this is the only place we'd
                # ever notice.
                console.print(
                    f"[yellow]Figure explanation came back EMPTY for {paper.title[:40]}... "
                    f"({figure_label(group[0][0])} ~ {figure_label(group[-1][0])}, legend was "
                    f"{len(legend_text)} chars) — these figures will render without text[/yellow]"
                )
        return "\n\n".join(parts)

    def _build_changelog(self) -> Optional[str]:
        """Build user-friendly changelog from pending commits saved by run_cron.sh."""
        from .ai.changelog_humanizer import (
            ChangelogHumanizer,
            load_pending_changelog,
            consume_pending_changelog,
        )

        pending_file = resolve_path("data/pending_changelog.txt", self.base_dir)
        commits = load_pending_changelog(pending_file)
        if not commits:
            return None

        try:
            humanizer = ChangelogHumanizer(self.llm_client)
            changelog = humanizer.humanize(commits)
        except Exception as e:
            console.print(f"[yellow]Changelog humanize failed: {e}[/yellow]")
            changelog = None

        # Always consume so we don't repeat the same changelog next run
        consume_pending_changelog(pending_file)
        return changelog

    def generate_output(
        self,
        processed_papers: list[ProcessedPaper],
        figure_explanations: dict,
        diagrams: dict
    ) -> dict:
        """Generate output files (PDF, HTML, Obsidian)."""
        result = {}

        # Build changelog from pending commits (cron writes data/pending_changelog.txt)
        changelog = self._build_changelog()
        if changelog:
            console.print("[cyan]최근 업데이트:[/cyan]")
            console.print(changelog)

        # Generate HTML (always, as fallback for PDF)
        console.print("[cyan]Generating HTML report...[/cyan]")
        try:
            html_path = self.pdf_generator.generate_html_file(
                processed_papers, figure_explanations, diagrams,
                changelog=changelog,
            )
            result["html"] = html_path
            console.print(f"[green]HTML: {html_path}[/green]")
        except Exception as e:
            console.print(f"[red]HTML error: {e}[/red]")

        # Generate PDF
        if self.config.output.pdf_report:
            console.print("[cyan]Generating PDF report...[/cyan]")
            try:
                pdf_path = self.pdf_generator.generate_pdf(
                    processed_papers, figure_explanations, diagrams,
                    changelog=changelog,
                )
                result["pdf"] = pdf_path
                console.print(f"[green]PDF: {pdf_path}[/green]")
            except Exception as e:
                console.print(f"[yellow]PDF generation failed (using HTML): {e}[/yellow]")

        # Send email
        if self.config.output.email.enabled and result.get("html"):
            console.print("[cyan]Sending email report...[/cyan]")
            try:
                from .output.email_sender import EmailSender
                smtp_email = self.env_config.smtp_email
                smtp_password = self.env_config.smtp_password
                if smtp_email and smtp_password:
                    sender = EmailSender(smtp_email, smtp_password)
                    to_email = self.config.output.email.to_email or smtp_email
                    sender.send_report(
                        to_email=to_email,
                        html_path=Path(result["html"]),
                        paper_count=len(processed_papers),
                        date_str=datetime.now().strftime("%Y-%m-%d"),
                    )
                else:
                    console.print("[yellow]Email: SMTP_EMAIL / SMTP_PASSWORD not set in .env[/yellow]")
            except Exception as e:
                console.print(f"[yellow]Email failed: {e}[/yellow]")

        # Send Slack DM
        if self.config.output.slack.enabled and result.get("html"):
            console.print("[cyan]Sending Slack DM...[/cyan]")
            try:
                from .output.slack_sender import SlackSender
                bot_token = self.env_config.slack_bot_token
                user_email = self.env_config.slack_user_email
                if bot_token and user_email:
                    slack = SlackSender(bot_token, user_email)
                    slack.send_report(
                        html_path=Path(result["html"]),
                        paper_count=len(processed_papers),
                        date_str=datetime.now().strftime("%Y-%m-%d"),
                        changelog=changelog,
                    )
                else:
                    console.print("[yellow]Slack: SLACK_BOT_TOKEN / SLACK_USER_EMAIL not set in .env[/yellow]")
            except Exception as e:
                console.print(f"[yellow]Slack failed: {e}[/yellow]")

        # Generate Obsidian notes
        if self.obsidian_exporter:
            console.print("[cyan]Exporting to Obsidian...[/cyan]")
            try:
                obsidian_result = self.obsidian_exporter.export_all(
                    processed_papers,
                    figure_explanations,
                    create_digest=True
                )
                result["obsidian"] = obsidian_result
                console.print(f"[green]Obsidian: {len(obsidian_result['paper_paths'])} notes[/green]")
            except Exception as e:
                console.print(f"[red]Obsidian error: {e}[/red]")

        return result

    def save_to_history(self, papers: list[Paper]):
        """Save processed papers to history."""
        self.dedup_checker.save_to_history(papers)
        console.print(f"[green]Saved {len(papers)} papers to history[/green]")

    def run(self) -> dict:
        """Run the complete pipeline."""
        console.print("[bold blue]Paper Digest Pipeline[/bold blue]")
        console.print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        console.print("=" * 50)

        max_papers = self.config.search.max_papers
        base_days = self.config.search.days_lookback

        # 1. Search + Filter (expand search range if not enough open access papers)
        all_papers = self.search_papers()
        if not all_papers:
            console.print("[yellow]No papers found![/yellow]")
            return {"papers": 0}

        papers = self.filter_papers(all_papers)

        # If open_access_only and not enough papers, expand search range
        if self.config.search.open_access_only and len(papers) < max_papers:
            for extra_days in [base_days * 2, base_days * 4]:
                if len(papers) >= max_papers:
                    break
                console.print(f"[yellow]Open access papers ({len(papers)}/{max_papers}) 부족 → 검색 범위를 {extra_days}일로 확장[/yellow]")
                all_papers = self.search_papers(days_lookback_override=extra_days)
                papers = self.filter_papers(all_papers)

        if not papers:
            console.print("[yellow]No new papers after filtering![/yellow]")
            return {"papers": 0}

        if len(papers) < max_papers:
            console.print(f"[yellow]Found {len(papers)} papers (requested {max_papers}). Consider adding more keywords or journals in config.[/yellow]")

        # Display found papers
        table = Table(title="Found Papers")
        table.add_column("No", style="cyan")
        table.add_column("Title", style="white")
        table.add_column("Journal", style="green")
        table.add_column("Type", style="magenta")
        for i, p in enumerate(papers, 1):
            access_type = "OA" if (p.is_open_access or p.pdf_url) else "Abstract"
            table.add_row(str(i), p.title[:60] + "...", p.journal, access_type)
        console.print(table)

        # 3. Download
        papers = self.download_papers(papers)

        # 3b. Drop non-research pieces that only reveal themselves in the PDF
        # (Cell Press prints "Preview"/"Commentary" atop page 1) and backfill
        # from the reserve list so the report still has max_papers entries.
        papers = self._drop_non_research_pdfs(papers, max_papers)

        # Remember every excluded piece so next week's search skips it.
        if self._excluded_non_research:
            seen = set()
            excluded = [p for p in self._excluded_non_research
                        if not ((p.doi or p.title) in seen or seen.add(p.doi or p.title))]
            self.dedup_checker.save_to_history(excluded)

        # 4. Process with AI
        processed, body_texts, diagrams = self.process_papers(papers)

        # 5. Generate figure explanations
        figure_explanations = self.generate_figure_explanations(processed, body_texts)

        # 6. Generate output
        output = self.generate_output(processed, figure_explanations, diagrams)

        # 7. Save to history
        self.save_to_history(papers)

        console.print("=" * 50)
        console.print("[bold green]Pipeline completed![/bold green]")

        return {
            "papers": len(papers),
            "output": output
        }


# CLI
@click.command()
@click.option(
    '--config', '-c',
    default='config/config.yaml',
    help='Configuration file path'
)
@click.option(
    '--max-papers', '-n',
    type=int,
    default=None,
    help='Override max papers to process'
)
@click.option(
    '--days', '-d',
    type=int,
    default=None,
    help='Override days to look back'
)
@click.option(
    '--no-pdf',
    is_flag=True,
    help='Skip PDF report generation'
)
@click.option(
    '--no-obsidian',
    is_flag=True,
    help='Skip Obsidian export'
)
@click.option(
    '--dry-run',
    is_flag=True,
    help='Search only, do not process'
)
@click.option(
    '--open-access-only',
    is_flag=True,
    help='Only process open access papers (with PDFs)'
)
def main(config, max_papers, days, no_pdf, no_obsidian, dry_run, open_access_only):
    """Automatic Paper Scraping AI Agent."""
    try:
        # Load configuration
        config_path = Path(config)
        if not config_path.exists():
            console.print(f"[red]Config file not found: {config}[/red]")
            console.print("Creating default config...")
            from .config import AppConfig
            default_config = AppConfig()
            config_path.parent.mkdir(parents=True, exist_ok=True)
            default_config.to_yaml(config_path)

        app_config, env_config = load_config(config_path)

        # Override settings
        if max_papers:
            app_config.search.max_papers = max_papers
        if days:
            app_config.search.days_lookback = days
        if no_pdf:
            app_config.output.pdf_report = False
        if no_obsidian:
            app_config.output.obsidian.enabled = False
        if open_access_only:
            app_config.search.open_access_only = True
        # .env OUTPUT_DIR overrides config output_dir
        if env_config.output_dir:
            app_config.output.output_dir = env_config.output_dir

        # Check API keys (skip for dry-run, ollama)
        if not dry_run and app_config.ai.llm_provider not in ("ollama",):
            provider = app_config.ai.llm_provider
            if provider == "claude" and not env_config.anthropic_api_key:
                console.print("[red]Error: ANTHROPIC_API_KEY required for Claude![/red]")
                sys.exit(1)
            elif provider == "openai" and not env_config.openai_api_key:
                console.print("[red]Error: OPENAI_API_KEY required for OpenAI![/red]")
                sys.exit(1)
            elif provider == "gemini" and not env_config.google_api_key:
                console.print("[red]Error: GOOGLE_API_KEY required for Gemini![/red]")
                sys.exit(1)

        # Initialize and run pipeline
        base_dir = config_path.parent.parent  # Assume config is in config/
        pipeline = PaperDigestPipeline(app_config, env_config, base_dir)

        if dry_run:
            papers = pipeline.search_papers()
            papers = pipeline.filter_papers(papers)
            console.print(f"\n[yellow]Dry run: Would process {len(papers)} papers[/yellow]")
            return

        result = pipeline.run()
        console.print(f"\n[bold]Result: Processed {result['papers']} papers[/bold]")

    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
