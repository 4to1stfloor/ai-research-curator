"""Fetch paper content and figures from various sources."""

import re
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from ..models import Paper
from .figure_labels import figure_key, figure_label, figure_sort_key


class FigureFetcher:
    """Fetch figures from various paper sources."""

    def __init__(self, figures_dir: str | Path, timeout: int = 30):
        """
        Initialize figure fetcher.

        Args:
            figures_dir: Directory to save downloaded figures
            timeout: Request timeout in seconds
        """
        self.figures_dir = Path(figures_dir)
        self.figures_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        })

    def _sanitize_filename(self, title: str) -> str:
        """Create safe filename from title."""
        safe = re.sub(r'[<>:"/\\|?*]', '', title)
        safe = re.sub(r'\s+', '_', safe)
        return safe[:50]

    def _download_image(self, url: str, filepath: Path) -> bool:
        """Download an image from URL."""
        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()

            content_type = response.headers.get('content-type', '')
            if 'image' not in content_type and 'octet-stream' not in content_type:
                return False

            with open(filepath, 'wb') as f:
                f.write(response.content)

            # Verify it's a valid image (check magic bytes)
            with open(filepath, 'rb') as f:
                header = f.read(8)
                # PNG, JPEG, GIF, WebP signatures
                valid_signatures = [
                    b'\x89PNG',  # PNG
                    b'\xff\xd8\xff',  # JPEG
                    b'GIF8',  # GIF
                    b'RIFF',  # WebP
                ]
                if not any(header.startswith(sig) for sig in valid_signatures):
                    filepath.unlink()
                    return False

            return True
        except Exception as e:
            print(f"[FigureFetcher] Download error: {e}")
            if filepath.exists():
                filepath.unlink()
            return False

    def fetch_from_pmc(self, pmcid: str, paper_title: str) -> list[dict]:
        """
        Fetch figures from PMC (PubMed Central).

        PMC provides figures directly on the article page.

        Args:
            pmcid: PMC ID (e.g., "PMC11839351")
            paper_title: Paper title for naming

        Returns:
            List of {figure_num, path, caption}
        """
        figures = []
        paper_id = self._sanitize_filename(paper_title)
        paper_dir = self.figures_dir / paper_id
        paper_dir.mkdir(exist_ok=True)

        try:
            # PMC article page
            url = f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}/"
            print(f"[PMC] Fetching figures from: {url}")

            # NCBI throttles clients that request many pages in quick succession
            # and starts returning a reCAPTCHA interstitial (~20 KB, no figures).
            # Detect it and retry with exponential backoff. The block typically
            # lifts within a few minutes.
            html_text = None
            for attempt in range(3):
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                text = response.text
                looks_like_captcha = (
                    len(text) < 50000
                    and ('reCAPTCHA' in text or 'Checking your browser' in text)
                )
                if not looks_like_captcha:
                    html_text = text
                    break
                wait_s = 30 * (attempt + 1)  # 30s, 60s, 90s
                print(f"[PMC] reCAPTCHA interstitial detected (attempt {attempt + 1}/3), waiting {wait_s}s")
                time.sleep(wait_s)

            if html_text is None:
                print(f"[PMC] Blocked by reCAPTCHA after retries, giving up on {pmcid}")
                return figures

            soup = BeautifulSoup(html_text, 'html.parser')

            # Find figure elements
            # PMC uses <figure> elements or <div class="fig">
            figure_elements = soup.find_all(['figure', 'div'], class_=re.compile(r'fig'))

            # Track seen figure numbers and URLs to avoid duplicates
            seen_fig_nums = set()
            seen_urls = set()

            for i, fig_elem in enumerate(figure_elements, 1):
                try:
                    # Find image
                    img = fig_elem.find('img')
                    if not img:
                        continue

                    img_src = img.get('src') or img.get('data-src')
                    if not img_src:
                        continue

                    # Make absolute URL
                    if img_src.startswith('//'):
                        img_src = 'https:' + img_src
                    elif img_src.startswith('/'):
                        img_src = 'https://www.ncbi.nlm.nih.gov' + img_src

                    # Skip duplicate URLs
                    if img_src in seen_urls:
                        continue
                    seen_urls.add(img_src)

                    # Get figure title (e.g., "Fig. 1. PARP2 expression in ...")
                    title_elem = fig_elem.find(['h4', 'h5', 'h3'], class_=re.compile(r'obj_head|fig.?head|label'))
                    title_text = title_elem.get_text(strip=True) if title_elem else ""

                    # Get figure caption — try multiple PMC layouts:
                    # 1. <figcaption> with no class (current PMC structure)
                    # 2. <figcaption> or <div> with class "caption"
                    # 3. Old PMC structure with <div class="fig-caption">
                    caption_elem = fig_elem.find('figcaption')
                    if not caption_elem:
                        caption_elem = fig_elem.find(['div', 'section'], class_=re.compile(r'caption|fig-caption|description'))
                    caption_body = caption_elem.get_text(separator=' ', strip=True) if caption_elem else ""

                    # Combine title and description for full legend
                    caption_parts = [p for p in (title_text, caption_body) if p]
                    caption = " ".join(caption_parts)

                    # Which figure this is, from the title first, then caption/element.
                    # "Extended Data Fig. 3" is not "Fig. 3": figure_key tells them
                    # apart ("E3" vs "3"), so neither is dropped as a duplicate.
                    fig_num = figure_key(title_text or caption or str(fig_elem)) or str(i)

                    # Skip duplicate figure numbers
                    if fig_num in seen_fig_nums:
                        continue
                    seen_fig_nums.add(fig_num)

                    # Download figure
                    ext = Path(urlparse(img_src).path).suffix or '.jpg'
                    filename = f"fig_{fig_num}{ext}"
                    filepath = paper_dir / filename

                    if self._download_image(img_src, filepath):
                        figures.append({
                            "figure_num": fig_num,
                            "path": str(filepath),
                            "caption": caption[:6000],
                            "url": img_src
                        })
                        print(f"[PMC] Downloaded {figure_label(fig_num)}")

                    time.sleep(0.3)  # Rate limiting

                except Exception as e:
                    print(f"[PMC] Error processing figure: {e}")
                    continue

            # PMC places each Extended Data figure next to the main figure that
            # cites it. Show main figures first, then Extended Data.
            figures.sort(key=lambda f: figure_sort_key(f["figure_num"]))

        except Exception as e:
            print(f"[PMC] Error fetching from PMC: {e}")

        return figures

    def fetch_from_biorxiv(self, doi: str, paper_title: str) -> list[dict]:
        """
        Fetch figures from bioRxiv/medRxiv.

        bioRxiv provides figure images on the article page.

        Args:
            doi: DOI (e.g., "10.1101/2023.10.25.564058")
            paper_title: Paper title for naming

        Returns:
            List of {figure_num, path, caption}
        """
        figures = []
        paper_id = self._sanitize_filename(paper_title)
        paper_dir = self.figures_dir / paper_id
        paper_dir.mkdir(exist_ok=True)

        # Try both bioRxiv and medRxiv
        base_urls = [
            f"https://www.biorxiv.org/content/{doi}",
            f"https://www.medrxiv.org/content/{doi}"
        ]

        for base_url in base_urls:
            try:
                # Use the .full version which has all figures
                url = f"{base_url}.full"
                print(f"[bioRxiv] Fetching figures from: {url}")

                response = self.session.get(url, timeout=self.timeout)
                if response.status_code == 403:
                    print(f"[bioRxiv] Access denied (Cloudflare), trying API...")
                    continue
                response.raise_for_status()

                soup = BeautifulSoup(response.text, 'html.parser')

                # bioRxiv uses <div class="fig"> for figures
                figure_divs = soup.find_all('div', class_='fig')

                for i, fig_div in enumerate(figure_divs, 1):
                    try:
                        # Find image link or img
                        img_link = fig_div.find('a', class_='fig-inline-img-wrapper')
                        if img_link:
                            img_src = img_link.get('href')
                        else:
                            img = fig_div.find('img')
                            img_src = img.get('src') if img else None

                        if not img_src:
                            continue

                        # Make absolute URL
                        if img_src.startswith('/'):
                            parsed = urlparse(base_url)
                            img_src = f"{parsed.scheme}://{parsed.netloc}{img_src}"

                        # Get figure caption
                        caption_elem = fig_div.find('div', class_='fig-caption')
                        caption = caption_elem.get_text(strip=True) if caption_elem else ""

                        # Which figure this is (main, Extended Data or Supplementary)
                        fig_num = figure_key(caption or str(fig_div)) or str(i)

                        # Download figure
                        ext = Path(urlparse(img_src).path).suffix or '.jpg'
                        filename = f"fig_{fig_num}{ext}"
                        filepath = paper_dir / filename

                        if self._download_image(img_src, filepath):
                            figures.append({
                                "figure_num": fig_num,
                                "path": str(filepath),
                                "caption": caption[:6000],
                                "url": img_src
                            })
                            print(f"[bioRxiv] Downloaded {figure_label(fig_num)}")

                        time.sleep(0.3)

                    except Exception as e:
                        print(f"[bioRxiv] Error processing figure: {e}")
                        continue

                if figures:
                    break  # Found figures, don't try other URLs

            except requests.exceptions.RequestException as e:
                print(f"[bioRxiv] Request error: {e}")
                continue

        return figures

    def fetch_from_doi(self, doi: str, paper_title: str) -> list[dict]:
        """
        Fetch figures by resolving DOI to publisher page.

        Args:
            doi: Paper DOI
            paper_title: Paper title for naming

        Returns:
            List of {figure_num, path, caption}
        """
        # Remove 'doi:' prefix if present
        if doi and doi.startswith('doi:'):
            doi = doi[4:]

        figures = []
        paper_id = self._sanitize_filename(paper_title)
        paper_dir = self.figures_dir / paper_id
        paper_dir.mkdir(exist_ok=True)

        try:
            # Resolve DOI with shorter timeout
            doi_url = f"https://doi.org/{doi}"
            print(f"[DOI] Resolving: {doi_url}")

            response = self.session.get(doi_url, timeout=15, allow_redirects=True)
            response.raise_for_status()

            final_url = response.url
            print(f"[DOI] Redirected to: {final_url}")

            soup = BeautifulSoup(response.text, 'html.parser')

            # Generic figure extraction
            # Look for common figure patterns across publishers
            figure_containers = []

            # Method 1: figure tags with data-test='figure' (Nature/Springer)
            data_test_figures = soup.find_all(attrs={'data-test': 'figure'})
            figure_containers.extend(data_test_figures)

            # Method 2: figure tags (generic)
            figure_tags = soup.find_all('figure')
            for fig in figure_tags:
                if fig not in figure_containers:
                    figure_containers.append(fig)

            # Method 3: divs with figure-related classes
            class_figures = soup.find_all(['div'], class_=re.compile(
                r'fig|figure|image-container|article-fig', re.IGNORECASE
            ))
            for fig in class_figures:
                if fig not in figure_containers:
                    figure_containers.append(fig)

            # Track seen figures to avoid duplicates
            seen_fig_nums = set()
            seen_urls = set()

            for i, container in enumerate(figure_containers[:30], 1):  # Limit to 30 containers (main + Extended Data)
                try:
                    img = container.find('img')
                    if not img:
                        continue

                    img_src = img.get('src') or img.get('data-src') or img.get('data-lazy-src')
                    if not img_src:
                        continue

                    # Skip small images (icons, logos)
                    width = img.get('width', '0')
                    height = img.get('height', '0')
                    try:
                        if int(width) < 100 or int(height) < 100:
                            continue
                    except (ValueError, TypeError):
                        pass

                    # Make absolute URL
                    if img_src.startswith('//'):
                        img_src = 'https:' + img_src
                    elif img_src.startswith('/'):
                        parsed = urlparse(final_url)
                        img_src = f"{parsed.scheme}://{parsed.netloc}{img_src}"

                    # Skip if URL already processed
                    if img_src in seen_urls:
                        continue
                    seen_urls.add(img_src)

                    # Get caption — try figcaption (no class needed), then div-with-caption-class
                    caption_elem = container.find('figcaption')
                    if not caption_elem:
                        caption_elem = container.find(['div', 'section'], class_=re.compile(r'caption', re.IGNORECASE))
                    caption = caption_elem.get_text(separator=' ', strip=True) if caption_elem else ""

                    # Which figure this is (main, Extended Data or Supplementary)
                    fig_num = figure_key(caption or img.get('alt', '')) or str(i)

                    # Nature papers: landing-page figcaption only has the title, not panel-
                    # by-panel body. Fetch the dedicated /figures/N page which has the full
                    # <div data-test="bottom-caption">.
                    if 'nature.com' in final_url and fig_num.isdigit():
                        try:
                            fig_page_url = re.sub(r'/articles/([^/]+).*', rf'/articles/\1/figures/{fig_num}', final_url)
                            fp = self.session.get(fig_page_url, timeout=self.timeout)
                            if fp.status_code == 200:
                                fs = BeautifulSoup(fp.text, 'html.parser')
                                nature_cap = fs.find('div', attrs={'data-test': 'bottom-caption'})
                                if nature_cap:
                                    body = nature_cap.get_text(separator=' ', strip=True)
                                    if body and len(body) > len(caption):
                                        caption = f"{caption} {body}".strip() if caption else body
                        except Exception:
                            pass

                    # Skip if figure number already processed
                    if fig_num in seen_fig_nums:
                        continue
                    seen_fig_nums.add(fig_num)

                    # Download
                    ext = Path(urlparse(img_src).path).suffix or '.jpg'
                    filename = f"fig_{fig_num}{ext}"
                    filepath = paper_dir / filename

                    if self._download_image(img_src, filepath):
                        figures.append({
                            "figure_num": fig_num,
                            "path": str(filepath),
                            "caption": caption[:6000],
                            "url": img_src
                        })
                        print(f"[DOI] Downloaded {figure_label(fig_num)}")

                    time.sleep(0.3)

                except Exception as e:
                    print(f"[DOI] Error processing figure: {e}")
                    continue

            figures.sort(key=lambda f: figure_sort_key(f["figure_num"]))

        except Exception as e:
            print(f"[DOI] Error: {e}")

        return figures

    @staticmethod
    def _figure_clip_rect(page, caption_char_offset: int, fitz):
        """Bounding rect of the figure body on a caption-bearing page.

        Takes the union of raster images and vector drawings, excluding the
        header band (top ~8% of the page — publisher logo / running title),
        the footer band (bottom ~5% — page number), and the caption text block
        itself. Returns None (→ full page) if nothing usable is found, so the
        caller degrades to the previous whole-page behaviour instead of
        producing an empty crop.
        """
        try:
            W, H = page.rect.width, page.rect.height
            footer_y = H * 0.95
            # Header band = just below the running-head text, wherever it is.
            # A fixed 8% band cut off eLife figures that start at y=60 of 792
            # (2026-10-14), turning every eLife figure into a whole page.
            # Running heads START in the top 10% and stay short; CellPress's
            # "Article" head runs y=49..82 of 783, i.e. it ends past 10%.
            head_blocks = [b for b in page.get_text("blocks")
                           if b[1] < H * 0.1 and b[3] < H * 0.15]
            header_y = (max(b[3] for b in head_blocks) + 2) if head_blocks else H * 0.04
            top_edge = H * 0.02  # decorative bars hanging from the page top

            # Locate the caption block so we know which side of it the figure is on.
            caption_rect = None
            text = page.get_text()
            cap_prefix = text[caption_char_offset:caption_char_offset + 40].strip()[:25]
            for b in page.get_text("blocks"):
                bt = (b[4] or "").strip().replace("\n", " ")
                if cap_prefix and bt.startswith(cap_prefix[:15]):
                    caption_rect = fitz.Rect(b[0], b[1], b[2], b[3])
                    break

            # Exclude anything that *starts* inside the header or footer band.
            # Publisher running-heads often include a tall colour bar hanging
            # from y=0 down past the band boundary; testing "entirely above the
            # band" let it through and dragged the crop up to the page top.
            def _in_margin(r):
                return (r.y0 < top_edge          # hangs from the page top (CellPress bar)
                        or r.y1 <= header_y      # sits inside the running head
                        or r.y0 >= footer_y)     # page number / footer

            rects = []
            for info in page.get_image_info():
                r = fitz.Rect(info["bbox"])
                if _in_margin(r):
                    continue
                if r.width < 8 or r.height < 8:
                    continue
                rects.append(r)
            for d in page.get_drawings():
                r = d.get("rect")
                if r is None or r.is_empty:
                    continue
                if _in_margin(r):
                    continue
                # Ignore the caption's own rules/underlines if any
                if caption_rect is not None and r.intersects(caption_rect) and r.height < 3:
                    continue
                rects.append(r)

            if not rects:
                return None

            union = rects[0]
            for r in rects[1:]:
                union = union | r

            # Keep only the side of the caption that holds the figure body.
            if caption_rect is not None:
                if caption_rect.y0 >= union.y0 + (union.height * 0.5):
                    union.y1 = min(union.y1, caption_rect.y0 - 4)   # caption below figure
                else:
                    union.y0 = max(union.y0, caption_rect.y1 + 4)   # caption above figure

            pad = 6
            union = fitz.Rect(
                max(0, union.x0 - pad), max(0, union.y0 - pad),
                min(W, union.x1 + pad), min(H, union.y1 + pad),
            )
            # Sanity: reject degenerate crops (e.g. only a tiny icon survived).
            if union.width < W * 0.3 or union.height < H * 0.15:
                return None
            return union
        except Exception:
            return None

    def fetch_from_pdf(self, pdf_path: str, paper_title: str) -> list[dict]:
        """
        Extract figures from a downloaded PDF by rendering pages that contain
        figure captions.

        Rationale: previous implementation used PyMuPDF's `get_images()`, which
        pulls every embedded image. On journals like eLife each panel is embedded
        as a separate image, so Figure 1D would show up as our "Figure 1" and
        two sub-panels of Figure 6A would become "Figure 2/3". Rendering the
        whole page that carries the "Fig. N" caption preserves the composite
        layout as the reader sees it.

        Args:
            pdf_path: Path to the PDF file
            paper_title: Paper title for naming

        Returns:
            List of {figure_num, path, caption}
        """
        figures = []
        paper_id = self._sanitize_filename(paper_title)
        paper_dir = self.figures_dir / paper_id
        paper_dir.mkdir(exist_ok=True)

        try:
            import fitz  # PyMuPDF
        except ImportError:
            print("[PDF] PyMuPDF not installed. Run: pip install pymupdf")
            return figures

        try:
            print(f"[PDF] Rendering figures from: {pdf_path}")
            doc = fitz.open(pdf_path)

            # Find pages that carry a figure caption. Caption typically starts
            # with "Fig. N." or "Figure N." at the beginning of a line.
            caption_re = re.compile(
                r'(?:^|\n)\s*(?:Fig\.?|Figure)\s+(\d+)[.:]?\s+([^\n]{20,})',
                re.MULTILINE,
            )

            # Group hits by figure number so we don't double-render a figure
            # whose caption spans two pages.
            seen_fig_nums = set()

            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text()
                if not text:
                    continue

                # Skip pages that don't have any images (pure text pages,
                # references, etc.). This filters out reference lists that
                # accidentally mention "Fig. N."
                if not page.get_images(full=True):
                    continue

                match = caption_re.search(text)
                if not match:
                    continue

                fig_num = match.group(1)
                caption_snippet = match.group(2).strip()

                if fig_num in seen_fig_nums:
                    continue
                seen_fig_nums.add(fig_num)

                # Crop to the figure itself rather than the whole page: drop the
                # publisher header, the caption block, and the footer, keeping
                # the union bbox of raster images + vector drawings in between.
                # Falls back to the full page if geometry can't be worked out.
                clip = self._figure_clip_rect(page, match.start(), fitz)

                # Render at 2× resolution — high enough for the HTML report
                # without exploding file size.
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip)
                filename = f"fig_{fig_num}.png"
                filepath = paper_dir / filename
                pix.save(str(filepath))

                # Grab the full caption chunk (up to ~3000 chars) so the LLM
                # has something to translate later.
                cap_start = match.start()
                caption = text[cap_start:cap_start + 3000].strip()

                figures.append({
                    "figure_num": fig_num,
                    "path": str(filepath),
                    "caption": caption,
                    "source": "pdf",
                })
                print(f"[PDF] Rendered Figure {fig_num} from page {page_num + 1}")

                if len(figures) >= 15:
                    break

            doc.close()
            # Sort by numeric figure number for stable ordering
            figures.sort(key=lambda f: int(f["figure_num"]))
            print(f"[PDF] Rendered {len(figures)} figures from PDF")

        except Exception as e:
            print(f"[PDF] Error processing PDF: {e}")

        return figures


