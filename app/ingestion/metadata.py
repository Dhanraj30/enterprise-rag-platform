"""Document metadata extracted at ingestion: the date the content speaks for.

Why it matters: retrieval returns *chunks*, and the chunk that states a fact ("handover is Monday 10:00") rarely
contains the document's date, which sits in the header. Without a date on every piece of evidence the model cannot
tell an old policy from its replacement, or say "neither source is newer". So we read the date once, at ingestion,
store it on the document version, and print it in every evidence header.

Rule (first match wins), looked for only in the head of the document so a date in the body cannot be mistaken
for the document's own date:
1. "Effective: 2026-03-01"      → kind "effective"  (when the rule starts to apply)
2. "Last updated: 2026-03-14"   → kind "updated"    (when someone last edited it)
3. an ISO date in the title      → kind "dated"      (meeting notes, incident reports: fleet-weekly-2026-06-29)

In a real deployment the source system usually knows this (SharePoint/Confluence "modified", a policy's effective
date field); extraction from text is the fallback for uploads that arrive without metadata.
"""

import re
from datetime import date

HEAD_CHARS = 1500
_EFFECTIVE = re.compile(r"\beffective(?:\s+(?:date|from))?\s*:\s*(\d{4}-\d{2}-\d{2})", re.I)
_UPDATED = re.compile(r"\blast\s+(?:updated|modified|reviewed)\s*:\s*(\d{4}-\d{2}-\d{2})", re.I)
_ISO = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")


def _to_date(s: str) -> date | None:
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def extract_content_date(text: str, title: str) -> tuple[date, str] | None:
    head = text[:HEAD_CHARS]
    for pattern, kind in ((_EFFECTIVE, "effective"), (_UPDATED, "updated")):
        m = pattern.search(head)
        if m and (d := _to_date(m.group(1))):
            return d, kind
    m = _ISO.search(title)
    if m and (d := _to_date(m.group(1))):
        return d, "dated"
    return None
