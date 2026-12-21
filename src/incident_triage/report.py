"""Stage 5: render the validated TriageReport as a Markdown incident report.

Pure function: takes data, returns a string. No file writing, no LLM calls,
so it is trivial to test. cli.py decides where the text goes.

Log text and model text are both untrusted: either may carry links, images or
HTML planted by whoever wrote the log line. Log text is shown as code (_code),
model text is escaped (_text), so neither can add live Markdown to the report.
"""
from __future__ import annotations

import re
from datetime import datetime

from incident_triage.cluster import Score
from incident_triage.ingest import ParseStats
from incident_triage.models import Cluster, TriageReport
from incident_triage.safety import looks_destructive


def _code(text: str) -> str:
    """Show log text as inline code, where links, images and HTML stay plain text.

    Also safe inside a table cell.
    """
    text = " ".join(text.split())
    if not text:
        return ""
    # A "|" ends a table cell unless escaped, and a backslash just before it would undo the escape.
    text = text.replace("\\|", "\\ |").replace("|", "\\|")
    # The fence must be longer than any run of backticks inside.
    fence = "`" * (max(map(len, re.findall(r"`+", text)), default=0) + 1)
    pad = " " if "`" in text else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _text(text: str) -> str:
    """Escape model text so it renders exactly as written, on one line, with no live web links.

    Also safe inside a table cell. A plain email address may still become a mailto link:
    GitHub adds those after escapes are processed, and they always show the real address.
    """
    text = re.sub(r"[\\`*_\[\]<>~#&|]", r"\\\g<0>", " ".join(text.split()))
    # Many renderers turn bare URLs into links; an escape in the middle prevents that.
    text = text.replace("://", ":\\//")
    return re.sub(r"(?i)(www)\.", r"\1\\.", text)


def _step(text: str) -> str:
    """A remediation step, with a warning in front if it could destroy data."""
    warning = "⚠️ **Potentially destructive, do not run without review:** " if looks_destructive(text) else ""
    return warning + _text(text)


def _fmt(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%d %H:%M:%S")


def render(report: TriageReport,
           ranked: list[tuple[Cluster, Score]],
           source: str = "",
           provider: str = "",
           stats: ParseStats | None = None) -> str:
    by_id = {c.id: (c, s) for c, s in ranked}
    evidence = [by_id[cid] for cid in report.evidence if cid in by_id]
    all_events = [e for c, _ in ranked for e in c.events]
    start = min((e.timestamp for e in all_events), default=None)
    end = max((e.timestamp for e in all_events), default=None)

    out: list[str] = []
    w = out.append

    # --- Header -----------------------------------------------------------
    w("# Incident Report (AI-generated draft)\n")
    w("> Generated automatically from logs. Verify before acting or sharing.\n")
    if any(map(looks_destructive, [report.summary, report.probable_root_cause, *report.remediation])):
        w("> ⚠️ **This draft mentions an action that could destroy data.** Log lines can contain planted")
        w("> instructions, and the model may repeat them. Confirm the cause yourself before running anything.\n")
    w(f"- **Source:** `{source or 'unknown'}`")
    if start and end:
        w(f"- **Log window:** {_fmt(start)} to {_fmt(end)}")
    if stats:
        w(f"- **Lines:** {stats.total} read, {stats.parsed} parsed, {stats.unparsed} unparsed")
    w(f"- **Clusters:** {len(ranked)}")
    if provider:
        w(f"- **Analysed by:** {provider}")
    w(f"- **Model confidence:** {report.model_confidence.value} (the model's self-rating, not a probability)")
    w(f"- **Generated:** {_fmt(datetime.now())}\n")

    # --- Summary ----------------------------------------------------------
    w("## Summary\n")
    w(_text(report.summary) + "\n")
    w("## Probable root cause\n")
    w(_text(report.probable_root_cause) + "\n")

    # --- Evidence ---------------------------------------------------------
    w("## Evidence\n")
    w("| Cluster | Pattern | Count | Level | First seen | Last seen | Score |")
    w("|---|---|---|---|---|---|---|")
    for c, s in evidence:
        w(f"| `{c.id}` | {_code(c.template)} | {c.count} | {c.max_level.name} "
          f"| {_fmt(c.first_seen)} | {_fmt(c.last_seen)} | {s.total:.2f} |")
    w("")
    for c, _ in evidence:
        w(f"<details><summary>Sample lines for <code>{c.id}</code></summary>\n")
        w("```")
        w("\n".join(c.samples))
        w("```\n</details>\n")

    # --- Remediation ------------------------------------------------------
    w("## Suggested next steps\n")
    for step in report.remediation:
        w(f"- [ ] {_step(step)}")
    w("")

    # --- Postmortem draft -------------------------------------------------
    w("## Postmortem draft\n")
    w("### Timeline\n")
    w("| Time | Event |")
    w("|---|---|")
    timeline = sorted(
        [(c.first_seen, f"First `{c.id}`: {_code(c.template)}") for c, _ in evidence]
        + [(c.last_seen, f"Last `{c.id}` ({c.count} total)") for c, _ in evidence]
    )
    for ts, text in timeline:
        w(f"| {_fmt(ts)} | {text} |")
    w("")
    w("### Impact\n")
    w("_To be filled in by the on-call engineer: affected users, services, duration._\n")
    w("### Root cause\n")
    w(f"{_text(report.probable_root_cause)} _(AI hypothesis, confirm before closing)_\n")
    w("### Action items\n")
    w("| Action | Owner | Due |")
    w("|---|---|---|")
    for step in report.remediation:
        w(f"| {_step(step)} | _TBD_ | _TBD_ |")
    w("")

    # --- Other clusters ---------------------------------------------------
    others = [(c, s) for c, s in ranked if c.id not in report.evidence][:5]
    if others:
        w("## Other top clusters (not cited)\n")
        w("| Cluster | Pattern | Count | Score |")
        w("|---|---|---|---|")
        for c, s in others:
            w(f"| `{c.id}` | {_code(c.template)} | {c.count} | {s.total:.2f} |")
        w("")

    return "\n".join(out)