"""HTML/PDF report generator with improved design and Mermaid support."""

import base64
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models import Paper, ProcessedPaper
from ..paper.figure_labels import HEADING_NAME, figure_key, figure_label


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Paper Digest - {date}</title>

    <!-- Mermaid.js for diagrams -->
    <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
    <script>
        mermaid.initialize({{
            startOnLoad: true,
            theme: 'default',
            securityLevel: 'loose',
            flowchart: {{
                useMaxWidth: true,
                htmlLabels: true,
                curve: 'basis'
            }}
        }});
    </script>

    <!-- Google Fonts -->
    <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@300;400;500;700&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">

    <style>
        :root {{
            --primary: #2563eb;
            --primary-dark: #1d4ed8;
            --secondary: #64748b;
            --accent: #0ea5e9;
            --success: #22c55e;
            --warning: #f59e0b;
            --bg-light: #f8fafc;
            --bg-card: #ffffff;
            --text-primary: #1e293b;
            --text-secondary: #475569;
            --text-muted: #94a3b8;
            --border: #e2e8f0;
            --shadow: 0 1px 3px rgba(0,0,0,0.1), 0 1px 2px rgba(0,0,0,0.06);
            --shadow-lg: 0 10px 15px -3px rgba(0,0,0,0.1), 0 4px 6px -2px rgba(0,0,0,0.05);
        }}

        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}

        body {{
            font-family: 'Noto Sans KR', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            line-height: 1.7;
            color: var(--text-primary);
            background: var(--bg-light);
            padding: 2rem;
        }}

        .container {{
            max-width: 1200px;
            margin: 0 auto;
        }}

        /* Header */
        .header {{
            background: linear-gradient(135deg, var(--primary) 0%, var(--primary-dark) 100%);
            color: white;
            padding: 3rem;
            border-radius: 1rem;
            margin-bottom: 2rem;
            box-shadow: var(--shadow-lg);
        }}

        .header h1 {{
            font-size: 2.5rem;
            font-weight: 700;
            margin-bottom: 0.5rem;
        }}

        .header .subtitle {{
            font-size: 1.1rem;
            opacity: 0.9;
        }}

        .header .stats {{
            display: flex;
            gap: 2rem;
            margin-top: 1.5rem;
        }}

        .header .stat {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }}

        .header .stat-value {{
            font-size: 1.5rem;
            font-weight: 600;
        }}

        /* Changelog (shown only when updates exist) */
        .changelog {{
            background: linear-gradient(135deg, #fef3c7 0%, #fde68a 100%);
            border-left: 4px solid #f59e0b;
            padding: 1.25rem 1.5rem;
            border-radius: 0.75rem;
            margin-bottom: 2rem;
            box-shadow: var(--shadow);
        }}

        .changelog-title {{
            font-size: 1rem;
            font-weight: 700;
            color: #92400e;
            margin-bottom: 0.75rem;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }}

        .changelog-list {{
            margin: 0;
            padding-left: 1.25rem;
            color: #78350f;
            line-height: 1.7;
        }}

        .changelog-list li {{
            margin: 0.25rem 0;
        }}

        /* Table of Contents */
        .toc {{
            background: var(--bg-card);
            padding: 1.5rem 2rem;
            border-radius: 0.75rem;
            margin-bottom: 2rem;
            box-shadow: var(--shadow);
        }}

        .toc-title {{
            font-size: 1.25rem;
            font-weight: 600;
            color: var(--primary);
            margin-bottom: 1rem;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }}

        .toc-list {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
            gap: 0.75rem;
        }}

        .toc-item {{
            display: flex;
            align-items: flex-start;
            gap: 0.75rem;
        }}

        .toc-num {{
            background: var(--primary);
            color: white;
            width: 1.75rem;
            height: 1.75rem;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 0.875rem;
            font-weight: 600;
            flex-shrink: 0;
        }}

        .toc-item a {{
            color: var(--text-primary);
            text-decoration: none;
            font-size: 0.95rem;
            line-height: 1.4;
            transition: color 0.2s;
        }}

        .toc-item a:hover {{
            color: var(--primary);
        }}

        /* Paper Card */
        .paper {{
            background: var(--bg-card);
            border-radius: 1rem;
            margin-bottom: 2rem;
            box-shadow: var(--shadow);
            overflow: hidden;
        }}

        .paper-header {{
            padding: 2rem;
            border-bottom: 1px solid var(--border);
        }}

        .paper-num {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            background: var(--primary);
            color: white;
            width: 2.5rem;
            height: 2.5rem;
            border-radius: 50%;
            font-weight: 600;
            margin-bottom: 1rem;
        }}

        .paper-title {{
            font-size: 1.5rem;
            font-weight: 600;
            color: var(--text-primary);
            line-height: 1.4;
            margin-bottom: 1rem;
        }}

        .badge-abstract-only {{
            display: inline-block;
            background: linear-gradient(135deg, #f59e0b 0%, #d97706 100%);
            color: white;
            font-size: 0.7rem;
            font-weight: 600;
            padding: 0.2rem 0.6rem;
            border-radius: 1rem;
            vertical-align: middle;
            margin-left: 0.5rem;
            letter-spacing: 0.03em;
        }}

        .badge-abstract-only-sm {{
            display: inline-block;
            background: var(--warning);
            color: white;
            font-size: 0.65rem;
            font-weight: 600;
            padding: 0.15rem 0.5rem;
            border-radius: 0.75rem;
            vertical-align: middle;
            margin-left: 0.5rem;
        }}

        .paper-meta {{
            display: flex;
            flex-wrap: wrap;
            gap: 1rem;
        }}

        .paper-authors {{
            font-size: 0.85rem;
            color: var(--text-secondary);
            margin-top: 0.75rem;
            line-height: 1.5;
        }}

        .meta-item {{
            display: flex;
            align-items: center;
            gap: 0.375rem;
            font-size: 0.875rem;
            color: var(--text-secondary);
        }}

        .meta-item a {{
            color: var(--primary);
            text-decoration: none;
        }}

        .meta-item a:hover {{
            text-decoration: underline;
        }}

        .paper-body {{
            padding: 2rem;
        }}

        /* Sections */
        .section {{
            margin-bottom: 2rem;
        }}

        .section:last-child {{
            margin-bottom: 0;
        }}

        .section-title {{
            font-size: 1.125rem;
            font-weight: 600;
            color: var(--primary);
            margin-bottom: 1rem;
            display: flex;
            align-items: center;
            gap: 0.5rem;
            padding-bottom: 0.5rem;
            border-bottom: 2px solid var(--border);
        }}

        .section-content {{
            color: var(--text-secondary);
        }}

        .section-content h4 {{
            color: var(--text-primary);
            font-size: 1rem;
            font-weight: 600;
            margin: 1.25rem 0 0.5rem 0;
        }}

        .section-content h5 {{
            color: var(--accent);
            font-size: 0.95rem;
            font-weight: 600;
            margin: 1.5rem 0 0.75rem 0;
            padding-bottom: 0.25rem;
            border-bottom: 1px solid var(--border);
        }}

        .section-content ul, .section-content ol {{
            margin: 0.5rem 0;
            padding-left: 1.5rem;
        }}

        .section-content li {{
            margin: 0.375rem 0;
        }}

        .section-content p {{
            margin: 0.5rem 0;
        }}

        /* Prose-style summary */
        .summary-prose p {{
            margin: 0.75rem 0;
            line-height: 1.8;
            text-align: justify;
            color: var(--text-primary);
        }}

        .summary-prose p:first-child {{
            font-size: 1.05rem;
            font-weight: 500;
            color: var(--primary-dark);
            border-left: 3px solid var(--primary);
            padding-left: 0.75rem;
            margin-bottom: 1rem;
        }}

        /* Translation */
        .translation-pair {{
            margin-bottom: 1.25rem;
            padding-bottom: 1.25rem;
            border-bottom: 1px dashed var(--border);
        }}

        .translation-pair:last-child {{
            border-bottom: none;
            margin-bottom: 0;
            padding-bottom: 0;
        }}

        .translation-num {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            background: var(--bg-light);
            color: var(--text-secondary);
            width: 1.5rem;
            height: 1.5rem;
            border-radius: 50%;
            font-size: 0.75rem;
            font-weight: 600;
            margin-right: 0.5rem;
        }}

        .translation-en {{
            color: var(--text-primary);
            margin-bottom: 0.5rem;
        }}

        .translation-ko {{
            color: var(--text-secondary);
            padding-left: 1rem;
            border-left: 3px solid var(--primary);
            background: var(--bg-light);
            padding: 0.75rem 1rem;
            border-radius: 0 0.5rem 0.5rem 0;
        }}

        /* Figures */
        .figures-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 1.5rem;
            margin-top: 1rem;
        }}

        .figure-card {{
            background: var(--bg-light);
            border-radius: 0.75rem;
            overflow: hidden;
            border: 1px solid var(--border);
        }}

        .figure-img {{
            width: 100%;
            height: auto;
            display: block;
        }}

        .figure-caption {{
            padding: 1rem;
            font-size: 0.875rem;
            color: var(--text-secondary);
        }}

        .figure-num {{
            font-weight: 600;
            color: var(--primary);
        }}

        /* Figures stacked vertically: each figure followed by its explanation */
        .figures-stacked {{
            display: flex;
            flex-direction: column;
            gap: 2rem;
            margin-top: 1rem;
        }}

        .figures-stacked .figure-block {{
            background: linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%);
            border-radius: 0.75rem;
            padding: 1.5rem;
            border-left: 4px solid var(--accent);
            margin-bottom: 0;
            padding-bottom: 1.5rem;
            border-bottom: none;
        }}

        .figure-image-wrap {{
            background: white;
            border-radius: 0.5rem;
            padding: 0.5rem;
            margin-bottom: 1rem;
            text-align: center;
            box-shadow: 0 1px 2px rgba(0,0,0,0.05);
        }}

        .figure-img-large {{
            max-width: 100%;
            height: auto;
            display: block;
            margin: 0 auto;
            border-radius: 0.25rem;
        }}

        /* Figure Explanation */
        .figure-explanation {{
            background: linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%);
            border-radius: 0.75rem;
            padding: 1.5rem;
            border-left: 4px solid var(--accent);
        }}

        .figure-block {{
            margin-bottom: 1.25rem;
            padding-bottom: 1.25rem;
            border-bottom: 1px solid rgba(0,0,0,0.08);
        }}

        .figure-block:last-child {{
            margin-bottom: 0;
            padding-bottom: 0;
            border-bottom: none;
        }}

        .figure-block-title {{
            font-weight: 700;
            font-size: 1rem;
            color: var(--primary-dark);
            margin-bottom: 0.5rem;
        }}

        .figure-legend-translation {{
            background: rgba(255, 255, 255, 0.55);
            border-left: 3px solid var(--accent);
            color: var(--text-primary);
            margin: 0 0 0.5rem 1rem;
            padding: 0.5rem 0.75rem;
            border-radius: 0 0.4rem 0.4rem 0;
            line-height: 1.65;
            font-size: 0.92rem;
        }}

        .figure-legend-translation strong {{
            color: var(--primary-dark);
        }}

        .figure-block-detail {{
            color: var(--text-secondary);
            margin-left: 1rem;
            margin-top: 0.25rem;
            line-height: 1.7;
        }}

        .figure-detail-list {{
            margin: 0.25rem 0 0 1rem;
            padding-left: 1rem;
            color: var(--text-secondary);
        }}

        .figure-detail-list li {{
            margin: 0.3rem 0;
            line-height: 1.6;
        }}

        /* Mermaid Diagram */
        .mermaid-container {{
            background: var(--bg-light);
            border-radius: 0.75rem;
            padding: 1.5rem;
            margin-top: 1rem;
            overflow-x: auto;
        }}

        .mermaid {{
            text-align: center;
        }}

        /* Footer */
        .footer {{
            text-align: center;
            padding: 2rem;
            color: var(--text-muted);
            font-size: 0.875rem;
        }}

        .footer a {{
            color: var(--primary);
            text-decoration: none;
        }}

        /* Print styles */
        @media print {{
            body {{
                background: white;
                padding: 0;
            }}

            .container {{
                max-width: 100%;
            }}

            .paper {{
                break-inside: avoid;
                box-shadow: none;
                border: 1px solid var(--border);
            }}

            .header {{
                background: var(--primary);
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }}
        }}

        /* Responsive */
        @media (max-width: 768px) {{
            body {{
                padding: 1rem;
            }}

            .header {{
                padding: 2rem;
            }}

            .header h1 {{
                font-size: 1.75rem;
            }}

            .header .stats {{
                flex-direction: column;
                gap: 0.75rem;
            }}

            .toc-list {{
                grid-template-columns: 1fr;
            }}

            .paper-header, .paper-body {{
                padding: 1.5rem;
            }}

            .paper-title {{
                font-size: 1.25rem;
            }}

            .figures-grid {{
                grid-template-columns: 1fr;
            }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <h1>Paper Digest</h1>
            <p class="subtitle">{date}</p>
            <div class="stats">
                <div class="stat">
                    <span class="stat-value">{paper_count}</span>
                    <span>Papers</span>
                </div>
            </div>
        </header>

        {changelog_section}

        <nav class="toc">
            <h2 class="toc-title">Table of Contents</h2>
            <div class="toc-list">
                {toc_items}
            </div>
        </nav>

        <main>
            {paper_sections}
        </main>

        <footer class="footer">
            <p>Generated by <strong>Paper Digest AI</strong> | {date}</p>
        </footer>
    </div>
</body>
</html>
"""

PAPER_SECTION_TEMPLATE = """
<article class="paper" id="paper-{index}">
    <header class="paper-header">
        <div class="paper-num">{index}</div>
        <h2 class="paper-title">{title}</h2>
        <div class="paper-meta">
            <span class="meta-item">
                <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M1 2.828c.885-.37 2.154-.769 3.388-.893 1.33-.134 2.458.063 3.112.752v9.746c-.935-.53-2.12-.603-3.213-.493-1.18.12-2.37.461-3.287.811V2.828zm7.5-.141c.654-.689 1.782-.886 3.112-.752 1.234.124 2.503.523 3.388.893v9.923c-.918-.35-2.107-.692-3.287-.81-1.094-.111-2.278-.039-3.213.492V2.687zM8 1.783C7.015.936 5.587.81 4.287.94c-1.514.153-3.042.672-3.994 1.105A.5.5 0 0 0 0 2.5v11a.5.5 0 0 0 .707.455c.882-.4 2.303-.881 3.68-1.02 1.409-.142 2.59.087 3.223.877a.5.5 0 0 0 .78 0c.633-.79 1.814-1.019 3.222-.877 1.378.139 2.8.62 3.681 1.02A.5.5 0 0 0 16 13.5v-11a.5.5 0 0 0-.293-.455c-.952-.433-2.48-.952-3.994-1.105C10.413.809 8.985.936 8 1.783z"/>
                </svg>
                {journal}
            </span>
            <span class="meta-item">
                <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M11 6.5a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1zm-3 0a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1zm-5 3a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1zm3 0a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1z"/>
                    <path d="M3.5 0a.5.5 0 0 1 .5.5V1h8V.5a.5.5 0 0 1 1 0V1h1a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2h1V.5a.5.5 0 0 1 .5-.5zM1 4v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V4H1z"/>
                </svg>
                {pub_date}
            </span>
            <span class="meta-item">
                <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                    <path fill-rule="evenodd" d="M8.636 3.5a.5.5 0 0 0-.5-.5H1.5A1.5 1.5 0 0 0 0 4.5v10A1.5 1.5 0 0 0 1.5 16h10a1.5 1.5 0 0 0 1.5-1.5V7.864a.5.5 0 0 0-1 0V14.5a.5.5 0 0 1-.5.5h-10a.5.5 0 0 1-.5-.5v-10a.5.5 0 0 1 .5-.5h6.636a.5.5 0 0 0 .5-.5z"/>
                    <path fill-rule="evenodd" d="M16 .5a.5.5 0 0 0-.5-.5h-5a.5.5 0 0 0 0 1h3.793L6.146 9.146a.5.5 0 1 0 .708.708L15 1.707V5.5a.5.5 0 0 0 1 0v-5z"/>
                </svg>
                <a href="{url}" target="_blank">{doi}</a>
            </span>
        </div>
        <div class="paper-authors">{authors}</div>
    </header>

    <div class="paper-body">
        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M5 4a.5.5 0 0 0 0 1h6a.5.5 0 0 0 0-1H5zm-.5 2.5A.5.5 0 0 1 5 6h6a.5.5 0 0 1 0 1H5a.5.5 0 0 1-.5-.5zM5 8a.5.5 0 0 0 0 1h6a.5.5 0 0 0 0-1H5zm0 2a.5.5 0 0 0 0 1h3a.5.5 0 0 0 0-1H5z"/>
                    <path d="M2 2a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V2zm10-1H4a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V2a1 1 0 0 0-1-1z"/>
                </svg>
                연구 개요
            </h3>
            <div class="section-content summary-prose">
                {summary}
            </div>
        </section>

        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M0 2a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V2zm2-1a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V2a1 1 0 0 0-1-1H2z"/>
                    <path d="M2 4.5a.5.5 0 0 1 .5-.5h11a.5.5 0 0 1 0 1h-11a.5.5 0 0 1-.5-.5zm0 3a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 0 1h-7a.5.5 0 0 1-.5-.5zm0 3a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 0 1h-7a.5.5 0 0 1-.5-.5z"/>
                </svg>
                Abstract (한국어 번역)
            </h3>
            <div class="section-content">
                {translation}
            </div>
        </section>

        {figures_section}

        {diagram_section}
    </div>
</article>
"""

PAPER_SECTION_ABSTRACT_ONLY_TEMPLATE = """
<article class="paper" id="paper-{index}">
    <header class="paper-header">
        <div class="paper-num">{index}</div>
        <h2 class="paper-title">{title} <span class="badge-abstract-only">Abstract Only</span></h2>
        <div class="paper-meta">
            <span class="meta-item">
                <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M1 2.828c.885-.37 2.154-.769 3.388-.893 1.33-.134 2.458.063 3.112.752v9.746c-.935-.53-2.12-.603-3.213-.493-1.18.12-2.37.461-3.287.811V2.828zm7.5-.141c.654-.689 1.782-.886 3.112-.752 1.234.124 2.503.523 3.388.893v9.923c-.918-.35-2.107-.692-3.287-.81-1.094-.111-2.278-.039-3.213.492V2.687zM8 1.783C7.015.936 5.587.81 4.287.94c-1.514.153-3.042.672-3.994 1.105A.5.5 0 0 0 0 2.5v11a.5.5 0 0 0 .707.455c.882-.4 2.303-.881 3.68-1.02 1.409-.142 2.59.087 3.223.877a.5.5 0 0 0 .78 0c.633-.79 1.814-1.019 3.222-.877 1.378.139 2.8.62 3.681 1.02A.5.5 0 0 0 16 13.5v-11a.5.5 0 0 0-.293-.455c-.952-.433-2.48-.952-3.994-1.105C10.413.809 8.985.936 8 1.783z"/>
                </svg>
                {journal}
            </span>
            <span class="meta-item">
                <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M11 6.5a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1zm-3 0a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1zm-5 3a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1zm3 0a.5.5 0 0 1 .5-.5h1a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-.5.5h-1a.5.5 0 0 1-.5-.5v-1z"/>
                    <path d="M3.5 0a.5.5 0 0 1 .5.5V1h8V.5a.5.5 0 0 1 1 0V1h1a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2h1V.5a.5.5 0 0 1 .5-.5zM1 4v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V4H1z"/>
                </svg>
                {pub_date}
            </span>
            <span class="meta-item">
                <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16">
                    <path fill-rule="evenodd" d="M8.636 3.5a.5.5 0 0 0-.5-.5H1.5A1.5 1.5 0 0 0 0 4.5v10A1.5 1.5 0 0 0 1.5 16h10a1.5 1.5 0 0 0 1.5-1.5V7.864a.5.5 0 0 0-1 0V14.5a.5.5 0 0 1-.5.5h-10a.5.5 0 0 1-.5-.5v-10a.5.5 0 0 1 .5-.5h6.636a.5.5 0 0 0 .5-.5z"/>
                    <path fill-rule="evenodd" d="M16 .5a.5.5 0 0 0-.5-.5h-5a.5.5 0 0 0 0 1h3.793L6.146 9.146a.5.5 0 1 0 .708.708L15 1.707V5.5a.5.5 0 0 0 1 0v-5z"/>
                </svg>
                <a href="{url}" target="_blank">{doi}</a>
            </span>
        </div>
        <div class="paper-authors">{authors}</div>
    </header>

    <div class="paper-body">
        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M5 4a.5.5 0 0 0 0 1h6a.5.5 0 0 0 0-1H5zm-.5 2.5A.5.5 0 0 1 5 6h6a.5.5 0 0 1 0 1H5a.5.5 0 0 1-.5-.5zM5 8a.5.5 0 0 0 0 1h6a.5.5 0 0 0 0-1H5zm0 2a.5.5 0 0 0 0 1h3a.5.5 0 0 0 0-1H5z"/>
                    <path d="M2 2a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V2zm10-1H4a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V2a1 1 0 0 0-1-1z"/>
                </svg>
                연구 개요 <span class="badge-abstract-only-sm">초록 기반</span>
            </h3>
            <div class="section-content summary-prose">
                {summary}
            </div>
        </section>

        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M0 2a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H2a2 2 0 0 1-2-2V2zm2-1a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V2a1 1 0 0 0-1-1H2z"/>
                    <path d="M2 4.5a.5.5 0 0 1 .5-.5h11a.5.5 0 0 1 0 1h-11a.5.5 0 0 1-.5-.5zm0 3a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 0 1h-7a.5.5 0 0 1-.5-.5zm0 3a.5.5 0 0 1 .5-.5h7a.5.5 0 0 1 0 1h-7a.5.5 0 0 1-.5-.5z"/>
                </svg>
                Abstract (한국어 번역)
            </h3>
            <div class="section-content">
                {translation}
            </div>
        </section>
    </div>
</article>
"""


class PDFReportGenerator:
    """Generate PDF/HTML reports from processed papers."""

    def __init__(self, output_dir: str | Path):
        """
        Initialize PDF generator.

        Args:
            output_dir: Directory to save reports
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _format_authors(authors: list[str]) -> str:
        """Format author list for HTML display."""
        if not authors:
            return ""
        if len(authors) <= 6:
            return ", ".join(authors)
        return ", ".join(authors[:6]) + f" ... (+{len(authors) - 6})"

    def _format_summary(self, summary: str) -> str:
        """Format summary for HTML. Converts prose paragraphs to <p> tags."""
        import re

        # Split into paragraphs by blank lines
        paragraphs = re.split(r'\n\s*\n', summary.strip())

        # If everything landed in one blob (LLM skipped blank lines and the
        # ensure_paragraph_breaks heuristic couldn't split it), force a break
        # after the first sentence so the CSS `.summary-prose p:first-child`
        # (blue highlight for the one-line overview) doesn't dye the entire
        # body blue. Any sentence-ending "다."/"니다."/"입니다."/"." works.
        if len(paragraphs) == 1 and len(paragraphs[0]) > 400:
            blob = ' '.join(paragraphs[0].split())
            m = re.search(r'^(.{20,400}?[다입니가나까요][.。])\s+(.+)$', blob, re.DOTALL)
            if m:
                paragraphs = [m.group(1), m.group(2)]

        html_parts = []
        for para in paragraphs:
            # Clean up: join lines within a paragraph, strip whitespace
            para = ' '.join(line.strip() for line in para.strip().split('\n') if line.strip())
            if not para:
                continue

            # Remove any markdown headings that LLM might still produce
            para = re.sub(r'^#{1,4}\s+', '', para)

            # Convert inline **bold** to <strong>
            para = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', para)

            html_parts.append(f'<p>{para}</p>')

        return '\n'.join(html_parts)

    def _format_translation(self, translations: list[dict]) -> str:
        """Format translation pairs for HTML."""
        html_parts = []

        for i, pair in enumerate(translations, 1):
            html_parts.append(f'''
            <div class="translation-pair">
                <p class="translation-en"><span class="translation-num">{i}</span>{pair.get('en', '')}</p>
                <p class="translation-ko">{pair.get('ko', '')}</p>
            </div>
            ''')

        return '\n'.join(html_parts) if html_parts else '<p class="text-muted">No translation available</p>'

    def _format_figures(self, figures: list) -> str:
        """Format figures for HTML.

        Args:
            figures: List of figure dicts with 'path', 'figure_num', 'caption'
        """
        if not figures:
            return ""

        html_parts = ['''
        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M6.002 5.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z"/>
                    <path d="M2.002 1a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V3a2 2 0 0 0-2-2h-12zm12 1a1 1 0 0 1 1 1v6.5l-3.777-1.947a.5.5 0 0 0-.577.093l-3.71 3.71-2.66-1.772a.5.5 0 0 0-.63.062L1.002 12V3a1 1 0 0 1 1-1h12z"/>
                </svg>
                Figures
            </h3>
            <div class="figures-grid">
        ''']

        for fig_item in figures[:8]:  # Limit to 8 figures
            try:
                # Handle both string paths and dict format
                if isinstance(fig_item, dict):
                    fig_path = fig_item.get('path', '')
                    fig_num = fig_item.get('figure_num', '?')
                    caption = fig_item.get('caption', '')
                else:
                    fig_path = fig_item
                    fig_num = '?'
                    caption = ''

                if not fig_path or not Path(fig_path).exists():
                    continue

                # Embed image as base64
                with open(fig_path, 'rb') as f:
                    img_data = base64.b64encode(f.read()).decode()

                ext = Path(fig_path).suffix.lower()
                mime = 'image/png' if ext == '.png' else 'image/jpeg' if ext in ['.jpg', '.jpeg'] else 'image/gif'

                caption_html = f'<p>{caption[:200]}...</p>' if len(caption) > 200 else f'<p>{caption}</p>' if caption else ''

                html_parts.append(f'''
                <div class="figure-card">
                    <img src="data:{mime};base64,{img_data}" alt="Figure {fig_num}" class="figure-img">
                    <div class="figure-caption">
                        <span class="figure-num">Figure {fig_num}</span>
                        {caption_html}
                    </div>
                </div>
                ''')
            except Exception as e:
                print(f"Error embedding figure {fig_item}: {e}")

        html_parts.append('</div></section>')

        # Only return if we actually have figures
        if len(html_parts) > 2:  # More than just the opening/closing tags
            return '\n'.join(html_parts)
        return ""

    def _format_figures_with_explanations(
        self,
        figures: list,
        explanation: Optional[str],
    ) -> str:
        """Render Figures interleaved with their explanations.

        Layout: for each figure, show the image then its (원문 해석 + 핵심 내용 +
        세부 설명) directly underneath. Figures and explanations are matched by
        figure_num. Figures without explanations still render the image.
        Explanations without a matching image (e.g. legend-only) still render
        the text block.
        """
        if not figures and not explanation:
            return ""

        # Build figure_num -> image_html map
        fig_image_html = {}
        for fig_item in (figures or [])[:40]:
            try:
                if isinstance(fig_item, dict):
                    fig_path = fig_item.get('path', '')
                    fig_num = str(fig_item.get('figure_num', '?'))
                else:
                    fig_path = fig_item
                    fig_num = '?'

                if not fig_path or not Path(fig_path).exists():
                    continue

                with open(fig_path, 'rb') as f:
                    img_data = base64.b64encode(f.read()).decode()
                ext = Path(fig_path).suffix.lower()
                mime = ('image/png' if ext == '.png' else 'image/jpeg' if ext in ['.jpg', '.jpeg']
                        else 'image/webp' if ext == '.webp' else 'image/gif')

                fig_image_html[fig_num] = (
                    f'<div class="figure-image-wrap">'
                    f'<img src="data:{mime};base64,{img_data}" alt="{figure_label(fig_num)}" class="figure-img-large">'
                    f'</div>'
                )
            except Exception as e:
                print(f"Error embedding figure {fig_item}: {e}")

        # Parse explanation into ordered (fig_num, fig_label, content) tuples,
        # then map content -> rendered block.
        explanation_blocks = self._parse_explanation_blocks(explanation) if explanation else []

        # Render in explanation order (LLM normally outputs Figure 1..N in order),
        # then append any image-only figures that have no explanation.
        rendered = []
        seen_nums = set()

        for fig_num, fig_label, fig_title, legend, key, detail in explanation_blocks:
            image_html = fig_image_html.get(str(fig_num), "")
            rendered.append(
                self._render_figure_block(image_html, fig_label, fig_title, legend, key, detail)
            )
            seen_nums.add(str(fig_num))

        for fig_num, image_html in fig_image_html.items():
            if fig_num not in seen_nums:
                rendered.append(
                    self._render_figure_block(image_html, figure_label(fig_num), "", "", "", "")
                )

        if not rendered:
            return ""

        content_html = "\n".join(rendered)
        return f'''
        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M6.002 5.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z"/>
                    <path d="M2.002 1a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V3a2 2 0 0 0-2-2h-12zm12 1a1 1 0 0 1 1 1v6.5l-3.777-1.947a.5.5 0 0 0-.577.093l-3.71 3.71-2.66-1.772a.5.5 0 0 0-.63.062L1.002 12V3a1 1 0 0 1 1-1h12z"/>
                </svg>
                Figures
            </h3>
            <div class="figures-stacked">
                {content_html}
            </div>
        </section>'''

    @staticmethod
    def _render_figure_block(
        image_html: str,
        fig_label: str,
        fig_title: str,
        legend: str,
        key: str,
        detail: str,
    ) -> str:
        """Render one figure with image on top and explanation below."""
        from html import escape as _esc

        title_text = fig_label
        if fig_title:
            title_text = f"{fig_label}: {fig_title}"

        block = '<div class="figure-block">\n'
        if image_html:
            block += f'  {image_html}\n'
        block += f'  <div class="figure-block-title">{_esc(title_text)}</div>\n'

        if legend:
            block += f'  <div class="figure-legend-translation"><strong>원문 해석</strong>: {_esc(legend)}</div>\n'

        if key:
            block += f'  <div class="figure-block-detail"><strong>핵심 내용</strong>: {_esc(key)}</div>\n'

        if detail:
            bullets = re.split(r'\n?\s*-\s+', detail)
            bullets = [b.strip() for b in bullets if b.strip()]
            if bullets:
                block += '  <div class="figure-block-detail"><strong>세부 설명</strong>:</div>\n'
                block += '  <ul class="figure-detail-list">\n'
                for bullet in bullets:
                    bullet_safe = _esc(bullet)
                    bullet_safe = re.sub(r'^(Panel\s+[A-Z])', r'<strong>\1</strong>', bullet_safe)
                    block += f'    <li>{bullet_safe}</li>\n'
                block += '  </ul>\n'

        block += '</div>'
        return block

    def _parse_explanation_blocks(self, explanation: str) -> list:
        """Parse LLM explanation into list of (fig_num, fig_label, title, legend, key, detail).

        Returns empty list if parsing fails entirely.
        """
        if not explanation:
            return []

        # Remove separator lines and meta-commentary
        explanation = re.sub(r'\n-{3,}\n', '\n', explanation)
        explanation = re.sub(r'(?:\n|^)\*{0,2}참고\*{0,2}\s*[:：].*', '', explanation, flags=re.DOTALL)
        explanation = re.sub(r'(?:\n|^)실제 논문의.*', '', explanation, flags=re.DOTALL)

        parts = re.split(
            r'(?:^|\n)(?:#{1,4}\s*)?(' + HEADING_NAME + r'(?:[A-Za-z]|[——-]figure\s+supplement\s+\d+\w?)?)\s*[:：]\s*',
            explanation,
        )

        blocks = []
        i = 1
        while i < len(parts) - 1:
            fig_label = parts[i].strip()
            content = parts[i + 1].strip()

            # Key of the figure ("3", "E3", "S3"), the same one its image carries
            fig_num = figure_key(fig_label)

            legend_match = re.search(r'\*{0,2}원문\s*해석\*{0,2}\s*[:：]\s*', content)
            key_match = re.search(r'\*{0,2}핵심\s*내용\*{0,2}\s*[:：]\s*', content)
            detail_match = re.search(r'\*{0,2}세부\s*설명\*{0,2}\s*[:：]\s*', content)

            first_marker_pos = min(
                (m.start() for m in (legend_match, key_match, detail_match) if m),
                default=None,
            )
            fig_title = content[:first_marker_pos].strip() if first_marker_pos is not None else (
                content.split('\n')[0] if '\n' in content else ""
            )

            def _slice(start_match, *next_matches):
                if not start_match:
                    return ""
                ends = [m.start() for m in next_matches if m and m.start() > start_match.end()]
                end = min(ends) if ends else len(content)
                return content[start_match.end():end].strip()

            legend = _slice(legend_match, key_match, detail_match)
            key = _slice(key_match, detail_match)
            detail = _slice(detail_match)

            if not first_marker_pos:
                # No structured markers — put everything in detail
                detail = content if not fig_title else content[len(fig_title):].strip()

            # Drop placeholder "원문 legend 없음"
            if legend and re.fullmatch(r'\(?\s*원문\s*legend\s*없음\s*\)?\.?', legend):
                legend = ""

            blocks.append((fig_num, fig_label, fig_title, legend, key, detail))
            i += 2

        return blocks

    def _format_figure_explanation(self, explanation: Optional[str]) -> str:
        """Format figure explanation for HTML with structured Figure blocks."""
        import re

        if not explanation:
            return ""

        # Remove separator lines and meta-commentary
        explanation = re.sub(r'\n-{3,}\n', '\n', explanation)
        explanation = re.sub(r'(?:\n|^)\*{0,2}참고\*{0,2}\s*[:：].*', '', explanation, flags=re.DOTALL)
        explanation = re.sub(r'(?:\n|^)실제 논문의.*', '', explanation, flags=re.DOTALL)

        # Split by Figure headings (#### Figure N: or Figure N: or Figure 1—figure supplement 1:)
        parts = re.split(r'(?:^|\n)(?:#{1,4}\s*)?(Figure\s*\d+(?:[A-Za-z]|[\u2014—-]figure\s+supplement\s+\d+\w?)?)\s*[:：]\s*', explanation)

        html_blocks = []
        # parts[0] is text before first Figure (usually empty), then alternating: fig_label, content
        i = 1
        while i < len(parts) - 1:
            fig_label = parts[i].strip()  # e.g. "Figure 1"
            content = parts[i + 1].strip()

            # Parse content into 원문 해석, 핵심 내용, 세부 설명
            legend_match = re.search(r'\*{0,2}원문\s*해석\*{0,2}\s*[:：]\s*', content)
            key_match = re.search(r'\*{0,2}핵심\s*내용\*{0,2}\s*[:：]\s*', content)
            detail_match = re.search(r'\*{0,2}세부\s*설명\*{0,2}\s*[:：]\s*', content)

            fig_title = ""
            legend_content = ""
            key_content = ""
            detail_content = ""

            # Determine fig_title: text before the first present field marker
            first_marker_pos = min(
                (m.start() for m in (legend_match, key_match, detail_match) if m),
                default=None,
            )
            if first_marker_pos is not None:
                fig_title = content[:first_marker_pos].strip()
            else:
                fig_title = content.split('\n')[0] if '\n' in content else ""
                detail_content = content if not fig_title else content[len(fig_title):].strip()

            # Extract each section's content (up to the next marker)
            def _slice(start_match, *next_matches):
                if not start_match:
                    return ""
                ends = [m.start() for m in next_matches if m and m.start() > start_match.end()]
                end = min(ends) if ends else len(content)
                return content[start_match.end():end].strip()

            legend_content = _slice(legend_match, key_match, detail_match)
            key_content = _slice(key_match, detail_match)
            detail_content = _slice(detail_match) or detail_content

            # Skip placeholder if humanizer wrote "(원문 legend 없음)" or similar
            if legend_content and re.fullmatch(r'\(?\s*원문\s*legend\s*없음\s*\)?\.?', legend_content):
                legend_content = ""

            # HTML-escape user content (legend has '<', '>' from stats like 'P < 0.001')
            from html import escape as _esc

            # Build HTML block
            title_text = f"{fig_label}"
            if fig_title:
                title_text += f": {fig_title}"

            block = f'<div class="figure-block">\n'
            block += f'  <div class="figure-block-title">{_esc(title_text)}</div>\n'

            if legend_content:
                block += f'  <div class="figure-legend-translation"><strong>원문 해석</strong>: {_esc(legend_content)}</div>\n'

            if key_content:
                block += f'  <div class="figure-block-detail"><strong>핵심 내용</strong>: {_esc(key_content)}</div>\n'

            if detail_content:
                # Parse bullet points (- Panel A: ...)
                bullets = re.split(r'\n?\s*-\s+', detail_content)
                bullets = [b.strip() for b in bullets if b.strip()]
                if bullets:
                    block += '  <div class="figure-block-detail"><strong>세부 설명</strong>:</div>\n'
                    block += '  <ul class="figure-detail-list">\n'
                    for bullet in bullets:
                        # Escape first, then re-apply Panel bolding via regex on escaped text
                        bullet_safe = _esc(bullet)
                        bullet_safe = re.sub(r'^(Panel\s+[A-Z])', r'<strong>\1</strong>', bullet_safe)
                        block += f'    <li>{bullet_safe}</li>\n'
                    block += '  </ul>\n'
                elif not key_content:
                    block += f'  <div class="figure-block-detail">{detail_content}</div>\n'

            block += '</div>'
            html_blocks.append(block)
            i += 2

        if not html_blocks:
            # Fallback: no Figure headings detected, use simple format
            html_blocks.append(self._format_summary(explanation))

        content_html = '\n'.join(html_blocks)

        return f'''
        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14zm0 1A8 8 0 1 0 8 0a8 8 0 0 0 0 16z"/>
                    <path d="m8.93 6.588-2.29.287-.082.38.45.083c.294.07.352.176.288.469l-.738 3.468c-.194.897.105 1.319.808 1.319.545 0 1.178-.252 1.465-.598l.088-.416c-.2.176-.492.246-.686.246-.275 0-.375-.193-.304-.533L8.93 6.588zM9 4.5a1 1 0 1 1-2 0 1 1 0 0 1 2 0z"/>
                </svg>
                Figure 해설
            </h3>
            <div class="figure-explanation">
                {content_html}
            </div>
        </section>'''

    def _format_diagram(self, diagram_content: Optional[str]) -> str:
        """Format Mermaid diagram for HTML."""
        if not diagram_content:
            return ""

        # Extract mermaid code from markdown if present
        import re
        mermaid_match = re.search(r'```mermaid\s*([\s\S]*?)\s*```', diagram_content)
        if mermaid_match:
            mermaid_code = mermaid_match.group(1).strip()
        else:
            mermaid_code = diagram_content.strip()

        return f'''
        <section class="section">
            <h3 class="section-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path fill-rule="evenodd" d="M6 3.5A1.5 1.5 0 0 1 7.5 2h1A1.5 1.5 0 0 1 10 3.5v1A1.5 1.5 0 0 1 8.5 6v1H14a.5.5 0 0 1 .5.5v1a.5.5 0 0 1-1 0V8h-5v.5a.5.5 0 0 1-1 0V8h-5v.5a.5.5 0 0 1-1 0v-1A.5.5 0 0 1 2 7h5.5V6A1.5 1.5 0 0 1 6 4.5v-1zM8.5 5a.5.5 0 0 0 .5-.5v-1a.5.5 0 0 0-.5-.5h-1a.5.5 0 0 0-.5.5v1a.5.5 0 0 0 .5.5h1zM0 11.5A1.5 1.5 0 0 1 1.5 10h1A1.5 1.5 0 0 1 4 11.5v1A1.5 1.5 0 0 1 2.5 14h-1A1.5 1.5 0 0 1 0 12.5v-1zm1.5-.5a.5.5 0 0 0-.5.5v1a.5.5 0 0 0 .5.5h1a.5.5 0 0 0 .5-.5v-1a.5.5 0 0 0-.5-.5h-1zm4.5.5A1.5 1.5 0 0 1 7.5 10h1a1.5 1.5 0 0 1 1.5 1.5v1A1.5 1.5 0 0 1 8.5 14h-1A1.5 1.5 0 0 1 6 12.5v-1zm1.5-.5a.5.5 0 0 0-.5.5v1a.5.5 0 0 0 .5.5h1a.5.5 0 0 0 .5-.5v-1a.5.5 0 0 0-.5-.5h-1zm4.5.5a1.5 1.5 0 0 1 1.5-1.5h1a1.5 1.5 0 0 1 1.5 1.5v1a1.5 1.5 0 0 1-1.5 1.5h-1a1.5 1.5 0 0 1-1.5-1.5v-1zm1.5-.5a.5.5 0 0 0-.5.5v1a.5.5 0 0 0 .5.5h1a.5.5 0 0 0 .5-.5v-1a.5.5 0 0 0-.5-.5h-1z"/>
                </svg>
                Workflow Diagram
            </h3>
            <div class="mermaid-container">
                <pre class="mermaid">
{mermaid_code}
                </pre>
            </div>
        </section>
        '''

    def generate_html(
        self,
        processed_papers: list[ProcessedPaper],
        figure_explanations: Optional[dict] = None,
        diagrams: Optional[dict] = None,
        changelog: Optional[str] = None,
    ) -> str:
        """
        Generate HTML report.

        Args:
            processed_papers: List of processed papers
            figure_explanations: Optional dict of {paper_id: figure_explanation}
            diagrams: Optional dict of {paper_id: mermaid_diagram}
            changelog: Optional changelog markdown (bullets) for "최근 업데이트" section.

        Returns:
            HTML string
        """
        figure_explanations = figure_explanations or {}
        diagrams = diagrams or {}
        date_str = datetime.now().strftime("%Y-%m-%d")

        # Generate TOC
        toc_items = []
        for i, pp in enumerate(processed_papers, 1):
            title_plain = re.sub(r'<[^>]+>', '', pp.paper.title)
            title_short = title_plain[:60] + "..." if len(title_plain) > 60 else title_plain
            is_abstract_only = pp.processing_info.abstract_only and not (pp.paper.is_open_access or pp.paper.pdf_url)
            badge = ' <span class="badge-abstract-only-sm">Abstract</span>' if is_abstract_only else ''
            toc_items.append(f'''
            <div class="toc-item">
                <span class="toc-num">{i}</span>
                <a href="#paper-{i}">{title_short}{badge}</a>
            </div>
            ''')

        # Generate paper sections
        paper_sections = []
        for i, pp in enumerate(processed_papers, 1):
            paper = pp.paper
            paper_id = paper.doi or paper.title

            # Check if this is an abstract-only (non-OA) paper
            is_abstract_only = pp.processing_info.abstract_only and not (paper.is_open_access or paper.pdf_url)

            # Format authors
            authors_str = self._format_authors(paper.authors)

            if is_abstract_only:
                section = PAPER_SECTION_ABSTRACT_ONLY_TEMPLATE.format(
                    index=i,
                    title=paper.title,
                    authors=authors_str,
                    journal=paper.journal,
                    pub_date=paper.publication_date.strftime("%Y-%m-%d") if paper.publication_date else "N/A",
                    url=paper.url,
                    doi=paper.doi or "N/A",
                    summary=self._format_summary(pp.summary_korean),
                    translation=self._format_translation(pp.abstract_translation)
                )
            else:
                # Get figure explanation and diagram
                fig_explanation = figure_explanations.get(paper_id, "")
                diagram = diagrams.get(paper_id, "")

                section = PAPER_SECTION_TEMPLATE.format(
                    index=i,
                    title=paper.title,
                    authors=authors_str,
                    journal=paper.journal,
                    pub_date=paper.publication_date.strftime("%Y-%m-%d") if paper.publication_date else "N/A",
                    url=paper.url,
                    doi=paper.doi or "N/A",
                    summary=self._format_summary(pp.summary_korean),
                    translation=self._format_translation(pp.abstract_translation),
                    figures_section=self._format_figures_with_explanations(pp.figures, fig_explanation),
                    diagram_section=self._format_diagram(diagram)
                )
            paper_sections.append(section)

        # Format changelog section (only if provided and non-empty)
        changelog_section = self._format_changelog(changelog)

        # Generate full HTML
        html = HTML_TEMPLATE.format(
            date=date_str,
            paper_count=len(processed_papers),
            changelog_section=changelog_section,
            toc_items='\n'.join(toc_items),
            paper_sections='\n'.join(paper_sections)
        )

        return html

    @staticmethod
    def _format_changelog(changelog: Optional[str]) -> str:
        """Format changelog markdown bullets into HTML section. Returns empty string if no content."""
        if not changelog or not changelog.strip():
            return ""

        items = []
        for line in changelog.strip().split("\n"):
            line = line.strip()
            if line.startswith("- "):
                content = line[2:].strip()
                if content:
                    items.append(f"<li>{content}</li>")

        if not items:
            return ""

        return f'''
        <section class="changelog">
            <h2 class="changelog-title">
                <svg width="20" height="20" fill="currentColor" viewBox="0 0 16 16">
                    <path d="M9.405 1.05c-.413-1.4-2.397-1.4-2.81 0l-.1.34a1.464 1.464 0 0 1-2.105.872l-.31-.17c-1.283-.698-2.686.705-1.987 1.987l.169.311c.446.82.023 1.841-.872 2.105l-.34.1c-1.4.413-1.4 2.397 0 2.81l.34.1a1.464 1.464 0 0 1 .872 2.105l-.17.31c-.698 1.283.705 2.686 1.987 1.987l.311-.169a1.464 1.464 0 0 1 2.105.872l.1.34c.413 1.4 2.397 1.4 2.81 0l.1-.34a1.464 1.464 0 0 1 2.105-.872l.31.17c1.283.698 2.686-.705 1.987-1.987l-.169-.311a1.464 1.464 0 0 1 .872-2.105l.34-.1c1.4-.413 1.4-2.397 0-2.81l-.34-.1a1.464 1.464 0 0 1-.872-2.105l.17-.31c.698-1.283-.705-2.686-1.987-1.987l-.311.169a1.464 1.464 0 0 1-2.105-.872l-.1-.34zM8 10.93a2.929 2.929 0 1 1 0-5.86 2.929 2.929 0 0 1 0 5.858z"/>
                </svg>
                최근 업데이트
            </h2>
            <ul class="changelog-list">
                {''.join(items)}
            </ul>
        </section>
        '''

    def generate_pdf(
        self,
        processed_papers: list[ProcessedPaper],
        figure_explanations: Optional[dict] = None,
        diagrams: Optional[dict] = None,
        filename: Optional[str] = None,
        changelog: Optional[str] = None,
    ) -> str:
        """
        Generate PDF report.

        Args:
            processed_papers: List of processed papers
            figure_explanations: Optional dict of {paper_id: figure_explanation}
            diagrams: Optional dict of {paper_id: mermaid_diagram}
            filename: Optional filename (default: paper_digest_YYYYMMDD.pdf)
            changelog: Optional changelog markdown bullets.

        Returns:
            Path to generated PDF
        """
        from weasyprint import HTML

        # Generate HTML
        html_content = self.generate_html(processed_papers, figure_explanations, diagrams, changelog=changelog)

        # Generate filename
        if not filename:
            date_str = datetime.now().strftime("%Y%m%d")
            filename = f"paper_digest_{date_str}.pdf"

        output_path = self.output_dir / filename

        # Convert to PDF
        HTML(string=html_content).write_pdf(output_path)

        print(f"Generated PDF: {output_path}")
        return str(output_path)

    def generate_html_file(
        self,
        processed_papers: list[ProcessedPaper],
        figure_explanations: Optional[dict] = None,
        diagrams: Optional[dict] = None,
        filename: Optional[str] = None,
        changelog: Optional[str] = None,
    ) -> str:
        """
        Generate HTML file.

        Args:
            processed_papers: List of processed papers
            figure_explanations: Optional dict of {paper_id: figure_explanation}
            diagrams: Optional dict of {paper_id: mermaid_diagram}
            filename: Optional filename
            changelog: Optional changelog markdown bullets.

        Returns:
            Path to generated HTML
        """
        html_content = self.generate_html(processed_papers, figure_explanations, diagrams, changelog=changelog)

        if not filename:
            date_str = datetime.now().strftime("%Y%m%d")
            filename = f"paper_digest_{date_str}.html"

        output_path = self.output_dir / filename

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(html_content)

        print(f"Generated HTML: {output_path}")
        return str(output_path)
