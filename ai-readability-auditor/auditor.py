#!/usr/bin/env python3
"""
AI Readability & AEO/GEO Auditor CLI.

Audits web pages for crawlability, structured entity extraction, and RAG
(Retrieval-Augmented Generation) readiness across major AI answer engines
(ChatGPT Search, Claude, Perplexity, and Google AI Overviews).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import extruct
import requests
from bs4 import BeautifulSoup, Tag
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text


# =============================================================================
# Constants & Configuration
# =============================================================================

DEFAULT_TIMEOUT = 15.0
DEFAULT_AUDIT_DIR = Path("data") / "audits"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

AI_CRAWLERS: list[tuple[str, str]] = [
    ("GPTBot", "OpenAI model training"),
    ("OAI-SearchBot", "ChatGPT Search indexing"),
    ("ChatGPT-User", "ChatGPT live browsing"),
    ("ClaudeBot", "Anthropic indexing & training"),
    ("Claude-Web", "Claude web retrieval"),
    ("Google-Extended", "Google Gemini / AI training control"),
    ("PerplexityBot", "Perplexity answer engine"),
    ("CCBot", "Common Crawl pretraining corpus"),
]

RESTRICTIVE_DIRECTIVES = {
    "noai",
    "noimageai",
    "noindex",
    "none",
    "nosnippet",
    "max-snippet:0",
}

HIGH_VALUE_SCHEMAS = {
    "SoftwareApplication",
    "TechArticle",
    "Article",
    "FAQPage",
    "HowTo",
    "BreadcrumbList",
    "Organization",
}

SCHEMA_REQUIRED_FIELDS: dict[str, list[str]] = {
    "Article": ["headline", "description", "author", "dateModified"],
    "TechArticle": ["headline", "description", "author", "dateModified"],
    "BlogPosting": ["headline", "description", "author", "dateModified"],
    "NewsArticle": ["headline", "description", "author", "dateModified"],
    "SoftwareApplication": ["name", "description", "applicationCategory", "operatingSystem"],
    "FAQPage": ["mainEntity"],
    "HowTo": ["name", "step"],
    "BreadcrumbList": ["itemListElement"],
    "Organization": ["name", "url", "logo"],
}

CORE_EDITORIAL_FIELDS = ["headline", "description", "author", "dateModified"]

QUESTION_STARTERS = (
    "what",
    "how",
    "why",
    "when",
    "where",
    "which",
    "who",
    "can",
    "could",
    "does",
    "do",
    "is",
    "are",
    "should",
    "will",
    "como",
    "o que",
    "por que",
    "quando",
    "onde",
    "qual",
)

BLUF_SIGNAL_PATTERNS = re.compile(
    r"\b(is a|is an|are |provides|enables|allows|lets you|refers to|helps|"
    r"supports|offers|uses|consists of|represents|gives you|designed to|"
    r"é um|é uma|permite|oferece|fornece)\b",
    re.IGNORECASE,
)

WALL_OF_TEXT_WORD_LIMIT = 120


# =============================================================================
# Data Models
# =============================================================================

@dataclass
class BotAccessResult:
    bot: str
    purpose: str
    status: str  # "Allowed" or "Blocked"
    rule: str


@dataclass
class CrawlerAccessAudit:
    robots_url: str
    robots_found: bool
    robots_status_code: int | None
    bot_results: list[BotAccessResult] = field(default_factory=list)
    meta_robots: list[str] = field(default_factory=list)
    x_robots_tag: list[str] = field(default_factory=list)
    restrictive_flags: list[str] = field(default_factory=list)
    allowed_count: int = 0
    total_bots: int = len(AI_CRAWLERS)
    pillar_score: int = 0  # 0-100


@dataclass
class SchemaEntityAudit:
    schema_type: str
    is_high_value: bool
    present_fields: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)


@dataclass
class StructuredDataAudit:
    jsonld_block_count: int = 0
    entity_count: int = 0
    detected_types: list[str] = field(default_factory=list)
    high_value_types: list[str] = field(default_factory=list)
    entities: list[SchemaEntityAudit] = field(default_factory=list)
    missing_core_fields: list[str] = field(default_factory=list)
    pillar_score: int = 0  # 0-100


@dataclass
class RagStructureAudit:
    h1_text: str | None = None
    h1_empty_in_html: bool = False
    has_bluf_intro: bool = False
    bluf_word_count: int = 0
    bluf_has_definition_signal: bool = False
    bluf_excerpt: str = ""
    h2_h3_count: int = 0
    question_heading_count: int = 0
    clear_heading_count: int = 0
    clear_heading_ratio: float = 0.0
    table_count: int = 0
    list_count: int = 0
    code_block_count: int = 0
    paragraph_count: int = 0
    avg_paragraph_words: float = 0.0
    max_paragraph_words: int = 0
    wall_of_text_count: int = 0
    total_word_count: int = 0
    rag_score: int = 0  # 0-100


@dataclass
class Recommendation:
    priority: str  # "HIGH", "MEDIUM", "LOW"
    pillar: str
    message: str


@dataclass
class PageAuditReport:
    url: str
    final_url: str
    audited_at: str
    http_status: int | None
    response_time_ms: int
    page_title: str
    crawler_access: CrawlerAccessAudit
    structured_data: StructuredDataAudit
    rag_structure: RagStructureAudit
    overall_score: int
    grade: str
    recommendations: list[Recommendation] = field(default_factory=list)
    error: str | None = None


# =============================================================================
# HTTP Client Utilities
# =============================================================================

def normalize_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = f"https://{url}"
    return url


def url_to_slug(url: str) -> str:
    parsed = urlparse(normalize_url(url))
    raw_slug = f"{parsed.netloc}{parsed.path}".strip("/")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", raw_slug).strip("-").lower()
    return slug[:120] or "audit"


def load_urls_from_file(batch_path: Path) -> list[str]:
    if not batch_path.exists():
        raise FileNotFoundError(f"Batch URL file not found: {batch_path}")
    urls: list[str] = []
    for line in batch_path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        urls.append(cleaned)
    return urls


def build_http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate",
            "Cache-Control": "no-cache",
        }
    )
    return session


# =============================================================================
# Pillar 1: AI Crawler Access (RFC 9309 robots.txt + Meta/Header Robots)
# =============================================================================

class RobotsTxtParser:
    """Lightweight RFC 9309-compliant robots.txt evaluator."""

    def __init__(self, content: str) -> None:
        self.groups: dict[str, list[tuple[str, str]]] = {}
        self._parse(content)

    def _parse(self, content: str) -> None:
        current_agents: list[str] = []
        seen_rule_in_group = False

        for raw_line in content.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue

            directive, value = line.split(":", 1)
            directive = directive.strip().lower()
            value = value.strip()

            if directive == "user-agent":
                if seen_rule_in_group:
                    current_agents = []
                    seen_rule_in_group = False
                agent = value.lower()
                if agent:
                    current_agents.append(agent)
                    self.groups.setdefault(agent, [])
            elif directive in ("allow", "disallow") and current_agents:
                seen_rule_in_group = True
                for agent in current_agents:
                    self.groups[agent].append((directive, value))

    @staticmethod
    def _pattern_matches(pattern: str, target_path: str) -> bool:
        if pattern == "":
            return False
        anchored_end = pattern.endswith("$")
        body = pattern[:-1] if anchored_end else pattern
        regex = "^" + re.escape(body).replace(r"\*", ".*")
        if anchored_end:
            regex += "$"
        return re.match(regex, target_path) is not None

    def evaluate(self, user_agent: str, path: str) -> tuple[bool, str]:
        """Return (is_allowed, matched_rule_description)."""
        ua_lower = user_agent.lower()

        # RFC 9309: Prefer the most specific matching user-agent group; fall back to '*'
        matched_agent_key: str | None = None
        if ua_lower in self.groups:
            matched_agent_key = ua_lower
        else:
            # Prefix/substring match for product token variants
            candidates = [
                key
                for key in self.groups
                if key != "*" and (ua_lower.startswith(key) or key.startswith(ua_lower))
            ]
            if candidates:
                matched_agent_key = max(candidates, key=len)
            elif "*" in self.groups:
                matched_agent_key = "*"

        if matched_agent_key is None:
            return True, "No matching group (Allowed)"

        rules = self.groups[matched_agent_key]
        scope_label = "Wildcard (*)" if matched_agent_key == "*" else f"Explicit ({user_agent})"

        best_match: tuple[int, int, str, str] | None = None
        # Tuple order: (pattern_len, allow_priority, directive, pattern)
        for directive, pattern in rules:
            if directive == "disallow" and pattern == "":
                # Empty Disallow explicitly allows everything at lowest specificity
                candidate = (0, 1, "allow", "(empty disallow)")
                if best_match is None or candidate[:2] > best_match[:2]:
                    best_match = candidate
                continue

            if self._pattern_matches(pattern, path):
                allow_priority = 1 if directive == "allow" else 0
                candidate = (len(pattern), allow_priority, directive, pattern)
                if best_match is None or candidate[:2] > best_match[:2]:
                    best_match = candidate

        if best_match is None:
            return True, f"{scope_label}: No blocking rule"

        _, _, directive, pattern = best_match
        is_allowed = directive == "allow"
        verb = "Allow" if is_allowed else "Disallow"
        return is_allowed, f"{scope_label}: {verb} {pattern}"


class CrawlerAccessAuditor:
    """Pillar 1: Checks robots.txt for AI bots and page-level robots directives."""

    def __init__(self, session: requests.Session, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.session = session
        self.timeout = timeout
        self._robots_cache: dict[str, tuple[int | None, str | None]] = {}

    def _fetch_robots_txt(self, robots_url: str) -> tuple[int | None, str | None]:
        if robots_url in self._robots_cache:
            return self._robots_cache[robots_url]
        try:
            resp = self.session.get(robots_url, timeout=(5.0, self.timeout), allow_redirects=True)
            result = (resp.status_code, resp.text if resp.status_code == 200 else None)
        except requests.RequestException:
            result = (None, None)
        self._robots_cache[robots_url] = result
        return result

    def audit(
        self,
        url: str,
        soup: BeautifulSoup,
        response_headers: requests.structures.CaseInsensitiveDict[str],
    ) -> CrawlerAccessAudit:
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        target_path = parsed.path or "/"
        if parsed.query:
            target_path = f"{target_path}?{parsed.query}"

        status_code, robots_text = self._fetch_robots_txt(robots_url)
        robots_found = status_code == 200 and robots_text is not None

        bot_results: list[BotAccessResult] = []
        if robots_found and robots_text is not None:
            parser = RobotsTxtParser(robots_text)
            for bot_name, purpose in AI_CRAWLERS:
                allowed, rule_desc = parser.evaluate(bot_name, target_path)
                bot_results.append(
                    BotAccessResult(
                        bot=bot_name,
                        purpose=purpose,
                        status="Allowed" if allowed else "Blocked",
                        rule=rule_desc,
                    )
                )
        elif status_code is not None and 500 <= status_code < 600:
            # RFC 9309: 5xx on robots.txt implies temporary full disallow
            for bot_name, purpose in AI_CRAWLERS:
                bot_results.append(
                    BotAccessResult(
                        bot=bot_name,
                        purpose=purpose,
                        status="Blocked",
                        rule=f"robots.txt HTTP {status_code} (temporary disallow)",
                    )
                )
        else:
            default_rule = (
                "No robots.txt (HTTP 404 - Allowed)"
                if status_code == 404
                else "robots.txt unavailable (Default Allowed)"
            )
            for bot_name, purpose in AI_CRAWLERS:
                bot_results.append(
                    BotAccessResult(
                        bot=bot_name,
                        purpose=purpose,
                        status="Allowed",
                        rule=default_rule,
                    )
                )

        # Inspect <meta name="robots"> and bot-specific meta tags
        meta_robots: list[str] = []
        for meta in soup.find_all("meta"):
            name_attr = (meta.get("name") or "").strip().lower()
            content_attr = (meta.get("content") or "").strip()
            if content_attr and (
                name_attr in {"robots", "googlebot", "bingbot", "gptbot", "claudebot"}
            ):
                meta_robots.append(f"{name_attr}: {content_attr}")

        # Inspect HTTP X-Robots-Tag header
        x_robots_tag: list[str] = []
        raw_x_robots = response_headers.get("X-Robots-Tag")
        if raw_x_robots:
            x_robots_tag = [part.strip() for part in raw_x_robots.split(",") if part.strip()]

        # Identify restrictive AI / indexing flags
        restrictive_flags: list[str] = []
        combined_directives = " ".join(meta_robots + x_robots_tag).lower()
        tokens = re.findall(r"[a-z0-9\-]+(?::[a-z0-9\-]+)?", combined_directives)
        for token in tokens:
            if token in RESTRICTIVE_DIRECTIVES and token not in restrictive_flags:
                restrictive_flags.append(token)

        allowed_count = sum(1 for item in bot_results if item.status == "Allowed")
        bot_ratio = allowed_count / len(AI_CRAWLERS) if AI_CRAWLERS else 1.0
        score = round(bot_ratio * 80)
        if not restrictive_flags:
            score += 20
        else:
            penalty = min(20, len(restrictive_flags) * 10)
            score += max(0, 20 - penalty)
            if "noindex" in restrictive_flags or "none" in restrictive_flags or "noai" in restrictive_flags:
                score = max(0, score - 25)

        return CrawlerAccessAudit(
            robots_url=robots_url,
            robots_found=robots_found,
            robots_status_code=status_code,
            bot_results=bot_results,
            meta_robots=meta_robots,
            x_robots_tag=x_robots_tag,
            restrictive_flags=restrictive_flags,
            allowed_count=allowed_count,
            total_bots=len(AI_CRAWLERS),
            pillar_score=min(100, max(0, score)),
        )


# =============================================================================
# Pillar 2: Structured Data & Entities (JSON-LD / Schema.org)
# =============================================================================

class StructuredDataAuditor:
    """Pillar 2: Extracts JSON-LD via extruct and audits B2B/Docs Schema.org coverage."""

    @staticmethod
    def _clean_type_name(raw_type: str) -> str:
        cleaned = raw_type.strip()
        cleaned = re.sub(r"^https?://schema\.org/", "", cleaned, flags=re.IGNORECASE)
        return cleaned

    def _flatten_entities(self, node: Any) -> list[dict[str, Any]]:
        entities: list[dict[str, Any]] = []
        if isinstance(node, list):
            for item in node:
                entities.extend(self._flatten_entities(item))
        elif isinstance(node, dict):
            if "@graph" in node:
                entities.extend(self._flatten_entities(node["@graph"]))
            if "@type" in node:
                entities.append(node)
        return entities

    def audit(self, html: str, base_url: str) -> StructuredDataAudit:
        try:
            extracted = extruct.extract(
                html,
                base_url=base_url,
                syntaxes=["json-ld"],
                errors="ignore",
            )
            jsonld_blocks = extracted.get("json-ld", []) or []
        except Exception:
            jsonld_blocks = []

        raw_entities = self._flatten_entities(jsonld_blocks)

        detected_types: list[str] = []
        high_value_types: list[str] = []
        entity_audits: list[SchemaEntityAudit] = []
        present_core_fields: set[str] = set()

        for entity in raw_entities:
            raw_type = entity.get("@type")
            types = raw_type if isinstance(raw_type, list) else [raw_type]
            for t in types:
                if not isinstance(t, str) or not t.strip():
                    continue
                schema_type = self._clean_type_name(t)
                if schema_type not in detected_types:
                    detected_types.append(schema_type)

                is_high_value = schema_type in HIGH_VALUE_SCHEMAS
                if is_high_value and schema_type not in high_value_types:
                    high_value_types.append(schema_type)

                required_fields = SCHEMA_REQUIRED_FIELDS.get(
                    schema_type, ["name", "description"]
                )
                present_fields: list[str] = []
                missing_fields: list[str] = []
                for field_name in required_fields:
                    val = entity.get(field_name)
                    if val is not None and val != "" and val != []:
                        present_fields.append(field_name)
                    else:
                        missing_fields.append(field_name)

                for core_field in CORE_EDITORIAL_FIELDS:
                    val = entity.get(core_field)
                    if val is not None and val != "" and val != []:
                        present_core_fields.add(core_field)

                entity_audits.append(
                    SchemaEntityAudit(
                        schema_type=schema_type,
                        is_high_value=is_high_value,
                        present_fields=present_fields,
                        missing_fields=missing_fields,
                    )
                )

        missing_core_fields = [
            f for f in CORE_EDITORIAL_FIELDS if f not in present_core_fields
        ]

        # Score Pillar 2 (0-100)
        score = 0
        if jsonld_blocks:
            score += 35
        if high_value_types:
            # Up to 40 pts for high-value SaaS/Docs schemas (20 pts each, capped at 40)
            score += min(40, len(high_value_types) * 20)
        if entity_audits:
            core_coverage = len(present_core_fields) / len(CORE_EDITORIAL_FIELDS)
            score += round(core_coverage * 25)

        return StructuredDataAudit(
            jsonld_block_count=len(jsonld_blocks),
            entity_count=len(entity_audits),
            detected_types=detected_types,
            high_value_types=high_value_types,
            entities=entity_audits,
            missing_core_fields=missing_core_fields,
            pillar_score=min(100, score),
        )


# =============================================================================
# Pillar 3: Answer-First Structure & RAG Extractability (0-100)
# =============================================================================

class RagStructureAuditor:
    """Pillar 3: Evaluates main content extractability, BLUF, headings, and density."""

    @staticmethod
    def _word_count(text: str) -> int:
        return len(re.findall(r"\b\w+(?:['’-]\w+)*\b", text))

    @staticmethod
    def _clean_text(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _extract_main_content(html: str) -> Tag:
        soup = BeautifulSoup(html, "lxml")

        # Always remove non-visible / non-textual noise
        for tag in soup.find_all(["script", "style", "noscript", "svg", "iframe", "template"]):
            tag.decompose()

        # Prefer semantic main content containers
        main_container = (
            soup.find("main")
            or soup.find("article")
            or soup.find(attrs={"role": "main"})
            or soup.body
            or soup
        )

        # Strip chrome inside container: nav, footer, aside, and non-title headers
        for tag in list(main_container.find_all(["nav", "footer", "aside"])):
            tag.decompose()

        for header_tag in list(main_container.find_all("header")):
            # Preserve semantic <article><header><h1>...</h1></header> if it holds the page H1
            if header_tag.find("h1") is None:
                header_tag.decompose()

        return main_container

    @staticmethod
    def _is_question_heading(text: str) -> bool:
        lower = text.strip().lower()
        if lower.endswith("?"):
            return True
        return any(
            lower.startswith(f"{starter} ") for starter in QUESTION_STARTERS
        )

    @classmethod
    def _is_clear_topic_heading(cls, text: str) -> bool:
        words = cls._word_count(text)
        if cls._is_question_heading(text):
            return True
        # Clear topical headings are concise and specific (2-12 words)
        generic_headings = {
            "more",
            "links",
            "resources",
            "related",
            "summary",
            "conclusion",
            "next steps",
            "references",
        }
        return 2 <= words <= 12 and text.strip().lower() not in generic_headings

    def audit(self, html: str) -> RagStructureAudit:
        root = self._extract_main_content(html)

        # 1. H1 & BLUF (Bottom Line Up Front) check
        all_h1s = root.find_all("h1")
        h1_tag: Tag | None = None
        h1_text: str | None = None
        h1_empty_in_html = False
        for candidate in all_h1s:
            text = self._clean_text(candidate.get_text(" ", strip=True))
            if text:
                h1_tag = candidate
                h1_text = text
                break
        if h1_tag is None and all_h1s:
            h1_tag = all_h1s[0]
            h1_empty_in_html = True

        bluf_paragraph: Tag | None = None
        if h1_tag is not None:
            for elem in h1_tag.find_all_next(["p", "h2", "h3"]):
                if elem.name in ("h2", "h3"):
                    break
                if elem.find_parent("pre"):
                    continue
                p_text = self._clean_text(elem.get_text(" ", strip=True))
                if self._word_count(p_text) >= 6:
                    bluf_paragraph = elem
                    break

        bluf_word_count = 0
        bluf_has_definition_signal = False
        bluf_excerpt = ""
        has_bluf_intro = False

        if bluf_paragraph is not None:
            bluf_text = self._clean_text(bluf_paragraph.get_text(" ", strip=True))
            bluf_word_count = self._word_count(bluf_text)
            bluf_has_definition_signal = bool(BLUF_SIGNAL_PATTERNS.search(bluf_text))
            bluf_excerpt = bluf_text[:160] + ("..." if len(bluf_text) > 160 else "")
            has_bluf_intro = 10 <= bluf_word_count <= 90

        # 2. Headings (H2 / H3) analysis
        headings = root.find_all(["h2", "h3"])
        heading_texts = [
            self._clean_text(h.get_text(" ", strip=True))
            for h in headings
            if self._clean_text(h.get_text(" ", strip=True))
        ]
        h2_h3_count = len(heading_texts)
        question_heading_count = sum(
            1 for text in heading_texts if self._is_question_heading(text)
        )
        clear_heading_count = sum(
            1 for text in heading_texts if self._is_clear_topic_heading(text)
        )
        clear_heading_ratio = (
            round(clear_heading_count / h2_h3_count, 3) if h2_h3_count > 0 else 0.0
        )

        # 3. Citable structured elements (tables, lists, code blocks)
        table_count = len(root.find_all("table"))
        list_count = sum(
            1
            for lst in root.find_all(["ul", "ol"])
            if len(lst.find_all("li", recursive=False)) >= 2
        )
        code_block_count = len(root.find_all("pre"))

        # 4. Paragraph density & walls of text (> 120 words)
        paragraphs = [
            p
            for p in root.find_all("p")
            if p.find_parent("pre") is None
        ]
        p_word_counts = [
            self._word_count(self._clean_text(p.get_text(" ", strip=True)))
            for p in paragraphs
        ]
        p_word_counts = [wc for wc in p_word_counts if wc >= 4]

        paragraph_count = len(p_word_counts)
        avg_paragraph_words = (
            round(sum(p_word_counts) / paragraph_count, 1) if paragraph_count else 0.0
        )
        max_paragraph_words = max(p_word_counts) if p_word_counts else 0
        wall_of_text_count = sum(
            1 for wc in p_word_counts if wc > WALL_OF_TEXT_WORD_LIMIT
        )

        total_word_count = self._word_count(self._clean_text(root.get_text(" ", strip=True)))

        # 5. Compute RAG Structure Score (0-100)
        rag_score = 0

        # BLUF & H1 (max 25 pts)
        if h1_text:
            rag_score += 5
        if bluf_paragraph is not None:
            if 12 <= bluf_word_count <= 75:
                rag_score += 17
            elif 8 <= bluf_word_count <= 105:
                rag_score += 12
            elif bluf_word_count <= WALL_OF_TEXT_WORD_LIMIT:
                rag_score += 8
            else:
                rag_score += 4
            if bluf_has_definition_signal:
                rag_score += 3

        # Heading structure & clarity (max 25 pts)
        if h2_h3_count >= 3:
            rag_score += 10
        elif h2_h3_count >= 1:
            rag_score += 6
        rag_score += round(clear_heading_ratio * 12)
        if question_heading_count >= 1:
            rag_score += 3

        # Citable structured elements (max 30 pts)
        # Lists (up to 12), Code blocks (up to 10), Tables (up to 8)
        list_pts = min(12, list_count * 4)
        code_pts = min(10, code_block_count * 5)
        table_pts = min(8, table_count * 8)
        # Allow strong list+table or list+code combinations to score well
        rag_score += min(30, list_pts + code_pts + table_pts)

        # Conciseness / anti-wall-of-text (max 20 pts)
        if paragraph_count > 0:
            density_pts = max(0, 20 - (wall_of_text_count * 5))
            if avg_paragraph_words > 85:
                density_pts = max(0, density_pts - 4)
            rag_score += density_pts
        elif total_word_count >= 100:
            rag_score += 10

        return RagStructureAudit(
            h1_text=h1_text,
            h1_empty_in_html=h1_empty_in_html,
            has_bluf_intro=has_bluf_intro,
            bluf_word_count=bluf_word_count,
            bluf_has_definition_signal=bluf_has_definition_signal,
            bluf_excerpt=bluf_excerpt,
            h2_h3_count=h2_h3_count,
            question_heading_count=question_heading_count,
            clear_heading_count=clear_heading_count,
            clear_heading_ratio=clear_heading_ratio,
            table_count=table_count,
            list_count=list_count,
            code_block_count=code_block_count,
            paragraph_count=paragraph_count,
            avg_paragraph_words=avg_paragraph_words,
            max_paragraph_words=max_paragraph_words,
            wall_of_text_count=wall_of_text_count,
            total_word_count=total_word_count,
            rag_score=min(100, max(0, rag_score)),
        )


# =============================================================================
# Diagnostics & Overall Scoring Engine
# =============================================================================

def compute_grade(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    if score >= 55:
        return "D"
    return "F"


def build_recommendations(
    crawler: CrawlerAccessAudit,
    structured: StructuredDataAudit,
    rag: RagStructureAudit,
) -> list[Recommendation]:
    recs: list[Recommendation] = []

    # Pillar 1 recommendations
    blocked_bots = [b.bot for b in crawler.bot_results if b.status == "Blocked"]
    if blocked_bots:
        priority_bots = [
            b for b in blocked_bots if b in ("OAI-SearchBot", "PerplexityBot", "Claude-Web", "GPTBot")
        ]
        if priority_bots:
            recs.append(
                Recommendation(
                    priority="HIGH",
                    pillar="Crawler Access",
                    message=f"Unblock key AI search/retrieval bots in robots.txt: {', '.join(priority_bots)}",
                )
            )
        other_blocked = [b for b in blocked_bots if b not in priority_bots]
        if other_blocked:
            recs.append(
                Recommendation(
                    priority="MEDIUM",
                    pillar="Crawler Access",
                    message=f"Review robots.txt blocks for AI crawlers: {', '.join(other_blocked)}",
                )
            )

    if crawler.restrictive_flags:
        recs.append(
            Recommendation(
                priority="HIGH",
                pillar="Crawler Access",
                message=(
                    "Restrictive meta/header directives detected "
                    f"({', '.join(crawler.restrictive_flags)}); verify they do not block AI citations."
                ),
            )
        )

    # Pillar 2 recommendations
    if structured.jsonld_block_count == 0:
        recs.append(
            Recommendation(
                priority="HIGH",
                pillar="Structured Data",
                message=(
                    "Add JSON-LD structured data (e.g., TechArticle, SoftwareApplication, "
                    "FAQPage, or BreadcrumbList) to improve entity grounding."
                ),
            )
        )
    else:
        if "FAQPage" not in structured.detected_types:
            recs.append(
                Recommendation(
                    priority="MEDIUM",
                    pillar="Structured Data",
                    message="Add FAQPage schema for key Q&A sections to boost answer-engine extraction.",
                )
            )
        if not structured.high_value_types:
            recs.append(
                Recommendation(
                    priority="MEDIUM",
                    pillar="Structured Data",
                    message=(
                        "Add a high-value B2B/docs schema type "
                        "(TechArticle, SoftwareApplication, HowTo, or BreadcrumbList)."
                    ),
                )
            )
        if structured.missing_core_fields:
            recs.append(
                Recommendation(
                    priority="MEDIUM",
                    pillar="Structured Data",
                    message=(
                        "Populate missing core JSON-LD fields for freshness & authority: "
                        f"{', '.join(structured.missing_core_fields)}."
                    ),
                )
            )

    # Pillar 3 recommendations
    if rag.h1_empty_in_html:
        recs.append(
            Recommendation(
                priority="HIGH",
                pillar="RAG Structure",
                message=(
                    "Ensure the <h1> renders visible text in server-side HTML "
                    "(an empty <h1> tag was found — likely client-side hydrated)."
                ),
            )
        )
    elif not rag.h1_text:
        recs.append(
            Recommendation(
                priority="HIGH",
                pillar="RAG Structure",
                message="Add a clear, descriptive <h1> heading to anchor the page topic.",
            )
        )
    elif not rag.has_bluf_intro:
        recs.append(
            Recommendation(
                priority="HIGH",
                pillar="RAG Structure",
                message=(
                    "Add a concise BLUF (Bottom Line Up Front) definition paragraph "
                    "(20–75 words) directly below the <h1>."
                ),
            )
        )

    if rag.wall_of_text_count > 0:
        plural = "block" if rag.wall_of_text_count == 1 else "blocks"
        recs.append(
            Recommendation(
                priority="HIGH" if rag.wall_of_text_count >= 3 else "MEDIUM",
                pillar="RAG Structure",
                message=(
                    f"Break up {rag.wall_of_text_count} dense text {plural} "
                    f"(>{WALL_OF_TEXT_WORD_LIMIT} words) into shorter paragraphs or bullet lists."
                ),
            )
        )

    if rag.table_count == 0:
        recs.append(
            Recommendation(
                priority="LOW",
                pillar="RAG Structure",
                message="Add a summary or comparison <table> where applicable to increase RAG citability.",
            )
        )

    if rag.list_count == 0:
        recs.append(
            Recommendation(
                priority="MEDIUM",
                pillar="RAG Structure",
                message="Use structured bulleted or numbered lists (<ul>/<ol>) for steps, specs, or key takeaways.",
            )
        )

    if rag.h2_h3_count > 0 and rag.question_heading_count == 0:
        recs.append(
            Recommendation(
                priority="LOW",
                pillar="RAG Structure",
                message="Reframe select <h2>/<h3> headings as direct user questions to match conversational queries.",
            )
        )

    if not recs:
        recs.append(
            Recommendation(
                priority="LOW",
                pillar="Overall",
                message="Strong AI-readability baseline. Maintain schema freshness (dateModified) and concise BLUF intros.",
            )
        )

    priority_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    recs.sort(key=lambda r: priority_order.get(r.priority, 3))
    return recs


def audit_url(
    raw_url: str,
    session: requests.Session,
    crawler_auditor: CrawlerAccessAuditor,
    structured_auditor: StructuredDataAuditor,
    rag_auditor: RagStructureAuditor,
    timeout: float = DEFAULT_TIMEOUT,
) -> PageAuditReport:
    url = normalize_url(raw_url)
    audited_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    start_time = time.perf_counter()
    try:
        response = session.get(url, timeout=(5.0, timeout), allow_redirects=True)
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
    except requests.RequestException as exc:
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        empty_crawler = CrawlerAccessAudit(
            robots_url=f"{urlparse(url).scheme}://{urlparse(url).netloc}/robots.txt",
            robots_found=False,
            robots_status_code=None,
        )
        return PageAuditReport(
            url=url,
            final_url=url,
            audited_at=audited_at,
            http_status=None,
            response_time_ms=elapsed_ms,
            page_title="",
            crawler_access=empty_crawler,
            structured_data=StructuredDataAudit(),
            rag_structure=RagStructureAudit(),
            overall_score=0,
            grade="F",
            recommendations=[
                Recommendation(
                    priority="HIGH",
                    pillar="Network",
                    message=f"Failed to fetch URL: {exc}",
                )
            ],
            error=str(exc),
        )

    html = response.text
    final_url = response.url
    soup = BeautifulSoup(html, "lxml")
    title_tag = soup.find("title")
    page_title = re.sub(r"\s+", " ", title_tag.get_text(" ", strip=True)).strip() if title_tag else ""

    crawler_res = crawler_auditor.audit(final_url, soup, response.headers)
    structured_res = structured_auditor.audit(html, final_url)
    rag_res = rag_auditor.audit(html)

    # Weighted Overall AI-Readability Score:
    # 30% Crawler Access + 20% Structured Data + 50% Answer-First & RAG Structure
    overall_score = round(
        (crawler_res.pillar_score * 0.30)
        + (structured_res.pillar_score * 0.20)
        + (rag_res.rag_score * 0.50)
    )
    grade = compute_grade(overall_score)
    recommendations = build_recommendations(crawler_res, structured_res, rag_res)

    return PageAuditReport(
        url=url,
        final_url=final_url,
        audited_at=audited_at,
        http_status=response.status_code,
        response_time_ms=elapsed_ms,
        page_title=page_title,
        crawler_access=crawler_res,
        structured_data=structured_res,
        rag_structure=rag_res,
        overall_score=overall_score,
        grade=grade,
        recommendations=recommendations,
    )


# =============================================================================
# Rich Terminal Renderer
# =============================================================================

def _score_color(score: int) -> str:
    if score >= 80:
        return "bold green"
    if score >= 60:
        return "bold yellow"
    return "bold red"


def render_report(console: Console, report: PageAuditReport) -> None:
    if report.error:
        console.print(
            Panel(
                f"[bold red]Audit Failed[/bold red]\nURL: {report.url}\nError: {report.error}",
                title="AI Readability Auditor",
                border_style="red",
            )
        )
        return

    score_style = _score_color(report.overall_score)
    rag_style = _score_color(report.rag_structure.rag_score)

    header_text = Text()
    header_text.append("URL: ", style="bold cyan")
    header_text.append(f"{report.final_url}\n")
    if report.page_title:
        header_text.append("Title: ", style="bold cyan")
        header_text.append(f"{report.page_title}\n")
    header_text.append("HTTP: ", style="bold cyan")
    header_text.append(f"{report.http_status} ({report.response_time_ms} ms)  |  ")
    header_text.append("Audited: ", style="bold cyan")
    header_text.append(f"{report.audited_at}\n\n")
    header_text.append("Overall AI-Readability Score: ", style="bold white")
    header_text.append(f"{report.overall_score}/100 (Grade {report.grade})", style=score_style)
    header_text.append("   |   RAG Extractability: ", style="bold white")
    header_text.append(f"{report.rag_structure.rag_score}/100", style=rag_style)

    console.print(
        Panel(
            header_text,
            title="[bold]AI Readability & AEO/GEO Audit Report[/bold]",
            border_style="bright_blue",
            box=box.ROUNDED,
        )
    )

    # Pillar 1 Table: AI Crawler Access
    p1 = report.crawler_access
    crawler_table = Table(
        title=(
            f"Pillar 1: AI Crawler Access ({p1.allowed_count}/{p1.total_bots} Allowed "
            f"| Score: {p1.pillar_score}/100)"
        ),
        box=box.SIMPLE_HEAVY,
        header_style="bold cyan",
        expand=True,
    )
    crawler_table.add_column("Bot", style="bold", no_wrap=True)
    crawler_table.add_column("Engine / Role", ratio=2)
    crawler_table.add_column("Status", no_wrap=True)
    crawler_table.add_column("Matched Rule", ratio=2)

    for bot in p1.bot_results:
        status_markup = (
            "[bold green]Allowed[/bold green]"
            if bot.status == "Allowed"
            else "[bold red]Blocked[/bold red]"
        )
        crawler_table.add_row(bot.bot, bot.purpose, status_markup, bot.rule)

    console.print(crawler_table)

    meta_summary = ", ".join(p1.meta_robots) if p1.meta_robots else "None"
    header_summary = ", ".join(p1.x_robots_tag) if p1.x_robots_tag else "None"
    flags_summary = (
        f"[bold red]{', '.join(p1.restrictive_flags)}[/bold red]"
        if p1.restrictive_flags
        else "[green]None[/green]"
    )
    console.print(
        f"  [dim]robots.txt:[/dim] {p1.robots_url} (HTTP {p1.robots_status_code})  |  "
        f"[dim]Meta Robots:[/dim] {meta_summary}  |  "
        f"[dim]X-Robots-Tag:[/dim] {header_summary}  |  "
        f"[dim]Restrictive Flags:[/dim] {flags_summary}\n"
    )

    # Pillar 2 Table: Structured Data & Entities
    p2 = report.structured_data
    schema_table = Table(
        title=(
            f"Pillar 2: Structured Data / JSON-LD ({p2.jsonld_block_count} blocks, "
            f"{p2.entity_count} entities | Score: {p2.pillar_score}/100)"
        ),
        box=box.SIMPLE_HEAVY,
        header_style="bold magenta",
        expand=True,
    )
    schema_table.add_column("Schema @type", style="bold", no_wrap=True)
    schema_table.add_column("Tier", no_wrap=True)
    schema_table.add_column("Present Fields", ratio=2)
    schema_table.add_column("Missing Recommended Fields", ratio=2)

    if p2.entities:
        for ent in p2.entities:
            tier = "[bold green]High-Value[/bold green]" if ent.is_high_value else "[dim]Standard[/dim]"
            present = ", ".join(ent.present_fields) if ent.present_fields else "-"
            missing = (
                f"[yellow]{', '.join(ent.missing_fields)}[/yellow]"
                if ent.missing_fields
                else "[green]None[/green]"
            )
            schema_table.add_row(ent.schema_type, tier, present, missing)
    else:
        schema_table.add_row(
            "[red]None detected[/red]",
            "-",
            "-",
            "[yellow]headline, description, author, dateModified[/yellow]",
        )

    console.print(schema_table)
    if p2.missing_core_fields:
        console.print(
            f"  [dim]Missing page-level core fields:[/dim] "
            f"[yellow]{', '.join(p2.missing_core_fields)}[/yellow]\n"
        )
    else:
        console.print("  [dim]Core editorial fields:[/dim] [green]Complete[/green]\n")

    # Pillar 3 Table: Answer-First & RAG Structure
    p3 = report.rag_structure
    rag_table = Table(
        title=f"Pillar 3: Answer-First & RAG Extractability (Score: {p3.rag_score}/100)",
        box=box.SIMPLE_HEAVY,
        header_style="bold green",
        expand=True,
    )
    rag_table.add_column("Metric", style="bold", ratio=2)
    rag_table.add_column("Value", ratio=2)
    rag_table.add_column("Assessment", ratio=3)

    bluf_status = (
        "[bold green]Pass[/bold green] (Concise intro right after H1)"
        if p3.has_bluf_intro
        else "[yellow]Needs improvement[/yellow] (Add 20–75 word definition after H1)"
    )
    h1_display = (
        (p3.h1_text[:40] + "...")
        if p3.h1_text and len(p3.h1_text) > 40
        else (p3.h1_text or ("Empty <h1> in HTML" if p3.h1_empty_in_html else "Missing"))
    )
    h1_assessment = (
        "[green]Present[/green]"
        if p3.h1_text
        else (
            "[yellow]Empty in SSR HTML (JS-hydrated?)[/yellow]"
            if p3.h1_empty_in_html
            else "[red]Missing H1[/red]"
        )
    )
    rag_table.add_row(
        "Primary H1",
        h1_display,
        h1_assessment,
    )
    rag_table.add_row(
        "BLUF Intro (Post-H1)",
        f"{p3.bluf_word_count} words",
        bluf_status,
    )
    rag_table.add_row(
        "H2 / H3 Headings",
        f"{p3.h2_h3_count} total ({p3.question_heading_count} Qs)",
        f"{int(p3.clear_heading_ratio * 100)}% clear/question-oriented",
    )
    rag_table.add_row(
        "Citable Elements",
        f"{p3.table_count} tables | {p3.list_count} lists | {p3.code_block_count} code",
        "[green]Rich structured blocks[/green]"
        if (p3.table_count + p3.list_count + p3.code_block_count) >= 3
        else "[yellow]Low structured variety[/yellow]",
    )
    rag_table.add_row(
        "Walls of Text (>120 words)",
        f"{p3.wall_of_text_count} blocks (max {p3.max_paragraph_words}w)",
        "[green]Clean scannability[/green]"
        if p3.wall_of_text_count == 0
        else f"[red]Penalized ({p3.wall_of_text_count} dense paragraphs)[/red]",
    )
    rag_table.add_row(
        "Main Content Volume",
        f"{p3.total_word_count} words ({p3.paragraph_count} paras)",
        f"Avg {p3.avg_paragraph_words} words/paragraph",
    )

    console.print(rag_table)

    # Actionable Diagnostics Panel
    rec_lines: list[str] = []
    for rec in report.recommendations:
        color = {"HIGH": "red", "MEDIUM": "yellow", "LOW": "cyan"}.get(rec.priority, "white")
        rec_lines.append(
            f"[{color}][{rec.priority}][/{color}] [bold]{rec.pillar}:[/bold] {rec.message}"
        )

    console.print(
        Panel(
            "\n".join(rec_lines),
            title="[bold]Actionable Diagnostics[/bold]",
            border_style="yellow" if report.overall_score < 80 else "green",
            box=box.ROUNDED,
        )
    )
    console.print()


# =============================================================================
# Exporters (JSON & Markdown)
# =============================================================================

def export_json(reports: list[PageAuditReport], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload: Any = asdict(reports[0]) if len(reports) == 1 else [asdict(r) for r in reports]
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def save_individual_audits(reports: list[PageAuditReport], audit_dir: Path) -> list[Path]:
    audit_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[Path] = []
    for report in reports:
        slug = url_to_slug(report.url)
        target = audit_dir / f"{slug}.json"
        target.write_text(
            json.dumps(asdict(report), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        saved_paths.append(target)
    return saved_paths


def render_batch_summary(console: Console, reports: list[PageAuditReport]) -> None:
    if len(reports) <= 1:
        return
    summary = Table(
        title="Batch Competitive Benchmark Summary",
        box=box.ROUNDED,
        header_style="bold cyan",
        expand=True,
    )
    summary.add_column("URL", ratio=3)
    summary.add_column("Overall", justify="right", no_wrap=True)
    summary.add_column("Grade", justify="center", no_wrap=True)
    summary.add_column("Crawlers", justify="right", no_wrap=True)
    summary.add_column("JSON-LD", justify="right", no_wrap=True)
    summary.add_column("RAG", justify="right", no_wrap=True)

    for r in reports:
        if r.error:
            summary.add_row(r.url, "[red]ERR[/red]", "[red]F[/red]", "-", "-", "-")
            continue
        score_style = _score_color(r.overall_score)
        summary.add_row(
            r.final_url,
            f"[{score_style}]{r.overall_score}/100[/{score_style}]",
            f"[{score_style}]{r.grade}[/{score_style}]",
            f"{r.crawler_access.allowed_count}/{r.crawler_access.total_bots}",
            f"{r.structured_data.pillar_score}/100",
            f"{r.rag_structure.rag_score}/100",
        )

    console.print(summary)
    console.print()


def _md_escape(text: str) -> str:
    return text.replace("|", r"\|").replace("\n", " ")


def render_markdown(reports: list[PageAuditReport]) -> str:
    sections: list[str] = [
        "# AI Readability & AEO/GEO Audit Report",
        "",
        f"> Generated by `ai-readability-auditor` on {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        "",
    ]

    for idx, r in enumerate(reports, start=1):
        if len(reports) > 1:
            sections.append(f"## {idx}. {r.final_url}")
        else:
            sections.append(f"## Audited Page: `{r.final_url}`")
        sections.append("")

        if r.error:
            sections.append(f"**Status:** Failed (`{r.error}`)\n")
            continue

        sections.extend(
            [
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| **Page Title** | {_md_escape(r.page_title) if r.page_title else 'N/A'} |",
                f"| **HTTP Status** | `{r.http_status}` ({r.response_time_ms} ms) |",
                f"| **Overall AI-Readability Score** | **{r.overall_score}/100 (Grade {r.grade})** |",
                f"| **Pillar 1 — Crawler Access** | {r.crawler_access.pillar_score}/100 ({r.crawler_access.allowed_count}/{r.crawler_access.total_bots} bots allowed) |",
                f"| **Pillar 2 — Structured Data** | {r.structured_data.pillar_score}/100 ({r.structured_data.entity_count} JSON-LD entities) |",
                f"| **Pillar 3 — RAG Extractability** | {r.rag_structure.rag_score}/100 |",
                "",
                "### Pillar 1: AI Crawler Access (`robots.txt` & Meta Robots)",
                "",
                f"- **robots.txt:** `{r.crawler_access.robots_url}` (HTTP `{r.crawler_access.robots_status_code}`)",
                f"- **Meta Robots:** `{', '.join(r.crawler_access.meta_robots) if r.crawler_access.meta_robots else 'None'}`",
                f"- **X-Robots-Tag:** `{', '.join(r.crawler_access.x_robots_tag) if r.crawler_access.x_robots_tag else 'None'}`",
                f"- **Restrictive Flags:** `{', '.join(r.crawler_access.restrictive_flags) if r.crawler_access.restrictive_flags else 'None'}`",
                "",
                "| Crawler | Engine / Purpose | Status | Matched Rule |",
                "| :--- | :--- | :--- | :--- |",
            ]
        )

        for bot in r.crawler_access.bot_results:
            badge = "Allowed" if bot.status == "Allowed" else "**Blocked**"
            sections.append(f"| `{bot.bot}` | {bot.purpose} | {badge} | `{bot.rule}` |")

        sections.extend(
            [
                "",
                "### Pillar 2: Structured Data & Entities (`JSON-LD`)",
                "",
                f"- **JSON-LD Blocks:** {r.structured_data.jsonld_block_count}",
                f"- **Detected `@type`s:** {', '.join(f'`{t}`' for t in r.structured_data.detected_types) or 'None'}",
                f"- **High-Value B2B/Docs Schemas:** {', '.join(f'`{t}`' for t in r.structured_data.high_value_types) or 'None'}",
                f"- **Missing Core Editorial Fields:** {', '.join(f'`{f}`' for f in r.structured_data.missing_core_fields) or 'None'}",
                "",
            ]
        )

        if r.structured_data.entities:
            sections.extend(
                [
                    "| `@type` | High-Value | Present Fields | Missing Fields |",
                    "| :--- | :--- | :--- | :--- |",
                ]
            )
            for ent in r.structured_data.entities:
                hv = "Yes" if ent.is_high_value else "No"
                present = ", ".join(ent.present_fields) or "-"
                missing = ", ".join(ent.missing_fields) or "None"
                sections.append(f"| `{ent.schema_type}` | {hv} | {present} | {missing} |")
            sections.append("")

        p3 = r.rag_structure
        sections.extend(
            [
                "### Pillar 3: Answer-First & RAG Structure",
                "",
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| **Primary `<h1>`** | {_md_escape(p3.h1_text) if p3.h1_text else ('Empty `<h1>` in SSR HTML' if p3.h1_empty_in_html else 'Missing')} |",
                f"| **BLUF Intro Present** | {'Yes' if p3.has_bluf_intro else 'No'} ({p3.bluf_word_count} words) |",
                f"| **H2/H3 Headings** | {p3.h2_h3_count} total ({p3.question_heading_count} questions, {int(p3.clear_heading_ratio * 100)}% clear) |",
                f"| **Structured Tables (`<table>`)** | {p3.table_count} |",
                f"| **Structured Lists (`<ul>`/`<ol>`)** | {p3.list_count} |",
                f"| **Code Blocks (`<pre>`)** | {p3.code_block_count} |",
                f"| **Walls of Text (>120 words)** | {p3.wall_of_text_count} (max {p3.max_paragraph_words} words, avg {p3.avg_paragraph_words} words) |",
                f"| **Main Content Word Count** | {p3.total_word_count} words across {p3.paragraph_count} paragraphs |",
                "",
                "### Actionable Diagnostics",
                "",
            ]
        )

        for rec in r.recommendations:
            sections.append(f"- **[{rec.priority}] {rec.pillar}:** {rec.message}")
        sections.append("")

    return "\n".join(sections).strip() + "\n"


def export_markdown(reports: list[PageAuditReport], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_markdown(reports), encoding="utf-8")


# =============================================================================
# CLI Entrypoint
# =============================================================================

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="auditor.py",
        description=(
            "Audit web pages for AI crawler access, JSON-LD entity clarity, "
            "and Answer-First / RAG extractability."
        ),
    )
    parser.add_argument(
        "--url",
        "--urls",
        "-u",
        dest="urls",
        action="extend",
        nargs="+",
        default=[],
        help="One or more URLs to audit (e.g., --urls https://a.com https://b.com).",
    )
    parser.add_argument(
        "--batch",
        "-b",
        type=Path,
        default=None,
        help="Path to a text file containing one URL per line (e.g., --batch urls.txt).",
    )
    parser.add_argument(
        "--audit-dir",
        type=Path,
        default=DEFAULT_AUDIT_DIR,
        help=f"Directory where per-URL JSON audits are saved in batch mode (default: {DEFAULT_AUDIT_DIR}).",
    )
    parser.add_argument(
        "--save-audits",
        action="store_true",
        help="Force saving individual JSON audit files to --audit-dir even for a single --url.",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=None,
        help="Export report to file (writes Markdown if ending in .md, otherwise JSON).",
    )
    parser.add_argument(
        "--export-json",
        type=Path,
        default=None,
        help="Explicitly export the full audit report as JSON.",
    )
    parser.add_argument(
        "--export-md",
        type=Path,
        default=None,
        help="Explicitly export the full audit report as Markdown.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"HTTP request timeout in seconds (default: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI colors in terminal output.",
    )
    args = parser.parse_args(argv)
    if not args.urls and args.batch is None:
        parser.error("Provide at least one URL via --url/--urls or a file via --batch.")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    console = Console(no_color=args.no_color)

    target_urls: list[str] = list(args.urls)
    if args.batch is not None:
        try:
            batch_urls = load_urls_from_file(args.batch)
        except FileNotFoundError as exc:
            console.print(f"[bold red]Error:[/bold red] {exc}")
            return 1
        target_urls.extend(batch_urls)

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_urls: list[str] = []
    for u in target_urls:
        norm = normalize_url(u)
        if norm not in seen:
            seen.add(norm)
            unique_urls.append(u)

    if not unique_urls:
        console.print("[bold red]Error:[/bold red] No valid URLs found to audit.")
        return 1

    session = build_http_session()
    crawler_auditor = CrawlerAccessAuditor(session=session, timeout=args.timeout)
    structured_auditor = StructuredDataAuditor()
    rag_auditor = RagStructureAuditor()

    reports: list[PageAuditReport] = []
    for raw_url in unique_urls:
        with console.status(f"[cyan]Auditing {raw_url}...[/cyan]"):
            report = audit_url(
                raw_url=raw_url,
                session=session,
                crawler_auditor=crawler_auditor,
                structured_auditor=structured_auditor,
                rag_auditor=rag_auditor,
                timeout=args.timeout,
            )
        reports.append(report)
        render_report(console, report)

    render_batch_summary(console, reports)

    # Automatically save individual JSON audits in batch/multi-URL mode (or when requested)
    if args.batch is not None or len(reports) > 1 or args.save_audits:
        saved_paths = save_individual_audits(reports, args.audit_dir)
        console.print(
            f"[green]Saved {len(saved_paths)} individual JSON audit(s) ->[/green] {args.audit_dir}"
        )

    # Handle exports
    json_target: Path | None = args.export_json
    md_target: Path | None = args.export_md

    if args.output is not None:
        if args.output.suffix.lower() in {".md", ".markdown"}:
            md_target = args.output
        else:
            json_target = args.output

    if json_target is not None:
        export_json(reports, json_target)
        console.print(f"[green]Exported JSON report ->[/green] {json_target}")

    if md_target is not None:
        export_markdown(reports, md_target)
        console.print(f"[green]Exported Markdown report ->[/green] {md_target}")

    return 1 if all(r.error is not None for r in reports) else 0


if __name__ == "__main__":
    sys.exit(main())
