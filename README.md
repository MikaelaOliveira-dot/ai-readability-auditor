# AI Readability Auditor

[![Live Interactive App](https://img.shields.io/badge/Live_App-Audit_Any_URL_Now-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://ai-readability-auditor.streamlit.app/)

A lightweight, open-source Technical SEO, **AEO (Answer Engine Optimization)**, and **GEO (Generative Engine Optimization)** tool — available as an **interactive Streamlit web app** and a **Python CLI** — that audits how prepared any web page is to be crawled, parsed, and cited by AI answer engines, including **ChatGPT Search**, **Claude**, **Perplexity**, and **Google AI Overviews**.

Built for DevTools, B2B SaaS, and technical documentation teams who want deterministic, versionable audits in CI, local workflows, or directly in the browser without paid API keys or headless browser overhead.

![AI Readability Auditor Streamlit app showing live audit KPI cards, 8 AI crawler status badges, and JSON-LD schema grounding for Supabase Docs](assets/streamlit-live-audit.png)
*Live Streamlit web app — real-time AEO/GEO audit of Supabase Docs showing Overall AI-Readability (77/100), 8/8 AI crawler status badges, and JSON-LD entity validation.*

---

## Interactive Web App (Streamlit)

The primary interface for **AI Readability Auditor** is the interactive Streamlit web application (`app.py`), powered directly by the `auditor.py` engine with zero duplicated parsing or scoring logic.

- **Instant Access (No Setup Required):** Launch **[https://ai-readability-auditor.streamlit.app/](https://ai-readability-auditor.streamlit.app/)** directly in your browser to:
  - **Audit any live URL** (single or multiple URLs at once) in real time.
  - **Explore the precomputed DevTools benchmark** (Supabase vs. Firebase vs. Neon) loaded from `data/audits/` within the exact same interface.
  - **Export full reports** as Markdown (`.md`) or JSON (`.json`) in one click.
- **Run Locally:**

```bash
streamlit run app.py
```

---

## Why AEO / GEO Auditing Matters

Traditional SEO audits focus on Googlebot indexability and keyword placement. Modern AI answer engines and Retrieval-Augmented Generation (RAG) pipelines introduce three distinct failure modes:

1. **Silent Crawler Blocks:** Sites often block `OAI-SearchBot`, `PerplexityBot`, or `ClaudeBot` in `robots.txt` (or emit `noai` / `nosnippet` directives) without realizing they are opting out of real-time AI citations.
2. **Weak Entity Grounding:** Without clean `JSON-LD` (`TechArticle`, `SoftwareApplication`, `FAQPage`, `BreadcrumbList`, `Organization`) and freshness metadata (`dateModified`, `author`), answer engines struggle to disambiguate product capabilities and trust recency.
3. **Poor RAG Chunkability:** Dense "walls of text" (>120 words), buried definitions, and unstructured prose degrade semantic chunking and reduce citation rates compared to pages using **BLUF (Bottom Line Up Front)** intros, clear `<h2>`/`<h3>` hierarchy, tables, lists, and code blocks.

---

## Architecture & Project Structure

`auditor.py` is organized into three independent audit pillars feeding a weighted scoring and diagnostics engine, shared directly by both the CLI and the Streamlit web app (`app.py`):

```text
URL(s) ──► HTTP Fetcher (realistic UA, redirects, X-Robots-Tag)
              │
              ├──► Pillar 1: CrawlerAccessAuditor
              │      • RFC 9309 robots.txt parser (8 AI crawlers)
              │      • <meta name="robots"> & X-Robots-Tag inspection
              │
              ├──► Pillar 2: StructuredDataAuditor
              │      • extruct JSON-LD extractor with @graph flattening
              │      • B2B SaaS / Docs schema & required-field validation
              │
              └──► Pillar 3: RagStructureAuditor
                     • Semantic main-content isolation (strips nav/footer/aside/chrome)
                     • BLUF intro check, heading clarity, citable blocks & density penalty
              │
              ▼
      Scoring Engine (0–100) + Prioritized Recommendations
              │
              ├──► Interactive Streamlit Web App (`app.py`)
              ├──► Rich Terminal Dashboard (`auditor.py`)
              └──► Versionable Exports (`data/audits/*.json` & `examples/*.md`)
```

### Project Structure

```text
ai-readability-auditor/
├── app.py                   # Official interactive Streamlit Web App (live audits & benchmark UI)
├── auditor.py               # Core AEO/GEO audit engine & Rich CLI
├── data/
│   └── audits/              # Precomputed benchmark JSONs (Supabase, Firebase, Neon)
├── examples/                # Versionable Markdown audit reports
├── assets/                  # Documentation screenshots
├── .streamlit/
│   └── config.toml          # DevTools dark theme configuration for Streamlit
├── urls.txt                 # Batch URL list for competitive benchmarking
└── requirements.txt         # Python dependencies
```

---

## Installation

Requires **Python 3.12+** (compatible with Windows, macOS, and Linux).

```bash
git clone https://github.com/MikaelaOliveira-dot/ai-readability-auditor.git
cd ai-readability-auditor

python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

---

## Usage

### 1. Run the Interactive Streamlit Web App

```bash
streamlit run app.py
```

Or use the hosted version immediately at **[https://ai-readability-auditor.streamlit.app/](https://ai-readability-auditor.streamlit.app/)**.

### 2. Audit a Single URL via CLI

```bash
python auditor.py --url https://supabase.com/docs/guides/database/overview
```

### 3. Audit and Export a Markdown Report

```bash
python auditor.py \
  --url https://supabase.com/docs/guides/database/overview \
  --export-md examples/supabase-docs-audit.md
```

### 4. Batch Competitive Audit (Populates `data/audits/`)

Edit `urls.txt` (one URL per line) and run the batch audit to save per-URL JSON files into `data/audits/` (which are automatically available in the Streamlit app's precomputed benchmark mode):

```bash
python auditor.py --batch urls.txt --export-md examples/devtools-benchmark-audit.md
```

### CLI Flags

| Flag | Description |
| :--- | :--- |
| `--url`, `--urls`, `-u` | One or more URLs to audit. |
| `--batch`, `-b` | Path to a text file containing one URL per line (e.g., `urls.txt`). |
| `--audit-dir` | Directory where per-URL JSON audits are saved in batch mode (default: `data/audits`). |
| `--save-audits` | Force saving per-URL JSON files to `--audit-dir` even for a single URL. |
| `--output`, `-o` | Output file path (`.md` writes Markdown; any other extension writes JSON). |
| `--export-json` | Export the full structured audit payload as JSON. |
| `--export-md` | Export a GitHub-flavored Markdown report. |
| `--timeout` | HTTP request timeout in seconds (default: `15.0`). |
| `--no-color` | Disable ANSI colors for CI/log environments. |

---

## Editorial & Scoring Methodology

Each audited URL receives a **0–100 Overall AI-Readability Score** (mapped to letter grades `A`–`F`), computed as a transparent weighted composite of the three pillars:

$$\text{Overall Score} = 0.30 \times \text{Pillar 1} + 0.20 \times \text{Pillar 2} + 0.50 \times \text{Pillar 3}$$

### Pillar 1: AI Crawler Access (30% weight)
- Fetches `/robots.txt` from the target origin and evaluates path rules using an **RFC 9309-compliant** matcher (longest-match precedence, `Allow` overrides `Disallow` on ties, explicit bot group overrides `*`).
- Explicitly audits 8 AI crawlers: `GPTBot`, `OAI-SearchBot`, `ChatGPT-User`, `ClaudeBot`, `Claude-Web`, `Google-Extended`, `PerplexityBot`, and `CCBot`.
- Inspects `<meta name="robots">` and HTTP `X-Robots-Tag` headers for restrictive directives (`noai`, `noimageai`, `noindex`, `none`, `nosnippet`, `max-snippet:0`).

### Pillar 2: Structured Data & Entities (20% weight)
- Extracts all `JSON-LD` blocks via `extruct` and recursively flattens `@graph` containers.
- Rewards high-value B2B SaaS and technical documentation schemas: `SoftwareApplication`, `TechArticle`, `Article`, `FAQPage`, `HowTo`, `BreadcrumbList`, and `Organization`.
- Audits missing editorial authority & freshness properties (`headline`, `description`, `author`, `dateModified`) as well as schema-specific required fields.

### Pillar 3: Answer-First & RAG Extractability (50% weight)
- Isolates the primary semantic container (`<main>` / `<article>`) and strips boilerplate chrome (`<nav>`, `<footer>`, `<aside>`, non-title `<header>`).
- **BLUF Intro (up to 25 pts):** Verifies a clear `<h1>` followed immediately by a concise, definitional paragraph (ideal: 12–75 words).
- **Heading Clarity (up to 25 pts):** Measures `<h2>`/`<h3>` coverage and the ratio of question-framed or clear topical headings.
- **Citable Blocks (up to 30 pts):** Counts structured elements preferred by RAG extractors — `<table>`, `<ul>`/`<ol>` (≥2 items), and `<pre>` code blocks.
- **Anti-Wall-of-Text Penalty (up to 20 pts):** Penalizes dense paragraphs exceeding **120 words** (`-5 pts` per wall of text) to encourage clean chunk boundaries.

---

## Competitive Benchmark Case Study (Supabase vs. Neon vs. Firebase)

To demonstrate real-world AEO/GEO benchmarking across leading developer database platforms, we ran `python auditor.py --batch urls.txt` across four high-value documentation and comparison URLs (explore the full interactive dataset inside **[the Streamlit Web App](https://ai-readability-auditor.streamlit.app/)**):

| Audited Page | Overall | Grade | AI Crawlers | JSON-LD | RAG Score | Detected Schemas | Primary Technical Bottleneck |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **Firebase Docs (Firestore)** (`firebase.google.com/docs/firestore`) | **81/100** | **B** | 8/8 (100) | 55/100 | **80/100** | `BreadcrumbList` | Missing `TechArticle` / `FAQPage` & editorial fields (`author`, `dateModified`) |
| **Supabase Docs (Database)** (`supabase.com/docs/guides/database/overview`) | **77/100** | **C** | 8/8 (100) | **94/100** | 56/100 | `TechArticle`, `BreadcrumbList` | Empty `<h1>` in SSR HTML (client-hydrated); missing `author` in JSON-LD |
| **Supabase vs. Firebase** (`supabase.com/alternatives/supabase-vs-firebase`) | **68/100** | **D** | 8/8 (100) | 0/100 | 76/100 | *None* | Zero JSON-LD on a high-intent commercial comparison page (strong 7 tables & 92% clear headings) |
| **Neon Docs** (`neon.tech/docs/introduction` → `neon.com/docs`) | **64/100** | **D** | 8/8 (100) | 0/100 | 69/100 | *None* | Zero JSON-LD; no summary tables or question-framed headings |

### Key Technical SEO & AEO Takeaways
1. **Crawler Access is Table Stakes (100% Open):** All four DevTools properties allow every major AI crawler (`GPTBot`, `OAI-SearchBot`, `ClaudeBot`, `PerplexityBot`, `Google-Extended`, `CCBot`) with zero restrictive `noai` or `nosnippet` directives. Differentiation now happens in **entity grounding** and **RAG chunkability**.
2. **SSR Hydration Blind Spots Hurt RAG Scores:** Supabase's database docs lead the benchmark in structured data (`94/100`, shipping `TechArticle` + `BreadcrumbList` with `dateModified`), yet scored `56/100` in RAG extractability because its `<h1>` renders empty in raw server-side HTML before client-side hydration — a classic gap for non-JS LLM fetchers.
3. **High-Intent Commercial Pages Often Skip Schema:** `supabase-vs-firebase` has the strongest editorial comparison structure in the set (7 comparison `<table>`s, 13 `<h2>`/`<h3>` headings, 0 walls of text), but ships `0` JSON-LD blocks — leaving easy AEO wins (`FAQPage`, `SoftwareApplication`, `Article`) on the table.
4. **Why Firebase Firestore Leads Overall (81/100):** It combines a clean server-rendered `<h1>`, a crisp 20-word BLUF definition, question-oriented headings, 2 tables, 2 lists, and zero dense paragraphs — proving that balanced Answer-First HTML beats schema-only optimization.

### Editorial & AEO Action Plan

Every audit — whether run via CLI or inside **[the Streamlit Web App](https://ai-readability-auditor.streamlit.app/)** — consolidates findings into a severity-grouped action plan (`HIGH`, `MEDIUM`, `LOW`) mapped to the affected pages:

![Editorial and AEO Action Plan in the Streamlit app displaying severity filters and prioritized HIGH, MEDIUM, and LOW recommendations](assets/streamlit-action-plan.png)
*Editorial & AEO Action Plan — severity-filtered diagnostics (`HIGH`, `MEDIUM`, `LOW`) with inline HTML tag callouts and affected-page badges.*

---

## Example Reports & Benchmark Data

- **[Live Interactive App](https://ai-readability-auditor.streamlit.app/)** — Audit any URL live or browse the precomputed benchmark in the browser.
- [`data/audits/`](data/audits/) — Precomputed per-URL JSON audit payloads (Supabase, Firebase, Neon).
- [`examples/devtools-benchmark-audit.md`](examples/devtools-benchmark-audit.md) — Full 4-URL competitive Markdown benchmark.
- [`examples/supabase-docs-audit.md`](examples/supabase-docs-audit.md) — Single-URL audit against Supabase's database documentation.

---

## License

MIT
