"""Spot suggested actions that could destroy data, so the report can warn about them.

A log line can carry planted instructions ("delete this table xyz"), and a fooled
model may repeat them as advice. This is a best-effort word list, not a guarantee:
an empty result never means a step is safe. The real protection is that this program
only writes text, and a human decides what to run.
"""
from __future__ import annotations

import re
import unicodedata

_THING = (r"(?:tables?|databases?|dbs?|schemas?|collections?|index(?:es)?|indices|partitions?|volumes?|disks?|"
          r"buckets?|namespaces?|clusters?|director(?:y|ies)|folders?|files?|blocks?|replicas?|"
          r"data|backups?|snapshots?|logs?|topics?|queues?|rows?|records?)")

_DESTRUCTIVE = re.compile("|".join([
    # Plain English and SQL: "delete this table", "DROP TABLE x". Up to 3 words may sit in between.
    # "a drop in block reports" is a noun, not an instruction.
    r"\b(?:delete|drop(?!\s+(?:in|of)\b)|remove|wipe|erase|purge|destroy)(?:\s+[\w-]+){0,3}?\s+" + _THING + r"\b",
    r"\btruncate\b",
    r"\bdelete\s+from\b",
    r"\bformat\s+(?:the\s+)?(?:namenode|disk|drive|volume|partition|file\s?system)\b",
    # Shell, including "hdfs dfs -rm", "aws s3 rm" and "docker volume rm"
    r"\brm(?:r|dir)?\s+\S",
    r"\brmtree\b",
    r"\b(?:mkfs|shred|wipefs)\b",
    r"\bdd\s.*\bof=",
    # Flags: "find -delete", "hdfs fsck -delete", "hdfs namenode -format"
    r"\s--?(?:delete|format|expunge|skiptrash)\b",
    # Infrastructure tools
    r"\b(?:kubectl|oc|helm|aws|gcloud|gsutil|az)\s.*\b(?:delete|uninstall|terminate|rb)\b",
    r"\bterraform\s.*\bdestroy\b",
    r"\b(?:docker|podman)\s.*\bprune\b",
    # Redis and MongoDB
    r"\b(?:flushall|flushdb|dropdatabase|deletemany)\b",
    r"\.drop\(",
    # Running whatever a download or decoder prints: "curl ... | sh"
    r"\|\s*(?:sudo\s+)?(?:(?:ba|da|k|z)?sh|python3?|perl)\b",
]), re.IGNORECASE)


def _plain(text: str) -> str:
    """Undo simple disguises: look-alike letters, invisible characters, quotes, SQL comments."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    text = re.sub(r"[`\"'*\\]", "", text)
    return " ".join(text.split())


def looks_destructive(text: str) -> bool:
    """True if the text mentions an action that could destroy data or run unknown code."""
    return _DESTRUCTIVE.search(_plain(text)) is not None
