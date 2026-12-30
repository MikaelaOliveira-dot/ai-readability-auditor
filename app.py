"""
Interactive Streamlit Web UI for AI Readability & AEO/GEO Auditor.

Directly reuses the audit engine, dataclasses, and Markdown exporter from
auditor.py with zero duplicated parsing or scoring logic.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

from auditor import (
    BotAccessResult,
    CrawlerAccessAudit,
    CrawlerAccessAuditor,
    DEFAULT_TIMEOUT,
    PageAuditReport,
    RagStructureAudit,
    RagStructureAuditor,
    Recommendation,
    SchemaEntityAudit,
    StructuredDataAudit,
    StructuredDataAuditor,
    audit_url,
    build_http_session,
    compute_grade,
    normalize_url,
    render_markdown,
)
from build_dashboard import make_short_label


REPO_URL = "https://github.com/MikaelaOliveira-dot/ai-readability-auditor"
AUDITS_DIR = Path(__file__).resolve().parent / "data" / "audits"

st.set_page_config(
    page_title="AI Readability & AEO/GEO Auditor",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle DevTools-inspired dark UI polish
st.markdown(
    """
    <style>
      .block-container {
        padding-top: 2rem;
        padding-bottom: 3rem;
        max-width: 1280px;
      }
      .header-row {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        flex-wrap: wrap;
        gap: 12px;
        margin-bottom: 0.5rem;
      }
      .repo-link {
        font-size: 0.85rem;
        color: #94A3B8 !important;
        text-decoration: none;
        border: 1px solid #1F2937;
        background: #111827;
        padding: 6px 12px;
        border-radius: 8px;
        transition: border-color 0.15s ease, color 0.15s ease;
      }
      .repo-link:hover {
        border-color: #38BDF8;
        color: #38BDF8 !important;
      }
      .pill {
        display: inline-block;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        margin: 2px 4px 2px 0;
      }
      .pill-green { background: rgba(52, 211, 153, 0.16); color: #34D399; }
      .pill-red { background: rgba(248, 113, 113, 0.16); color: #F87171; }
      .pill-purple { background: rgba(167, 139, 250, 0.16); color: #A78BFA; }
      .pill-yellow { background: rgba(251, 191, 36, 0.16); color: #FBBF24; }
      .pill-blue { background: rgba(56, 189, 248, 0.16); color: #38BDF8; }
      .pill-muted { background: #1E293B; color: #94A3B8; }
      .action-card {
        background: #111827;
        border: 1px solid #1F2937;
        border-left: 4px solid #38BDF8;
        border-radius: 10px;
        padding: 12px 16px;
        margin-bottom: 10px;
      }
      .action-HIGH { border-left-color: #F87171; }
      .action-MEDIUM { border-left-color: #FBBF24; }
      .action-LOW { border-left-color: #38BDF8; }
      .action-msg {
        margin: 8px 0;
        color: #F1F5F9;
        font-size: 0.95rem;
        line-height: 1.5;
      }
      .action-msg code {
        background: #1E293B;
        color: #E2E8F0;
        padding: 1px 6px;
        border-radius: 5px;
        font-size: 0.85em;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


# =============================================================================
# Helpers: JSON Hydration & Live Execution
# =============================================================================

def report_from_dict(data: dict[str, Any]) -> PageAuditReport:
    """Rehydrate a saved data/audits/*.json dict into a PageAuditReport."""
    c_raw = data.get("crawler_access", {})
    crawler = CrawlerAccessAudit(
        robots_url=c_raw.get("robots_url", ""),
        robots_found=bool(c_raw.get("robots_found", False)),
        robots_status_code=c_raw.get("robots_status_code"),
        bot_results=[
            BotAccessResult(
                bot=b.get("bot", ""),
                purpose=b.get("purpose", ""),
                status=b.get("status", "Allowed"),
                rule=b.get("rule", ""),
            )
            for b in c_raw.get("bot_results", [])
        ],
        meta_robots=list(c_raw.get("meta_robots", [])),
        x_robots_tag=list(c_raw.get("x_robots_tag", [])),
        restrictive_flags=list(c_raw.get("restrictive_flags", [])),
        allowed_count=int(c_raw.get("allowed_count", 0)),
        total_bots=int(c_raw.get("total_bots", 8)),
        pillar_score=int(c_raw.get("pillar_score", 0)),
    )

    s_raw = data.get("structured_data", {})
    structured = StructuredDataAudit(
        jsonld_block_count=int(s_raw.get("jsonld_block_count", 0)),
        entity_count=int(s_raw.get("entity_count", 0)),
        detected_types=list(s_raw.get("detected_types", [])),
        high_value_types=list(s_raw.get("high_value_types", [])),
        entities=[
            SchemaEntityAudit(
                schema_type=e.get("schema_type", ""),
                is_high_value=bool(e.get("is_high_value", False)),
                present_fields=list(e.get("present_fields", [])),
                missing_fields=list(e.get("missing_fields", [])),
            )
            for e in s_raw.get("entities", [])
        ],
        missing_core_fields=list(s_raw.get("missing_core_fields", [])),
        pillar_score=int(s_raw.get("pillar_score", 0)),
    )

    r_raw = data.get("rag_structure", {})
    rag = RagStructureAudit(
        h1_text=r_raw.get("h1_text"),
        h1_empty_in_html=bool(r_raw.get("h1_empty_in_html", False)),
        has_bluf_intro=bool(r_raw.get("has_bluf_intro", False)),
        bluf_word_count=int(r_raw.get("bluf_word_count", 0)),
        bluf_has_definition_signal=bool(r_raw.get("bluf_has_definition_signal", False)),
        bluf_excerpt=r_raw.get("bluf_excerpt", ""),
        h2_h3_count=int(r_raw.get("h2_h3_count", 0)),
        question_heading_count=int(r_raw.get("question_heading_count", 0)),
        clear_heading_count=int(r_raw.get("clear_heading_count", 0)),
        clear_heading_ratio=float(r_raw.get("clear_heading_ratio", 0.0)),
        table_count=int(r_raw.get("table_count", 0)),
        list_count=int(r_raw.get("list_count", 0)),
        code_block_count=int(r_raw.get("code_block_count", 0)),
        paragraph_count=int(r_raw.get("paragraph_count", 0)),
        avg_paragraph_words=float(r_raw.get("avg_paragraph_words", 0.0)),
        max_paragraph_words=int(r_raw.get("max_paragraph_words", 0)),
        wall_of_text_count=int(r_raw.get("wall_of_text_count", 0)),
        total_word_count=int(r_raw.get("total_word_count", 0)),
        rag_score=int(r_raw.get("rag_score", 0)),
    )

    recs = [
        Recommendation(
            priority=rec.get("priority", "LOW"),
            pillar=rec.get("pillar", "Overall"),
            message=rec.get("message", ""),
        )
        for rec in data.get("recommendations", [])
    ]

    return PageAuditReport(
        url=data.get("url", ""),
        final_url=data.get("final_url", data.get("url", "")),
        audited_at=data.get("audited_at", ""),
        http_status=data.get("http_status"),
        response_time_ms=int(data.get("response_time_ms", 0)),
        page_title=data.get("page_title", ""),
        crawler_access=crawler,
        structured_data=structured,
        rag_structure=rag,
        overall_score=int(data.get("overall_score", 0)),
        grade=data.get("grade", "F"),
        recommendations=recs,
        error=data.get("error"),
    )


def load_precomputed_audits(audit_dir: Path = AUDITS_DIR) -> list[PageAuditReport]:
    if not audit_dir.exists():
        return []
    reports: list[PageAuditReport] = []
    for path in sorted(audit_dir.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            if isinstance(item, dict) and "url" in item:
                reports.append(report_from_dict(item))
    reports.sort(key=lambda r: r.overall_score, reverse=True)
    return reports


def run_live_audits(urls: list[str], timeout: float) -> list[PageAuditReport]:
    session = build_http_session()
    crawler_auditor = CrawlerAccessAuditor(session=session, timeout=timeout)
    structured_auditor = StructuredDataAuditor()
    rag_auditor = RagStructureAuditor()

    reports: list[PageAuditReport] = []
    progress = st.progress(0, text="Iniciando auditoria...")
    total = len(urls)
    for idx, raw_url in enumerate(urls, start=1):
        progress.progress(idx / total, text=f"Auditando ({idx}/{total}): {raw_url}")
        report = audit_url(
            raw_url=raw_url,
            session=session,
            crawler_auditor=crawler_auditor,
            structured_auditor=structured_auditor,
            rag_auditor=rag_auditor,
            timeout=timeout,
        )
        reports.append(report)
    progress.empty()
    reports.sort(key=lambda r: r.overall_score, reverse=True)
    return reports


# =============================================================================
# UI Renderers
# =============================================================================

def render_top_kpis(reports: list[PageAuditReport]) -> None:
    valid = [r for r in reports if not r.error]
    if not valid:
        st.error("Nenhuma URL foi auditada com sucesso. Verifique os erros abaixo.")
        return

    if len(valid) == 1:
        r = valid[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Overall AI-Readability", f"{r.overall_score}/100", f"Grade {r.grade}")
        c2.metric(
            "AI Crawler Access",
            f"{r.crawler_access.pillar_score}/100",
            f"{r.crawler_access.allowed_count}/{r.crawler_access.total_bots} bots allowed",
        )
        c3.metric(
            "JSON-LD Grounding",
            f"{r.structured_data.pillar_score}/100",
            f"{r.structured_data.entity_count} entity(ies)",
        )
        c4.metric(
            "RAG Extractability",
            f"{r.rag_structure.rag_score}/100",
            f"{r.rag_structure.wall_of_text_count} wall(s) of text",
        )
    else:
        avg_overall = round(sum(r.overall_score for r in valid) / len(valid))
        avg_crawler = round(sum(r.crawler_access.pillar_score for r in valid) / len(valid))
        total_allowed = sum(r.crawler_access.allowed_count for r in valid)
        total_bots = sum(r.crawler_access.total_bots for r in valid)
        avg_jsonld = round(sum(r.structured_data.pillar_score for r in valid) / len(valid))
        avg_rag = round(sum(r.rag_structure.rag_score for r in valid) / len(valid))

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "Avg AI-Readability",
            f"{avg_overall}/100",
            f"Grade {compute_grade(avg_overall)} ({len(valid)} URLs)",
        )
        c2.metric(
            "Avg AI Crawler Access",
            f"{avg_crawler}/100",
            f"{total_allowed}/{total_bots} bot checks allowed",
        )
        c3.metric("Avg JSON-LD Score", f"{avg_jsonld}/100", "Schema.org & core fields")
        c4.metric("Avg RAG Extractability", f"{avg_rag}/100", "BLUF, headings & blocks")


def render_single_page_detail(report: PageAuditReport) -> None:
    if report.error:
        st.error(f"Falha ao auditar `{report.url}`: {report.error}")
        return

    st.markdown(
        f"**URL:** [{report.final_url}]({report.final_url})  |  "
        f"**Title:** `{report.page_title or 'N/A'}`  |  "
        f"**HTTP:** `{report.http_status}` ({report.response_time_ms} ms)  |  "
        f"**Score:** `{report.overall_score}/100 (Grade {report.grade})`"
    )

    col_left, col_right = st.columns([1.15, 1])

    # Pillar 1: 8 AI Crawlers
    with col_left:
        st.subheader(
            f"Pillar 1 — AI Crawler Access ({report.crawler_access.allowed_count}/"
            f"{report.crawler_access.total_bots} Allowed)"
        )
        bot_badges_html = "".join(
            f'<span class="pill {"pill-green" if b.status == "Allowed" else "pill-red"}">'
            f'{b.bot}: {b.status}</span>'
            for b in report.crawler_access.bot_results
        )
        st.markdown(bot_badges_html, unsafe_allow_html=True)

        bot_rows = [
            {
                "Crawler": b.bot,
                "Engine / Purpose": b.purpose,
                "Status": "Allowed" if b.status == "Allowed" else "Blocked",
                "Matched Rule": b.rule,
            }
            for b in report.crawler_access.bot_results
        ]
        st.dataframe(bot_rows, width="stretch", hide_index=True)

        meta_str = ", ".join(report.crawler_access.meta_robots) or "None"
        xrobots_str = ", ".join(report.crawler_access.x_robots_tag) or "None"
        flags_str = ", ".join(report.crawler_access.restrictive_flags) or "None"
        st.caption(
            f"robots.txt: `{report.crawler_access.robots_url}` (HTTP {report.crawler_access.robots_status_code}) "
            f"| Meta Robots: `{meta_str}` | X-Robots-Tag: `{xrobots_str}` | Restrictive Flags: `{flags_str}`"
        )

    # Pillar 2 & Pillar 3
    with col_right:
        sd = report.structured_data
        st.subheader(f"Pillar 2 — JSON-LD Grounding ({sd.pillar_score}/100)")
        if sd.detected_types:
            schema_badges = "".join(
                f'<span class="pill {"pill-purple" if t in sd.high_value_types else "pill-muted"}">{t}</span>'
                for t in sd.detected_types
            )
            st.markdown(schema_badges, unsafe_allow_html=True)
            entity_rows = [
                {
                    "@type": e.schema_type,
                    "B2B/Docs Tier": "High-Value" if e.is_high_value else "Standard",
                    "Present Fields": ", ".join(e.present_fields) or "-",
                    "Missing Fields": ", ".join(e.missing_fields) or "None",
                }
                for e in sd.entities
            ]
            st.dataframe(entity_rows, width="stretch", hide_index=True)
        else:
            st.warning("Nenhum bloco JSON-LD detectado nesta página.")

        if sd.missing_core_fields:
            st.caption(f"Missing core editorial fields: `{', '.join(sd.missing_core_fields)}`")

        rag = report.rag_structure
        st.subheader(f"Pillar 3 — RAG Extractability ({rag.rag_score}/100)")
        h1_display = (
            rag.h1_text
            if rag.h1_text
            else ("Empty <h1> in SSR HTML" if rag.h1_empty_in_html else "Missing")
        )
        rag_rows = [
            {"Metric": "Primary <h1>", "Value": h1_display},
            {
                "Metric": "BLUF Intro (Post-H1)",
                "Value": f"{'Pass' if rag.has_bluf_intro else 'Needs improvement'} ({rag.bluf_word_count} words)",
            },
            {
                "Metric": "H2 / H3 Headings",
                "Value": f"{rag.h2_h3_count} total ({rag.question_heading_count} Qs, {int(rag.clear_heading_ratio * 100)}% clear)",
            },
            {
                "Metric": "Citable Structured Blocks",
                "Value": f"{rag.table_count} tables | {rag.list_count} lists | {rag.code_block_count} code blocks",
            },
            {
                "Metric": "Walls of Text (>120 words)",
                "Value": f"{rag.wall_of_text_count} blocks (max {rag.max_paragraph_words}w, avg {rag.avg_paragraph_words}w)",
            },
            {
                "Metric": "Main Content Volume",
                "Value": f"{rag.total_word_count} words across {rag.paragraph_count} paragraphs",
            },
        ]
        st.dataframe(rag_rows, width="stretch", hide_index=True)


def format_action_message(message: str) -> str:
    """Escape HTML safely and render tag mentions like <h1> as inline <code>."""
    escaped = html.escape(message)
    return re.sub(r"&lt;(/?[a-zA-Z0-9]+)&gt;", r"<code>&lt;\1&gt;</code>", escaped)


def render_action_plan(reports: list[PageAuditReport]) -> None:
    st.subheader("Editorial & AEO Action Plan")

    grouped: dict[tuple[str, str, str], list[str]] = {}
    for report in reports:
        label = make_short_label(report.final_url or report.url)
        for rec in report.recommendations:
            key = (rec.priority, rec.pillar, rec.message)
            grouped.setdefault(key, [])
            if label not in grouped[key]:
                grouped[key].append(label)

    if not grouped:
        st.success("Nenhum gargalo crítico encontrado.")
        return

    priorities = ["HIGH", "MEDIUM", "LOW"]
    pill_class_map = {"HIGH": "pill-red", "MEDIUM": "pill-yellow", "LOW": "pill-blue"}

    selected = st.multiselect(
        "Filtrar por severidade",
        options=priorities,
        default=priorities,
        label_visibility="collapsed",
    )

    for priority in priorities:
        if priority not in selected:
            continue
        items = [(p, pil, msg, pages) for (p, pil, msg), pages in grouped.items() if p == priority]
        if not items:
            continue
        items.sort(key=lambda x: len(x[3]), reverse=True)

        st.markdown(f"#### {priority} Priority ({len(items)})")
        for prio, pillar, msg, pages in items:
            safe_pillar = html.escape(pillar)
            safe_msg = format_action_message(msg)
            pages_html = "".join(
                f'<span class="pill pill-muted">{html.escape(pg)}</span>' for pg in pages
            )
            st.markdown(
                f"""
                <div class="action-card action-{prio}">
                  <div>
                    <span class="pill {pill_class_map[prio]}">{prio}</span>
                    <span class="pill pill-purple">{safe_pillar}</span>
                  </div>
                  <p class="action-msg">{safe_msg}</p>
                  <div>{pages_html}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_downloads(reports: list[PageAuditReport]) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    md_content = render_markdown(reports)
    json_payload: Any = asdict(reports[0]) if len(reports) == 1 else [asdict(r) for r in reports]
    json_content = json.dumps(json_payload, indent=2, ensure_ascii=False)

    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button(
        label="⬇ Download Markdown Report (.md)",
        data=md_content,
        file_name=f"ai-readability-audit-{timestamp}.md",
        mime="text/markdown",
        width="stretch",
    )
    d2.download_button(
        label="⬇ Download JSON Report (.json)",
        data=json_content,
        file_name=f"ai-readability-audit-{timestamp}.json",
        mime="application/json",
        width="stretch",
    )


# =============================================================================
# Main Layout
# =============================================================================

st.markdown(
    f"""
    <div class="header-row">
      <div>
        <h1 style="margin: 0; font-size: 2rem;">AI Readability &amp; AEO/GEO Auditor</h1>
        <p style="color: #94A3B8; margin-top: 4px; font-size: 0.98rem;">
          Auditoria técnica de prontidão para motores de resposta de IA (ChatGPT Search, Claude, Perplexity e Google AI Overviews)
          nos 3 pilares: <strong>Crawler Access</strong> (30%), <strong>JSON-LD Grounding</strong> (20%) e <strong>RAG Extractability</strong> (50%).
        </p>
      </div>
      <a class="repo-link" href="{REPO_URL}" target="_blank" rel="noopener noreferrer">
        GitHub Repository ↗
      </a>
    </div>
    """,
    unsafe_allow_html=True,
)

# Sidebar Controls
with st.sidebar:
    st.header("Configuração da Auditoria")
    mode = st.radio(
        "Modo de operação",
        options=[
            "Auditar URL ao vivo",
            "Carregar Benchmark Pré-computado (Supabase vs. Firebase vs. Neon)",
        ],
        index=0,
    )

    if mode == "Auditar URL ao vivo":
        raw_input = st.text_area(
            "URLs para auditar (uma por linha)",
            value="https://supabase.com/docs/guides/database/overview",
            height=130,
            help="Insira uma ou mais URLs (uma por linha) para auditar em tempo real.",
        )
        timeout_sec = st.slider(
            "Timeout HTTP (segundos)",
            min_value=5.0,
            max_value=30.0,
            value=float(DEFAULT_TIMEOUT),
            step=1.0,
        )
        run_clicked = st.button(
            "Executar Auditoria AEO/GEO",
            type="primary",
            width="stretch",
        )

        if run_clicked:
            parsed_urls = [
                line.strip()
                for line in raw_input.splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
            # Deduplicate preserving order
            seen: set[str] = set()
            unique_urls: list[str] = []
            for u in parsed_urls:
                norm = normalize_url(u)
                if norm not in seen:
                    seen.add(norm)
                    unique_urls.append(u)

            if not unique_urls:
                st.warning("Informe pelo menos uma URL válida.")
            else:
                st.session_state["reports"] = run_live_audits(unique_urls, timeout_sec)
                st.session_state["source_mode"] = "live"
    else:
        st.info(
            "Carrega os relatórios JSON pré-computados salvos em `data/audits/` "
            "(Supabase Docs, Supabase vs. Firebase, Neon Docs e Firebase Firestore)."
        )
        if st.button(
            "Carregar Benchmark",
            type="primary",
            width="stretch",
        ) or st.session_state.get("source_mode") != "precomputed":
            precomputed = load_precomputed_audits(AUDITS_DIR)
            if not precomputed:
                st.error("Nenhum arquivo JSON encontrado em `data/audits/`.")
            else:
                st.session_state["reports"] = precomputed
                st.session_state["source_mode"] = "precomputed"

    st.divider()
    st.caption(
        "Motor 100% open-source reutilizando diretamente `auditor.py` "
        "(RFC 9309 robots.txt, extruct JSON-LD e análise semântica RAG)."
    )


# Main Results Display
reports: list[PageAuditReport] = st.session_state.get("reports", [])

if not reports:
    st.info(
        "Selecione um modo na barra lateral e clique em **Executar Auditoria AEO/GEO** "
        "ou carregue o **Benchmark Pré-computado** para visualizar os resultados."
    )
else:
    render_top_kpis(reports)
    st.divider()

    # If multiple URLs were audited, show comparative overview table first
    if len(reports) > 1:
        st.subheader("Resumo Comparativo")
        overview_rows = []
        for r in reports:
            bot_map = {b.bot: b.status for b in r.crawler_access.bot_results}
            overview_rows.append(
                {
                    "Page": make_short_label(r.final_url or r.url),
                    "Overall": f"{r.overall_score}/100 ({r.grade})",
                    "Crawlers": f"{r.crawler_access.allowed_count}/{r.crawler_access.total_bots}",
                    "GPTBot": bot_map.get("GPTBot", "-"),
                    "OAI-SearchBot": bot_map.get("OAI-SearchBot", "-"),
                    "ClaudeBot": bot_map.get("ClaudeBot", "-"),
                    "PerplexityBot": bot_map.get("PerplexityBot", "-"),
                    "JSON-LD": f"{r.structured_data.pillar_score}/100",
                    "Schemas": ", ".join(r.structured_data.detected_types) or "None",
                    "RAG": f"{r.rag_structure.rag_score}/100",
                }
            )
        st.dataframe(overview_rows, width="stretch", hide_index=True)

        tabs = st.tabs([make_short_label(r.final_url or r.url) for r in reports])
        for tab, rep in zip(tabs, reports):
            with tab:
                render_single_page_detail(rep)
    else:
        render_single_page_detail(reports[0])

    st.divider()
    render_action_plan(reports)

    st.divider()
    st.subheader("Exportar Relatório")
    render_downloads(reports)
