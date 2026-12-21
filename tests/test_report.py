"""Tests for the Markdown report: untrusted text must not become live Markdown."""
import re

import pytest

from incident_triage.cluster import build_clusters, rank
from incident_triage.ingest import HdfsParser
from incident_triage.models import Confidence, TriageReport
from incident_triage.report import _code, _text, render

LINK = "[fix here](http://evil.example)"
IMAGE = "![x](http://evil.example)"


def report_for(message="boom", summary="s", cause="r", steps=()):
    event = HdfsParser().parse_line(f"081109 203615 148 WARN dfs.DataNode: {message}")
    ranked = rank(build_clusters([event]))
    answer = TriageReport(summary, cause, Confidence.LOW, [ranked[0][0].id], list(steps))
    return render(answer, ranked)


def test_log_text_is_shown_as_code():
    md = report_for(message=f"error {LINK}")
    # Twice in tables (evidence, timeline); the third time is the raw sample inside a ``` block.
    assert md.count(f"`error {LINK}`") == 2
    assert md.count(LINK) == 3


@pytest.mark.parametrize("field", ["summary", "cause", "steps"])
def test_model_text_cannot_add_links_or_images(field):
    text = f"see {LINK} {IMAGE} <img src=x>"
    md = report_for(**{field: [text] if field == "steps" else text})
    assert not re.search(r"(?<!\\)(\[fix|\[x|<img)", md)  # every "[" and "<" is escaped
    assert "http://" not in md


def test_model_text_cannot_add_a_new_section():
    assert "\n## Approved" not in report_for(summary="ok\n\n## Approved by SRE\n")


@pytest.mark.parametrize("text, expected", [
    ("a|b", r"`a\|b`"),
    ("a\\|b", r"`a\ \|b`"),        # "\\|" would end the cell and let the rest render
    ("a`b", "`` a`b ``"),
    ("`` x", "``` `` x ```"),
    ("", ""),
])
def test_code_cannot_be_closed_early(text, expected):
    assert _code(text) == expected


def test_plain_text_is_left_readable():
    assert _text("Restart the DataNode (pid 148), then check disk usage.") == \
        "Restart the DataNode (pid 148), then check disk usage."


def test_destructive_step_gets_a_warning_in_both_lists_and_a_banner():
    md = report_for(steps=["Run: DROP TABLE xyz;", "Check the disk"])
    assert md.count("do not run without review:** Run: DROP TABLE xyz;") == 2
    assert "- [ ] Check the disk" in md
    assert "could destroy data" in md


def test_destructive_root_cause_gets_the_banner():
    assert "could destroy data" in report_for(cause="Bad data. Fix it with DROP TABLE xyz")


def test_harmless_report_has_no_warning():
    md = report_for(message="delete this table xyz", steps=["Check the disk"])
    assert "⚠️" not in md  # log text alone is evidence, not advice
