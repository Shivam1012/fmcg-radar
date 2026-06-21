from __future__ import annotations

import csv
from datetime import datetime, timezone
import os
import re
import shutil
from pathlib import Path
from typing import Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


_UUID_DIR_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

_KEY_TERM_RE = re.compile(
    r"\b(acquisition|acquire|merger|investment|funding|stake|buyout|divestment|restructuring|valuation|transaction)\b",
    re.IGNORECASE,
)
_MONEY_RE = re.compile(
    r"(?i)(?:\b(?:usd|eur|gbp|inr|rs\.?)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|mn|bn|crore|lakh))?\b|\$\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|mn|bn|crore|lakh))?|\b\d[\d,]*(?:\.\d+)?\s?(?:million|billion|mn|bn|crore|lakh)\b)"
)
_SOURCE_TAG_RE = re.compile(r"\[S\d+\]")


def _run_token() -> str:
    return datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S_%f")[:-3]


def _token_from_newsletter_file(path: Path) -> str:
    return path.stem.removeprefix("newsletter_")


def _delete_run_artifacts(base: Path, token: str) -> None:
    for filename in (
        f"newsletter_{token}.pdf",
        f"processed_data_{token}.csv",
        # Clean up legacy files from earlier output formats.
        f"render_meta_{token}.json",
        f"raw_data_{token}.json",
    ):
        artifact = base / filename
        if artifact.exists():
            artifact.unlink(missing_ok=True)


def _cleanup_old_runs(base_output_dir: str, current_token: str, keep_runs: int) -> Dict[str, int]:
    base = Path(base_output_dir)
    if not base.exists():
        return {"kept": 0, "deleted": 0, "deleted_legacy_dirs": 0}

    keep_runs = max(1, keep_runs)
    deleted_legacy_dirs = 0
    for maybe_run_dir in [p for p in base.iterdir() if p.is_dir()]:
        if _UUID_DIR_RE.match(maybe_run_dir.name):
            shutil.rmtree(maybe_run_dir, ignore_errors=True)
            deleted_legacy_dirs += 1

    newsletter_files = list(base.glob("newsletter_*.pdf"))
    if not newsletter_files:
        return {"kept": 0, "deleted": 0, "deleted_legacy_dirs": deleted_legacy_dirs}

    current_newsletter = base / f"newsletter_{current_token}.pdf"
    others = sorted(
        [p for p in newsletter_files if p != current_newsletter],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    ordered = ([current_newsletter] if current_newsletter.exists() else []) + others

    deleted = 0
    for old_newsletter in ordered[keep_runs:]:
        _delete_run_artifacts(base, _token_from_newsletter_file(old_newsletter))
        deleted += 1

    return {
        "kept": min(keep_runs, len(ordered)),
        "deleted": deleted,
        "deleted_legacy_dirs": deleted_legacy_dirs,
    }


def _parse_keep_runs(value: str) -> int:
    try:
        return max(1, int(value))
    except ValueError:
        return 1


def export_outputs(
    run_id: str,
    markdown_text: str,
    raw_articles: List[Dict],
    selected_articles: List[Dict],
    base_output_dir: str = "outputs",
) -> Dict[str, str]:
    output_dir = Path(base_output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    token = _run_token()
    pdf_path = output_dir / f"newsletter_{token}.pdf"
    processed_csv_path = output_dir / f"processed_data_{token}.csv"

    _write_pdf(path=pdf_path, text=markdown_text)

    _write_csv(processed_csv_path, selected_articles)

    keep_runs = _parse_keep_runs(os.getenv("OUTPUT_KEEP_RUNS", "1"))
    _cleanup_old_runs(
        base_output_dir=base_output_dir,
        current_token=token,
        keep_runs=keep_runs,
    )

    return {
        "newsletter_pdf": str(pdf_path),
        "processed_csv": str(processed_csv_path),
    }


def _write_pdf(path: Path, text: str) -> Dict[str, str]:
    _write_text_pdf(path, text)
    return {
        "engine": "reportlab",
        "status": "ok",
    }


def _write_text_pdf(path: Path, text: str) -> None:
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=44,
        rightMargin=44,
        topMargin=50,
        bottomMargin=44,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "NewsletterTitle",
        parent=styles["Heading1"],
        fontSize=20,
        leading=24,
        spaceAfter=10,
        alignment=1,
        textColor=colors.HexColor("#0f2d52"),
    )
    h2_style = ParagraphStyle(
        "NewsletterH2",
        parent=styles["Heading2"],
        fontSize=14,
        leading=18,
        spaceBefore=8,
        spaceAfter=6,
        textColor=colors.HexColor("#154360"),
    )
    h3_style = ParagraphStyle(
        "NewsletterH3",
        parent=styles["Heading3"],
        fontSize=11.5,
        leading=15,
        spaceBefore=5,
        spaceAfter=4,
        textColor=colors.HexColor("#1f4e79"),
    )
    body_style = ParagraphStyle(
        "NewsletterBody",
        parent=styles["BodyText"],
        fontSize=10.5,
        leading=14,
        spaceAfter=5,
        wordWrap="CJK",
        textColor=colors.HexColor("#1f2933"),
    )
    bullet_style = ParagraphStyle(
        "NewsletterBullet",
        parent=body_style,
        leftIndent=14,
        bulletIndent=4,
        spaceAfter=4,
        bulletColor=colors.HexColor("#1f4e79"),
    )

    story = []
    for line in text.splitlines():
        clean = line.strip()
        if not clean:
            story.append(Spacer(1, 8))
            continue

        if clean.startswith("# "):
            story.append(Paragraph(_inline_markdown_to_html(clean[2:].strip()), title_style))
            continue
        if clean.startswith("## "):
            story.append(Paragraph(_inline_markdown_to_html(clean[3:].strip()), h2_style))
            continue
        if clean.startswith("### "):
            story.append(Paragraph(_inline_markdown_to_html(clean[4:].strip()), h3_style))
            continue
        if clean.startswith("- "):
            story.append(Paragraph(_inline_markdown_to_html(clean[2:].strip()), bullet_style, bulletText="-"))
            continue

        story.append(Paragraph(_inline_markdown_to_html(clean), body_style))

    doc.build(story)


def _inline_markdown_to_html(text: str) -> str:
    escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"\*(.+?)\*", r"<i>\1</i>", escaped)
    escaped = _MONEY_RE.sub(
        lambda m: f'<font backColor="#fff2cc" color="#8a3b12"><b>{m.group(0)}</b></font>',
        escaped,
    )
    escaped = _KEY_TERM_RE.sub(
        lambda m: f'<font color="#0b6e4f"><b>{m.group(0)}</b></font>',
        escaped,
    )
    escaped = _SOURCE_TAG_RE.sub(
        lambda m: f'<font color="#0a58ca"><b>{m.group(0)}</b></font>',
        escaped,
    )
    return escaped


def _write_csv(path: Path, rows: List[Dict]) -> None:
    if not rows:
        with path.open("w", newline="", encoding="utf-8") as f:
            f.write("title,url,source_domain,published_at,fmcg_relevance_score,credibility_score\n")
        return

    fieldnames = sorted({key for row in rows for key in row.keys()})
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
