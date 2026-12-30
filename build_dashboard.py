#!/usr/bin/env python3
"""
Static HTML Dashboard Generator for AI Readability Auditor.

Reads individual JSON audit reports from data/audits/ and compiles a single,
self-contained, responsive dashboard.html with Chart.js visualizations,
an interactive competitive benchmarking table, and a prioritized Editorial &
AEO Action Plan.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


DEFAULT_INPUT_DIR = Path("data") / "audits"
DEFAULT_OUTPUT_FILE = Path("dashboard.html")
LIVE_APP_URL = "https://ai-readability-auditor.streamlit.app/"


def make_short_label(url: str) -> str:
    """Create a concise, human-readable label for charts and tables."""
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    parts = [p for p in parsed.path.strip("/").split("/") if p]

    brand_map = {
        "supabase.com": "Supabase",
        "neon.tech": "Neon",
        "neon.com": "Neon",
        "firebase.google.com": "Firebase",
    }
    brand = brand_map.get(host, host.split(".")[0].capitalize())

    if not parts:
        return brand

    if "alternatives" in parts:
        tail = parts[-1].replace("-", " ").title()
        return tail if brand.lower() in tail.lower() else f"{brand}: {tail}"

    if parts[0] == "docs":
        tail_parts = [p for p in parts[1:] if p not in ("guides", "overview")]
        context = tail_parts[-1].replace("-", " ").title() if tail_parts else "Overview"
        return f"{brand} Docs ({context})"

    return f"{brand} / {parts[-1].replace('-', ' ').title()}"


def extract_bottlenecks(report: dict[str, Any]) -> list[str]:
    """Derive concise technical bottleneck badges from an audit report."""
    bottlenecks: list[str] = []
    if report.get("error"):
        return [f"Fetch error: {report['error']}"]

    crawler = report.get("crawler_access", {})
    blocked = [
        b["bot"]
        for b in crawler.get("bot_results", [])
        if b.get("status") == "Blocked"
    ]
    if blocked:
        bottlenecks.append(f"Blocked bots: {', '.join(blocked[:3])}" + ("..." if len(blocked) > 3 else ""))
    if crawler.get("restrictive_flags"):
        bottlenecks.append(f"Restrictive meta/header: {', '.join(crawler['restrictive_flags'])}")

    sd = report.get("structured_data", {})
    if sd.get("jsonld_block_count", 0) == 0:
        bottlenecks.append("No JSON-LD schema")
    else:
        missing_core = sd.get("missing_core_fields", [])
        if missing_core:
            bottlenecks.append(f"Missing JSON-LD: {', '.join(missing_core)}")

    rag = report.get("rag_structure", {})
    if rag.get("h1_empty_in_html"):
        bottlenecks.append("Empty <h1> in SSR HTML")
    elif not rag.get("h1_text"):
        bottlenecks.append("Missing <h1>")

    if not rag.get("has_bluf_intro"):
        bottlenecks.append("Missing BLUF intro")

    walls = rag.get("wall_of_text_count", 0)
    if walls > 0:
        bottlenecks.append(f"{walls} wall(s) of text (>120w)")

    if not bottlenecks:
        bottlenecks.append("No critical bottlenecks")

    return bottlenecks


def load_audits(input_dir: Path) -> list[dict[str, Any]]:
    if not input_dir.exists():
        raise FileNotFoundError(
            f"Audit directory not found: {input_dir}. Run auditor.py --batch urls.txt first."
        )

    json_files = sorted(input_dir.glob("*.json"))
    if not json_files:
        raise FileNotFoundError(
            f"No JSON audit files found in {input_dir}. Run auditor.py --batch urls.txt first."
        )

    audits: list[dict[str, Any]] = []
    for path in json_files:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            if not isinstance(item, dict) or "url" not in item:
                continue
            item["short_label"] = make_short_label(item.get("final_url") or item["url"])
            item["bottlenecks"] = extract_bottlenecks(item)
            item["source_file"] = path.name
            audits.append(item)

    # Sort descending by overall score for clean visual hierarchy
    audits.sort(key=lambda r: r.get("overall_score", 0), reverse=True)
    return audits


def build_html(audits: list[dict[str, Any]]) -> str:
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    safe_json = json.dumps(audits, ensure_ascii=False).replace("</", r"<\/")

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AI Readability &amp; AEO/GEO Competitive Benchmark Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js"></script>
  <style>
    :root {{
      --bg: #0b0f17;
      --surface: #111827;
      --surface-2: #161f30;
      --border: #1f2937;
      --border-strong: #334155;
      --text: #f1f5f9;
      --text-muted: #94a3b8;
      --accent: #38bdf8;
      --accent-soft: rgba(56, 189, 248, 0.12);
      --green: #34d399;
      --green-soft: rgba(52, 211, 153, 0.14);
      --yellow: #fbbf24;
      --yellow-soft: rgba(251, 191, 36, 0.14);
      --red: #f87171;
      --red-soft: rgba(248, 113, 113, 0.14);
      --purple: #a78bfa;
      --purple-soft: rgba(167, 139, 250, 0.14);
      --shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
      --radius: 12px;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
      --sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}

    [data-theme="light"] {{
      --bg: #f8fafc;
      --surface: #ffffff;
      --surface-2: #f1f5f9;
      --border: #e2e8f0;
      --border-strong: #cbd5e1;
      --text: #0f172a;
      --text-muted: #475569;
      --accent: #0284c7;
      --accent-soft: rgba(2, 132, 199, 0.1);
      --green: #059669;
      --green-soft: rgba(5, 150, 105, 0.12);
      --yellow: #d97706;
      --yellow-soft: rgba(217, 119, 6, 0.12);
      --red: #dc2626;
      --red-soft: rgba(220, 38, 38, 0.12);
      --purple: #7c3aed;
      --purple-soft: rgba(124, 58, 237, 0.12);
      --shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      font-family: var(--sans);
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
      min-height: 100vh;
      transition: background 0.2s ease, color 0.2s ease;
    }}

    .container {{
      max-width: 1320px;
      margin: 0 auto;
      padding: 28px 24px 64px;
    }}

    /* Header */
    header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      padding-bottom: 24px;
      border-bottom: 1px solid var(--border);
      margin-bottom: 28px;
    }}

    .brand {{
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}

    .brand-eyebrow {{
      font-family: var(--mono);
      font-size: 12px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--accent);
      font-weight: 600;
    }}

    h1 {{
      font-size: 26px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }}

    .meta-subtitle {{
      font-size: 13px;
      color: var(--text-muted);
    }}

    .header-actions {{
      display: flex;
      align-items: center;
      gap: 12px;
    }}

    .btn {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 8px 14px;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--surface);
      color: var(--text);
      font-size: 13px;
      font-weight: 500;
      cursor: pointer;
      transition: all 0.15s ease;
    }}

    .btn:hover {{
      border-color: var(--accent);
      background: var(--surface-2);
    }}

    .btn-primary {{
      background: var(--accent-soft);
      border-color: var(--accent);
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
    }}

    .btn-primary:hover {{
      background: var(--accent);
      color: #0b0f17;
    }}

    /* KPI Grid */
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 16px;
      margin-bottom: 24px;
    }}

    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 20px;
      box-shadow: var(--shadow);
    }}

    .kpi-label {{
      font-size: 12px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
      margin-bottom: 8px;
    }}

    .kpi-value-row {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 8px;
    }}

    .kpi-value {{
      font-size: 32px;
      font-weight: 700;
      letter-spacing: -0.03em;
      font-variant-numeric: tabular-nums;
    }}

    .kpi-sub {{
      margin-top: 6px;
      font-size: 12px;
      color: var(--text-muted);
    }}

    /* Charts Grid */
    .charts-grid {{
      display: grid;
      grid-template-columns: 1.45fr 1fr;
      gap: 16px;
      margin-bottom: 24px;
    }}

    .card-header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
      margin-bottom: 16px;
    }}

    .card-title {{
      font-size: 16px;
      font-weight: 600;
    }}

    .card-desc {{
      font-size: 12px;
      color: var(--text-muted);
    }}

    .chart-wrap {{
      position: relative;
      height: 320px;
      width: 100%;
    }}

    /* Table */
    .table-controls {{
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }}

    .search-input {{
      padding: 7px 12px;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--surface-2);
      color: var(--text);
      font-size: 13px;
      min-width: 240px;
      outline: none;
    }}

    .search-input:focus {{
      border-color: var(--accent);
    }}

    .table-scroll {{
      overflow-x: auto;
    }}

    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }}

    th {{
      text-align: left;
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-muted);
      padding: 12px 10px;
      border-bottom: 1px solid var(--border-strong);
      white-space: nowrap;
      user-select: none;
    }}

    th.sortable {{
      cursor: pointer;
    }}

    th.sortable:hover {{
      color: var(--accent);
    }}

    td {{
      padding: 14px 10px;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }}

    tr:last-child td {{
      border-bottom: none;
    }}

    .url-cell a {{
      color: var(--text);
      text-decoration: none;
      font-weight: 600;
      display: block;
    }}

    .url-cell a:hover {{
      color: var(--accent);
      text-decoration: underline;
    }}

    .url-raw {{
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text-muted);
      word-break: break-all;
      margin-top: 2px;
    }}

    /* Badges & Pills */
    .badge {{
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      font-family: var(--mono);
      white-space: nowrap;
    }}

    .badge-green {{ background: var(--green-soft); color: var(--green); }}
    .badge-yellow {{ background: var(--yellow-soft); color: var(--yellow); }}
    .badge-red {{ background: var(--red-soft); color: var(--red); }}
    .badge-accent {{ background: var(--accent-soft); color: var(--accent); }}
    .badge-purple {{ background: var(--purple-soft); color: var(--purple); }}
    .badge-muted {{ background: var(--surface-2); color: var(--text-muted); border: 1px solid var(--border); }}

    .pill-stack {{
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
    }}

    .bot-grid {{
      display: grid;
      grid-template-columns: repeat(2, max-content);
      gap: 4px 6px;
    }}

    .score-num {{
      font-weight: 700;
      font-size: 15px;
      font-variant-numeric: tabular-nums;
    }}

    .bottleneck-list {{
      list-style: none;
      display: flex;
      flex-direction: column;
      gap: 4px;
      font-size: 12px;
      color: var(--text-muted);
    }}

    /* Action Plan */
    .action-section {{
      margin-top: 24px;
    }}

    .filter-pills {{
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .filter-pill {{
      padding: 5px 12px;
      border-radius: 999px;
      border: 1px solid var(--border-strong);
      background: var(--surface-2);
      color: var(--text-muted);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }}

    .filter-pill.active {{
      border-color: var(--accent);
      background: var(--accent-soft);
      color: var(--accent);
    }}

    .action-list {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
      margin-top: 16px;
    }}

    .action-item {{
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-left: 3px solid var(--accent);
      border-radius: 10px;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }}

    .action-item.priority-HIGH {{ border-left-color: var(--red); }}
    .action-item.priority-MEDIUM {{ border-left-color: var(--yellow); }}
    .action-item.priority-LOW {{ border-left-color: var(--accent); }}

    .action-meta {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
    }}

    .action-msg {{
      font-size: 13px;
      color: var(--text);
    }}

    .action-pages {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}

    footer {{
      margin-top: 40px;
      padding-top: 20px;
      border-top: 1px solid var(--border);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
      font-size: 12px;
      color: var(--text-muted);
    }}

    @media (max-width: 1024px) {{
      .kpi-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
      .charts-grid {{ grid-template-columns: 1fr; }}
      .action-list {{ grid-template-columns: 1fr; }}
    }}

    @media (max-width: 600px) {{
      .kpi-grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div class="brand">
        <span class="brand-eyebrow">AI Readability &amp; AEO/GEO Auditor</span>
        <h1>Competitive AI-Readability Benchmark</h1>
        <p class="meta-subtitle" id="meta-subtitle">Generated {generated_at}</p>
      </div>
      <div class="header-actions">
        <a
          class="btn btn-primary"
          href="{LIVE_APP_URL}"
          target="_blank"
          rel="noopener noreferrer"
        >
          ⚡ Audit Live URL ↗
        </a>
        <button class="btn" id="theme-toggle" type="button" aria-label="Toggle color theme">
          <span id="theme-icon">☀</span>
          <span id="theme-label">Light Mode</span>
        </button>
      </div>
    </header>

    <section class="kpi-grid" id="kpi-grid"></section>

    <section class="charts-grid">
      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">Score Comparison by URL</div>
            <div class="card-desc">Overall AI-Readability vs. Pillar 1 (Crawlers), Pillar 2 (JSON-LD), and Pillar 3 (RAG)</div>
          </div>
        </div>
        <div class="chart-wrap">
          <canvas id="barChart"></canvas>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <div class="card-title">3-Pillar Capability Radar</div>
            <div class="card-desc">Structural strengths &amp; gaps across audited pages</div>
          </div>
        </div>
        <div class="chart-wrap">
          <canvas id="radarChart"></canvas>
        </div>
      </div>
    </section>

    <section class="card">
      <div class="card-header">
        <div>
          <div class="card-title">Interactive Benchmarking Matrix</div>
          <div class="card-desc">Click column headers to sort; filter by domain, schema, or bottleneck</div>
        </div>
        <div class="table-controls">
          <input
            type="search"
            id="table-search"
            class="search-input"
            placeholder="Filter URL, schema, or issue..."
          />
        </div>
      </div>
      <div class="table-scroll">
        <table>
          <thead>
            <tr>
              <th class="sortable" data-sort="short_label">Page / URL ⇅</th>
              <th class="sortable" data-sort="overall_score">Overall ⇅</th>
              <th class="sortable" data-sort="grade">Grade ⇅</th>
              <th class="sortable" data-sort="rag_score">RAG ⇅</th>
              <th>Key AI Bots</th>
              <th>Detected Schemas</th>
              <th>Primary Technical Bottlenecks</th>
            </tr>
          </thead>
          <tbody id="benchmark-tbody"></tbody>
        </table>
      </div>
    </section>

    <section class="card action-section">
      <div class="card-header">
        <div>
          <div class="card-title">Editorial &amp; AEO Action Plan</div>
          <div class="card-desc">Consolidated recommendations prioritized by citation &amp; crawlability impact</div>
        </div>
        <div class="filter-pills" id="priority-filters"></div>
      </div>
      <div class="action-list" id="action-list"></div>
    </section>

    <footer>
      <span>Generated by <strong>ai-readability-auditor</strong> (100% open-source, zero API keys)</span>
      <span>Scoring Formula: 30% Crawler Access + 20% Structured Data + 50% Answer-First RAG</span>
    </footer>
  </div>

  <script>
    const AUDIT_DATA = {safe_json};
    const KEY_BOTS = ["GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot"];
    const PALETTE = [
      {{ border: "#38bdf8", bg: "rgba(56, 189, 248, 0.22)" }},
      {{ border: "#34d399", bg: "rgba(52, 211, 153, 0.22)" }},
      {{ border: "#a78bfa", bg: "rgba(167, 139, 250, 0.22)" }},
      {{ border: "#fbbf24", bg: "rgba(251, 191, 36, 0.22)" }},
      {{ border: "#fb7185", bg: "rgba(251, 113, 133, 0.22)" }},
      {{ border: "#2dd4bf", bg: "rgba(45, 212, 191, 0.22)" }}
    ];

    let barChartInstance = null;
    let radarChartInstance = null;
    let sortState = {{ key: "overall_score", asc: false }};
    let searchQuery = "";
    let activePriority = "ALL";

    function escapeHtml(str) {{
      return String(str ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }}

    function scoreBadgeClass(score) {{
      if (score >= 80) return "badge-green";
      if (score >= 60) return "badge-yellow";
      return "badge-red";
    }}

    function avg(arr) {{
      if (!arr.length) return 0;
      return Math.round(arr.reduce((a, b) => a + b, 0) / arr.length);
    }}

    function renderKPIs() {{
      const valid = AUDIT_DATA.filter(d => !d.error);
      const avgOverall = avg(valid.map(d => d.overall_score || 0));
      const avgCrawlerRate = valid.length
        ? Math.round(
            (valid.reduce((acc, d) => acc + (d.crawler_access?.allowed_count || 0), 0) /
             valid.reduce((acc, d) => acc + (d.crawler_access?.total_bots || 8), 0)) * 100
          )
        : 0;
      const avgJsonLd = avg(valid.map(d => d.structured_data?.pillar_score || 0));
      const avgRag = avg(valid.map(d => d.rag_structure?.rag_score || 0));

      const subtitle = document.getElementById("meta-subtitle");
      subtitle.textContent = `${{valid.length}} page(s) benchmarked • Generated {generated_at}`;

      const cards = [
        {{
          label: "Avg AI-Readability Score",
          value: `${{avgOverall}}/100`,
          badge: avgOverall >= 80 ? "Strong" : avgOverall >= 60 ? "Moderate" : "At Risk",
          badgeCls: scoreBadgeClass(avgOverall),
          sub: "Weighted composite across all 3 pillars"
        }},
        {{
          label: "Avg AI Crawler Access",
          value: `${{avgCrawlerRate}}%`,
          badge: avgCrawlerRate === 100 ? "Open" : "Partial",
          badgeCls: scoreBadgeClass(avgCrawlerRate),
          sub: "Across 8 major LLM & answer-engine bots"
        }},
        {{
          label: "Avg JSON-LD Score",
          value: `${{avgJsonLd}}/100`,
          badge: avgJsonLd >= 80 ? "Grounded" : avgJsonLd >= 50 ? "Partial" : "Weak",
          badgeCls: scoreBadgeClass(avgJsonLd),
          sub: "B2B/Docs schema & core editorial fields"
        }},
        {{
          label: "Avg RAG Extractability",
          value: `${{avgRag}}/100`,
          badge: avgRag >= 80 ? "Answer-First" : avgRag >= 60 ? "Fair" : "Needs Work",
          badgeCls: scoreBadgeClass(avgRag),
          sub: "BLUF intros, headings, tables/code & density"
        }}
      ];

      document.getElementById("kpi-grid").innerHTML = cards.map(c => `
        <div class="card">
          <div class="kpi-label">${{c.label}}</div>
          <div class="kpi-value-row">
            <span class="kpi-value">${{c.value}}</span>
            <span class="badge ${{c.badgeCls}}">${{c.badge}}</span>
          </div>
          <div class="kpi-sub">${{c.sub}}</div>
        </div>
      `).join("");
    }}

    function getChartColors() {{
      const isLight = document.documentElement.getAttribute("data-theme") === "light";
      return {{
        text: isLight ? "#334155" : "#cbd5e1",
        grid: isLight ? "rgba(15, 23, 42, 0.08)" : "rgba(148, 163, 184, 0.14)",
        angle: isLight ? "rgba(15, 23, 42, 0.12)" : "rgba(148, 163, 184, 0.18)"
      }};
    }}

    function renderCharts() {{
      const colors = getChartColors();
      const labels = AUDIT_DATA.map(d => d.short_label);

      if (barChartInstance) barChartInstance.destroy();
      if (radarChartInstance) radarChartInstance.destroy();

      const barCtx = document.getElementById("barChart").getContext("2d");
      barChartInstance = new Chart(barCtx, {{
        type: "bar",
        data: {{
          labels,
          datasets: [
            {{
              label: "Overall Score",
              data: AUDIT_DATA.map(d => d.overall_score || 0),
              backgroundColor: "rgba(56, 189, 248, 0.85)",
              borderRadius: 6
            }},
            {{
              label: "Crawler Access",
              data: AUDIT_DATA.map(d => d.crawler_access?.pillar_score || 0),
              backgroundColor: "rgba(52, 211, 153, 0.78)",
              borderRadius: 6
            }},
            {{
              label: "JSON-LD Schema",
              data: AUDIT_DATA.map(d => d.structured_data?.pillar_score || 0),
              backgroundColor: "rgba(167, 139, 250, 0.78)",
              borderRadius: 6
            }},
            {{
              label: "RAG Extractability",
              data: AUDIT_DATA.map(d => d.rag_structure?.rag_score || 0),
              backgroundColor: "rgba(251, 191, 36, 0.82)",
              borderRadius: 6
            }}
          ]
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{
            legend: {{ labels: {{ color: colors.text, boxWidth: 12, font: {{ size: 12 }} }} }}
          }},
          scales: {{
            x: {{
              ticks: {{ color: colors.text, font: {{ size: 11 }} }},
              grid: {{ display: false }}
            }},
            y: {{
              min: 0,
              max: 100,
              ticks: {{ color: colors.text, stepSize: 20 }},
              grid: {{ color: colors.grid }}
            }}
          }}
        }}
      }});

      const radarCtx = document.getElementById("radarChart").getContext("2d");
      radarChartInstance = new Chart(radarCtx, {{
        type: "radar",
        data: {{
          labels: ["Crawler Access", "Structured Data (JSON-LD)", "RAG Extractability", "Overall Score"],
          datasets: AUDIT_DATA.map((d, idx) => {{
            const pal = PALETTE[idx % PALETTE.length];
            return {{
              label: d.short_label,
              data: [
                d.crawler_access?.pillar_score || 0,
                d.structured_data?.pillar_score || 0,
                d.rag_structure?.rag_score || 0,
                d.overall_score || 0
              ],
              borderColor: pal.border,
              backgroundColor: pal.bg,
              borderWidth: 2,
              pointRadius: 3
            }};
          }})
        }},
        options: {{
          responsive: true,
          maintainAspectRatio: false,
          plugins: {{
            legend: {{ position: "bottom", labels: {{ color: colors.text, boxWidth: 12, font: {{ size: 11 }} }} }}
          }},
          scales: {{
            r: {{
              min: 0,
              max: 100,
              ticks: {{ display: false, stepSize: 25 }},
              grid: {{ color: colors.grid }},
              angleLines: {{ color: colors.angle }},
              pointLabels: {{ color: colors.text, font: {{ size: 11 }} }}
            }}
          }}
        }}
      }});
    }}

    function renderTable() {{
      const q = searchQuery.trim().toLowerCase();
      let rows = [...AUDIT_DATA];

      if (q) {{
        rows = rows.filter(d => {{
          const hay = [
            d.short_label,
            d.final_url,
            d.url,
            ...(d.structured_data?.detected_types || []),
            ...(d.bottlenecks || [])
          ].join(" ").toLowerCase();
          return hay.includes(q);
        }});
      }}

      rows.sort((a, b) => {{
        const getVal = (item, key) => {{
          if (key === "rag_score") return item.rag_structure?.rag_score ?? 0;
          return item[key] ?? "";
        }};
        const va = getVal(a, sortState.key);
        const vb = getVal(b, sortState.key);
        if (typeof va === "number" && typeof vb === "number") {{
          return sortState.asc ? va - vb : vb - va;
        }}
        return sortState.asc
          ? String(va).localeCompare(String(vb))
          : String(vb).localeCompare(String(va));
      }});

      const tbody = document.getElementById("benchmark-tbody");
      if (!rows.length) {{
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:24px;">No matching URLs found.</td></tr>`;
        return;
      }}

      tbody.innerHTML = rows.map(d => {{
        const botMap = Object.fromEntries(
          (d.crawler_access?.bot_results || []).map(b => [b.bot, b.status])
        );
        const botBadges = KEY_BOTS.map(bot => {{
          const status = botMap[bot] || "Unknown";
          const cls = status === "Allowed" ? "badge-green" : "badge-red";
          const shortBot = bot.replace("PerplexityBot", "Perplexity").replace("OAI-SearchBot", "OAI-Search");
          return `<span class="badge ${{cls}}" title="${{escapeHtml(bot)}}: ${{escapeHtml(status)}}">${{escapeHtml(shortBot)}}</span>`;
        }}).join("");

        const schemas = d.structured_data?.detected_types || [];
        const schemaHtml = schemas.length
          ? schemas.map(s => `<span class="badge badge-purple">${{escapeHtml(s)}}</span>`).join("")
          : `<span class="badge badge-muted">None</span>`;

        const bottlenecks = (d.bottlenecks || []).map(b => `<li>• ${{escapeHtml(b)}}</li>`).join("");

        return `
          <tr>
            <td class="url-cell">
              <a href="${{escapeHtml(d.final_url || d.url)}}" target="_blank" rel="noopener noreferrer">
                ${{escapeHtml(d.short_label)}}
              </a>
              <div class="url-raw">${{escapeHtml(d.final_url || d.url)}}</div>
            </td>
            <td><span class="score-num">${{d.overall_score ?? 0}}</span><span style="color:var(--text-muted)">/100</span></td>
            <td><span class="badge ${{scoreBadgeClass(d.overall_score ?? 0)}}">${{escapeHtml(d.grade || "F")}}</span></td>
            <td><span class="badge ${{scoreBadgeClass(d.rag_structure?.rag_score ?? 0)}}">${{d.rag_structure?.rag_score ?? 0}}/100</span></td>
            <td><div class="bot-grid">${{botBadges}}</div></td>
            <td><div class="pill-stack">${{schemaHtml}}</div></td>
            <td><ul class="bottleneck-list">${{bottlenecks}}</ul></td>
          </tr>
        `;
      }}).join("");
    }}

    function renderActionPlan() {{
      const grouped = new Map();
      const order = {{ HIGH: 0, MEDIUM: 1, LOW: 2 }};

      for (const audit of AUDIT_DATA) {{
        for (const rec of (audit.recommendations || [])) {{
          const key = `${{rec.priority}}||${{rec.pillar}}||${{rec.message}}`;
          if (!grouped.has(key)) {{
            grouped.set(key, {{
              priority: rec.priority,
              pillar: rec.pillar,
              message: rec.message,
              pages: []
            }});
          }}
          grouped.get(key).pages.push(audit.short_label);
        }}
      }}

      const allItems = [...grouped.values()].sort((a, b) => {{
        const pa = order[a.priority] ?? 3;
        const pb = order[b.priority] ?? 3;
        if (pa !== pb) return pa - pb;
        return b.pages.length - a.pages.length;
      }});

      const counts = {{
        ALL: allItems.length,
        HIGH: allItems.filter(i => i.priority === "HIGH").length,
        MEDIUM: allItems.filter(i => i.priority === "MEDIUM").length,
        LOW: allItems.filter(i => i.priority === "LOW").length
      }};

      const filtersEl = document.getElementById("priority-filters");
      filtersEl.innerHTML = ["ALL", "HIGH", "MEDIUM", "LOW"].map(p => `
        <button
          type="button"
          class="filter-pill ${{activePriority === p ? "active" : ""}}"
          data-priority="${{p}}"
        >${{p}} (${{counts[p]}})</button>
      `).join("");

      filtersEl.querySelectorAll(".filter-pill").forEach(btn => {{
        btn.addEventListener("click", () => {{
          activePriority = btn.getAttribute("data-priority");
          renderActionPlan();
        }});
      }});

      const visible = activePriority === "ALL"
        ? allItems
        : allItems.filter(i => i.priority === activePriority);

      const listEl = document.getElementById("action-list");
      listEl.innerHTML = visible.map(item => {{
        const badgeCls = item.priority === "HIGH"
          ? "badge-red"
          : item.priority === "MEDIUM"
          ? "badge-yellow"
          : "badge-accent";

        const pagesHtml = item.pages
          .map(p => `<span class="badge badge-muted">${{escapeHtml(p)}}</span>`)
          .join("");

        return `
          <div class="action-item priority-${{escapeHtml(item.priority)}}">
            <div class="action-meta">
              <span class="badge ${{badgeCls}}">${{escapeHtml(item.priority)}}</span>
              <span class="badge badge-purple">${{escapeHtml(item.pillar)}}</span>
            </div>
            <div class="action-msg">${{escapeHtml(item.message)}}</div>
            <div class="action-pages">${{pagesHtml}}</div>
          </div>
        `;
      }}).join("");
    }}

    function applyTheme(theme) {{
      document.documentElement.setAttribute("data-theme", theme);
      localStorage.setItem("ai-auditor-theme", theme);
      document.getElementById("theme-icon").textContent = theme === "dark" ? "☀" : "☾";
      document.getElementById("theme-label").textContent = theme === "dark" ? "Light Mode" : "Dark Mode";
      renderCharts();
    }}

    // Wire events
    document.getElementById("theme-toggle").addEventListener("click", () => {{
      const current = document.documentElement.getAttribute("data-theme");
      applyTheme(current === "dark" ? "light" : "dark");
    }});

    document.getElementById("table-search").addEventListener("input", (e) => {{
      searchQuery = e.target.value;
      renderTable();
    }});

    document.querySelectorAll("th.sortable").forEach(th => {{
      th.addEventListener("click", () => {{
        const key = th.getAttribute("data-sort");
        if (sortState.key === key) {{
          sortState.asc = !sortState.asc;
        }} else {{
          sortState = {{ key, asc: key === "short_label" }};
        }}
        renderTable();
      }});
    }});

    // Initial render
    const savedTheme = localStorage.getItem("ai-auditor-theme") || "dark";
    renderKPIs();
    renderTable();
    renderActionPlan();
    applyTheme(savedTheme);
  </script>
</body>
</html>
"""


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="build_dashboard.py",
        description="Build a self-contained HTML dashboard from data/audits/*.json files.",
    )
    parser.add_argument(
        "--input-dir",
        "-i",
        type=Path,
        default=DEFAULT_INPUT_DIR,
        help=f"Directory containing per-URL JSON audit files (default: {DEFAULT_INPUT_DIR}).",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=DEFAULT_OUTPUT_FILE,
        help=f"Output HTML file path (default: {DEFAULT_OUTPUT_FILE}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        audits = load_audits(args.input_dir)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    html = build_html(audits)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html, encoding="utf-8")
    print(f"Built dashboard with {len(audits)} audit(s) -> {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