class PaperContentFetcher:
    """Fetch paper content (text and figures) from various sources."""

    def __init__(self, figures_dir: str | Path, timeout: int = 30):
        """
        Initialize content fetcher.

        Args:
            figures_dir: Directory to save downloaded figures
            timeout: Request timeout in seconds
        """
        self.figures_dir = Path(figures_dir)
        self.figures_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.figure_fetcher = FigureFetcher(figures_dir, timeout)

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })

    def fetch_content(self, paper: Paper) -> dict:
        """
        Fetch paper content and figures.

        Priority for figures (tries each until successful):
        1. PMC (if PMCID available)
        2. bioRxiv/medRxiv (if 10.1101 DOI)
        3. DOI resolution (for other publishers)
        4. Journal-specific extraction

        Args:
            paper: Paper object

        Returns:
            dict with keys: 'text' (content), 'figures' (list of figure dicts), 'source'
        """
        text = ""
        figures = []
        source = "unknown"

        # Extract DOI from URL if not available
        if not paper.doi and paper.url:
            extracted_doi = self._extract_doi_from_url(paper.url)
            if extracted_doi:
                paper.doi = extracted_doi
                print(f"[ContentFetcher] Extracted DOI from URL: {extracted_doi}")

        # Try to get PMCID from DOI if not available
        if not paper.pmcid and paper.doi:
            pmcid = self._doi_to_pmcid(paper.doi)
            if pmcid:
                paper.pmcid = pmcid
                print(f"[ContentFetcher] Found PMCID from DOI: {pmcid}")

        # Method 1: Try PMC first (most reliable for open access)
        if paper.pmcid:
            print(f"[ContentFetcher] Trying PMC source: {paper.pmcid}")
            figures = self.figure_fetcher.fetch_from_pmc(paper.pmcid, paper.title)
            if figures:
                source = "pmc"

        # Method 2: Try bioRxiv/medRxiv
        if not figures and paper.doi and "10.1101" in paper.doi:
            print(f"[ContentFetcher] Trying bioRxiv source: {paper.doi}")
            figures = self.figure_fetcher.fetch_from_biorxiv(paper.doi, paper.title)
            if figures:
                source = "biorxiv"

        # Method 3: Try DOI resolution (publisher page)
        if not figures and paper.doi:
            print(f"[ContentFetcher] Trying DOI source: {paper.doi}")
            figures = self.figure_fetcher.fetch_from_doi(paper.doi, paper.title)
            if figures:
                source = "doi"

        # Method 4: Try journal-specific extraction (PLOS, etc.)
        if not figures and paper.doi:
            figures = self._fetch_from_journal_specific(paper)
            if figures:
                source = "journal"

        # Method 5: Last-resort PDF page rendering. Uses the "Fig. N" caption
        # in the PDF text to identify which pages carry figures, then renders
        # the whole page (preserving multi-panel composite layout). Much safer
        # than the old embedded-image extraction which split panels apart.
        if not figures and paper.local_pdf_path:
            print(f"[ContentFetcher] Trying PDF page rendering: {paper.local_pdf_path}")
            figures = self.figure_fetcher.fetch_from_pdf(paper.local_pdf_path, paper.title)
            if figures:
                source = "pdf"

        # No body text comes from these web sources: figures only. This used
        # to return the abstract as "text", which main.py then treated as the
        # full text - so a paper whose PDF could not be obtained was neither
        # summarized from its body nor badged "Abstract Only" (2026-10-14 #1,
        # NAR). Leave it empty; main.py takes the body from the PDF, and falls
        # back to the abstract-only prompt and badge when there is none.

        return {
            "text": text,
            "figures": figures,
            "figure_legends": self._extract_figure_legends(figures),
            "source": source
        }

    def _doi_to_pmcid(self, doi: str) -> Optional[str]:
        """
        Convert DOI to PMCID using NCBI ID Converter API.

        Many Nature, Science, Cell papers are available in PMC.
        This allows us to get figures from PMC even without PMCID in RSS.

        Args:
            doi: Paper DOI

        Returns:
            PMCID if found, None otherwise
        """
        if not doi:
            return None

        # Remove 'doi:' prefix if present
        if doi.startswith('doi:'):
            doi = doi[4:]

        try:
            # NCBI ID Converter API
            api_url = f"https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/?ids={doi}&format=json"
            print(f"[ContentFetcher] Looking up PMCID for DOI: {doi}")

            response = self.session.get(api_url, timeout=10)
            response.raise_for_status()

            data = response.json()

            # Response format: {"status": "ok", "records": [{"doi": "...", "pmcid": "PMC..."}]}
            if data.get('status') == 'ok' and data.get('records'):
                record = data['records'][0]
                pmcid = record.get('pmcid')
                if pmcid:
                    print(f"[ContentFetcher] Found PMCID: {pmcid}")
                    return pmcid
                else:
                    print(f"[ContentFetcher] No PMCID found for DOI (paper not in PMC)")

        except Exception as e:
            print(f"[ContentFetcher] PMCID lookup failed: {e}")

        return None

    def _extract_doi_from_url(self, url: str) -> Optional[str]:
        """
        Extract DOI from paper URL.

        Args:
            url: Paper URL

        Returns:
            DOI string if found, None otherwise
        """
        if not url:
            return None

        # PLOS pattern: https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1013867
        plos_match = re.search(r'journals\.plos\.org/\w+/article\?id=(10\.\d+/[^\s&]+)', url)
        if plos_match:
            return plos_match.group(1)

        # Nature pattern: https://www.nature.com/articles/s41586-024-07855-6
        nature_match = re.search(r'nature\.com/articles/(s\d+-\d+-\d+-\w+)', url)
        if nature_match:
            return f"10.1038/{nature_match.group(1)}"

        # Science pattern: https://www.science.org/doi/10.1126/science.xxx
        science_match = re.search(r'science\.org/doi/(10\.\d+/[^\s&]+)', url)
        if science_match:
            return science_match.group(1)

        # Cell/Elsevier pattern: https://www.cell.com/cell/fulltext/S0092-8674(xx)xxxxx-x
        # These use PII, not DOI directly

        # BMC/Springer pattern: https://bmcgenomics.biomedcentral.com/articles/10.1186/s12864-024-xxxx
        bmc_match = re.search(r'biomedcentral\.com/articles/(10\.\d+/[^\s&]+)', url)
        if bmc_match:
            return bmc_match.group(1)

        # eLife pattern: https://elifesciences.org/articles/xxxxx
        elife_match = re.search(r'elifesciences\.org/articles/(\d+)', url)
        if elife_match:
            return f"10.7554/eLife.{elife_match.group(1)}"

        # Generic DOI in URL
        generic_match = re.search(r'(10\.\d{4,}/[^\s&]+)', url)
        if generic_match:
            return generic_match.group(1)

        return None

    def _fetch_from_journal_specific(self, paper: Paper) -> list[dict]:
        """
        Try journal-specific figure extraction patterns.

        Args:
            paper: Paper object

        Returns:
            List of figure dicts
        """
        if not paper.doi:
            return []

        doi = paper.doi
        figures = []

        try:
            # PLOS journals
            if "10.1371/journal" in doi:
                figures = self._fetch_plos_figures(doi, paper.title)

            # eLife
            elif "10.7554/eLife" in doi:
                figures = self._fetch_elife_figures(doi, paper.title)

            # Genome Biology / BMC
            elif "10.1186" in doi:
                figures = self._fetch_bmc_figures(doi, paper.title)

        except Exception as e:
            print(f"[ContentFetcher] Journal-specific extraction failed: {e}")

        return figures

    def _fetch_plos_figures(self, doi: str, paper_title: str) -> list[dict]:
        """Fetch figures from PLOS journals."""
        figures = []
        paper_id = re.sub(r'[<>:"/\\|?*]', '', paper_title)[:50].replace(' ', '_')
        paper_dir = self.figures_dir / paper_id
        paper_dir.mkdir(exist_ok=True)

        # Determine journal from DOI
        journal_map = {
            'pcbi': 'ploscompbiol',
            'pone': 'plosone',
            'pbio': 'plosbiology',
            'pgen': 'plosgenetics',
            'pmed': 'plosmedicine',
            'ppat': 'plospathogens',
            'pntd': 'plosntds',
        }

        # Extract journal code from DOI (e.g., 10.1371/journal.pcbi.1013867)
        journal_code = 'ploscompbiol'  # default
        doi_match = re.search(r'journal\.(\w+)\.', doi)
        if doi_match:
            code = doi_match.group(1)
            journal_code = journal_map.get(code, 'plosone')

        try:
            url = f"https://journals.plos.org/{journal_code}/article?id={doi}"
            print(f"[PLOS] Fetching figures from: {url}")

            response = self.session.get(url, timeout=self.timeout)
            if response.status_code != 200:
                print(f"[PLOS] Page not found, status: {response.status_code}")
                return figures

            soup = BeautifulSoup(response.text, 'html.parser')

            # Find figure sections (PLOS uses div.figure)
            fig_sections = soup.find_all('div', class_='figure')
            print(f"[PLOS] Found {len(fig_sections)} figure sections")

            seen_nums = set()
            for i, fig in enumerate(fig_sections[:10], 1):
                try:
                    img = fig.find('img')
                    if not img:
                        continue

                    img_src = img.get('src') or img.get('data-src')
                    if not img_src:
                        continue

                    # Skip small icons
                    if 'orcid' in img_src or 'logo' in img_src:
                        continue

                    # Make absolute URL
                    if img_src.startswith('//'):
                        img_src = 'https:' + img_src
                    elif img_src.startswith('/'):
                        img_src = 'https://journals.plos.org' + img_src
                    elif not img_src.startswith('http'):
                        img_src = f"https://journals.plos.org/{journal_code}/" + img_src

                    # Get figure number from URL or caption
                    fig_num = str(i)
                    # PLOS URL pattern: .../10.1371/journal.pcbi.1013867.g001
                    url_match = re.search(r'\.g(\d+)', img_src)
                    if url_match:
                        fig_num = url_match.group(1).lstrip('0') or '1'

                    # Get caption — PLOS uses several layouts:
                    # 1. <div class="figcaption"> with the title (e.g., "Fig 1. ...")
                    # 2. <p class="caption_target"> sibling containing Panel A/B/C descriptions
                    # 3. <figcaption> or <p class="caption"> on older pages
                    title_part = ""
                    body_part = ""
                    figcap_div = fig.find(['div', 'figcaption'], class_=re.compile(r'figcaption|fig-?caption'))
                    if figcap_div:
                        title_part = figcap_div.get_text(separator=' ', strip=True)
                    legacy = fig.find('p', class_='caption')
                    if legacy:
                        body_part = legacy.get_text(separator=' ', strip=True)
                    # Sibling caption_target paragraph after div.figure
                    if not body_part:
                        sibling = fig.find_next_sibling()
                        for _ in range(3):
                            if sibling is None:
                                break
                            if sibling.name == 'p' and 'caption_target' in (sibling.get('class') or []):
                                body_part = sibling.get_text(separator=' ', strip=True)
                                break
                            sibling = sibling.find_next_sibling()
                    # caption_target may also live inside the figure div itself
                    if not body_part:
                        inner = fig.find('p', class_='caption_target')
                        if inner:
                            body_part = inner.get_text(separator=' ', strip=True)

                    caption_parts = [p for p in (title_part, body_part) if p]
                    caption = " ".join(caption_parts)

                    if fig_num in seen_nums:
                        continue
                    seen_nums.add(fig_num)

                    # Download with larger size
                    # Change size=inline to size=large for better quality
                    img_src_large = img_src.replace('size=inline', 'size=large')

                    filepath = paper_dir / f"fig_{fig_num}.png"

                    img_response = self.session.get(img_src_large, timeout=30)
                    if img_response.status_code == 200:
                        with open(filepath, 'wb') as f:
                            f.write(img_response.content)
                        figures.append({
                            "figure_num": fig_num,
                            "path": str(filepath),
                            "caption": caption[:6000],
                            "url": img_src_large
                        })
                        print(f"[PLOS] Downloaded Figure {fig_num}")

                except Exception as e:
                    print(f"[PLOS] Error processing figure: {e}")
                    continue

        except Exception as e:
            print(f"[PLOS] Failed: {e}")

        return figures

    def _fetch_elife_figures(self, doi: str, paper_title: str) -> list[dict]:
        """Fetch figures + full legends from the official eLife API.

        elifesciences.org answers scripted requests with an empty 406 (seen
        2026-10-14), which dropped eLife papers to whole-page PDF renders. The
        public API (api.elifesciences.org) returns every figure's label, title,
        full panel-by-panel caption and IIIF image URI, so use that instead of
        scraping the article page.
        """
        figures = []
        paper_id = re.sub(r'[<>:"/\\|?*]', '', paper_title)[:50].replace(' ', '_')
        paper_dir = self.figures_dir / paper_id
        paper_dir.mkdir(exist_ok=True)

        # 10.7554/eLife.110635 -> 110635 (also handles versioned 110635.4)
        m = re.search(r'eLife\.(\d+)', doi, re.IGNORECASE)
        if not m:
            return figures
        article_id = m.group(1)

        api_url = f"https://api.elifesciences.org/articles/{article_id}"
        print(f"[eLife] Fetching figures from API: {api_url}")
        try:
            resp = requests.get(
                api_url,
                headers={"Accept": "application/vnd.elife.article-vor+json, "
                                   "application/vnd.elife.article-poa+json"},
                timeout=self.timeout,
            )
        except Exception as e:
            print(f"[eLife] API error: {e}")
            return figures
        if resp.status_code != 200:
            print(f"[eLife] API status {resp.status_code}")
            return figures
        data = resp.json()

        blocks = []

        def _walk(o):
            if isinstance(o, dict):
                if o.get("type") == "figure":
                    blocks.append(o)
                for v in o.values():
                    _walk(v)
            elif isinstance(o, list):
                for v in o:
                    _walk(v)

        _walk(data.get("body", []))

        def _plain(html_text: str) -> str:
            return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', html_text or '')).strip()

        seen = set()
        for block in blocks:
            for asset in block.get("assets", []):
                asset_id = asset.get("id", "")
                # Main figures only: fig1, fig2 ... (skip supplements fig1s1)
                fm = re.fullmatch(r'fig(\d+)', asset_id)
                if not fm or asset.get("type") not in (None, "image"):
                    continue
                fig_num = fm.group(1)
                if fig_num in seen:
                    continue
                seen.add(fig_num)

                title = _plain(asset.get("title", ""))
                caption_paras = [
                    _plain(c.get("text", ""))
                    for c in asset.get("caption", []) or []
                    if c.get("type") == "paragraph"
                ]
                caption = " ".join(x for x in [title] + caption_paras if x)

                uri = (asset.get("image") or {}).get("uri")
                if not uri:
                    continue
                img_url = f"{uri}/full/1500,/0/default.jpg"
                filepath = paper_dir / f"fig_{fig_num}.jpg"
                try:
                    img = requests.get(img_url, timeout=60)
                except Exception as e:
                    print(f"[eLife] Image error for Figure {fig_num}: {e}")
                    continue
                if img.status_code == 200 and len(img.content) > 1000:
                    filepath.write_bytes(img.content)
                    figures.append({
                        "figure_num": fig_num,
                        "path": str(filepath),
                        "caption": caption[:6000],
                        "url": img_url,
                    })
                    print(f"[eLife] Downloaded Figure {fig_num} (legend {len(caption)} chars)")

        figures.sort(key=lambda f: int(f["figure_num"]))
        return figures

    def _fetch_bmc_figures(self, doi: str, paper_title: str) -> list[dict]:
        """Fetch figures from BMC/Springer journals."""
        # Similar to DOI fetch but with BMC-specific patterns
        return self.figure_fetcher.fetch_from_doi(doi, paper_title)

    @staticmethod
    def _abstract_from_pubmed(doi: str) -> Optional[str]:
        r = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params={"db": "pubmed", "term": f"{doi}[doi]", "retmode": "json"}, timeout=20,
        ).json()
        ids = r.get("esearchresult", {}).get("idlist", [])
        if not ids:
            return None
        xml = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
            params={"db": "pubmed", "id": ids[0], "retmode": "xml"}, timeout=20,
        ).text
        parts = []
        for m in re.finditer(r'<AbstractText([^>]*)>(.*?)</AbstractText>', xml, re.S):
            label = re.search(r'Label="([^"]+)"', m.group(1))
            body = re.sub(r'<[^>]+>', '', m.group(2)).strip()
            if body:
                parts.append(f"{label.group(1).title()}: {body}" if label else body)
        import html as _html
        return _html.unescape(" ".join(parts)) if parts else None

    @staticmethod
    def _abstract_from_europepmc(doi: str) -> Optional[str]:
        r = requests.get(
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
            params={"query": f'DOI:"{doi}"', "resultType": "core", "format": "json"}, timeout=20,
        ).json()
        res = (r.get("resultList") or {}).get("result") or []
        if not res:
            return None
        text = res[0].get("abstractText") or ""
        text = re.sub(r'<[^>]+>', ' ', text)
        return re.sub(r'\s+', ' ', text).strip() or None

    def fetch_abstract_from_doi(self, doi: str) -> Optional[str]:
        """
        Fetch abstract from DOI by resolving to publisher page.

        Args:
            doi: Paper DOI

        Returns:
            Abstract text or None
        """
        if not doi:
            return None

        # Remove 'doi:' prefix if present
        if doi.startswith('doi:'):
            doi = doi[4:]

        # Structured sources first. Publisher pages are often bot-walled
        # (science.org, academic.oup.com answer 403), which left Science
        # papers from RSS with "Volume 12, Issue 41..." as their abstract.
        for name, fn in (("PubMed", self._abstract_from_pubmed),
                         ("Europe PMC", self._abstract_from_europepmc)):
            try:
                text = fn(doi)
            except Exception:
                text = None
            if text and len(text) > 100:
                print(f"[ContentFetcher] Fetched abstract from {name}: {doi[:30]}...")
                return text[:5000]

        try:
            doi_url = f"https://doi.org/{doi}"
            response = self.session.get(doi_url, timeout=15, allow_redirects=True)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, 'html.parser')

            # Try common abstract patterns
            abstract = None

            # Pattern 1: Meta tag (most common)
            meta_abstract = soup.find('meta', {'name': 'description'})
            if meta_abstract and meta_abstract.get('content'):
                abstract = meta_abstract['content']

            # Pattern 2: DC.description meta
            if not abstract:
                dc_abstract = soup.find('meta', {'name': 'DC.description'})
                if dc_abstract and dc_abstract.get('content'):
                    abstract = dc_abstract['content']

            # Pattern 3: Abstract section
            if not abstract:
                abstract_section = soup.find(['section', 'div'], class_=re.compile(r'abstract', re.I))
                if abstract_section:
                    # Remove heading
                    heading = abstract_section.find(['h2', 'h3', 'h4'])
                    if heading:
                        heading.decompose()
                    abstract = abstract_section.get_text(strip=True)

            # Pattern 4: ID="abstract"
            if not abstract:
                abstract_elem = soup.find(id=re.compile(r'abstract', re.I))
                if abstract_elem:
                    abstract = abstract_elem.get_text(strip=True)

            if abstract and len(abstract) > 100:  # Sanity check
                print(f"[ContentFetcher] Fetched abstract from DOI: {doi[:30]}...")
                return abstract[:3000]  # Limit length

        except Exception as e:
            print(f"[ContentFetcher] Failed to fetch abstract from DOI: {e}")

        return None

    def _extract_figure_legends(self, figures: list[dict]) -> str:
        """Extract figure legends from figures."""
        legends = []
        for fig in figures:
            if fig.get('caption'):
                legends.append(f"{figure_label(fig['figure_num'])}: {fig['caption']}")
        return "\n\n".join(legends)


# Legacy alias for backward compatibility
class JinaContentFetcher(PaperContentFetcher):
    """Legacy alias for PaperContentFetcher."""

    JINA_BASE = "https://r.jina.ai/"

    def __init__(self, figures_dir: str | Path, timeout: int = 60):
        super().__init__(figures_dir, timeout)
        print("[Warning] JinaContentFetcher is deprecated, using PaperContentFetcher")


def fetch_paper_content(paper: Paper, figures_dir: str | Path) -> dict:
    """
    Convenience function to fetch paper content.

    Args:
        paper: Paper object
        figures_dir: Directory to save figures

    Returns:
        dict with 'text' and 'figures' keys
    """
    fetcher = PaperContentFetcher(figures_dir)
    return fetcher.fetch_content(paper)
