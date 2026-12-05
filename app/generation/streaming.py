"""Streaming helpers for POST /ask/stream (note 09).

The model streams a JSON object ({"answer": "...", "citations": [...], ...}) in arbitrary pieces: a piece can end in
the middle of a key, an escape sequence (\\n, \\u00e9) or a citation marker ([1). A client must never see JSON syntax
or a half-validated citation, so `AnswerTextStreamer` turns raw pieces into display text:

1. seek   — wait until `"answer": "` has arrived (it may be split across pieces; other keys may come first);
2. string — decode the JSON string incrementally, holding an unfinished escape until it is complete;
3. done   — the closing quote ends the answer; everything after it (citations, conflicts) is for the final event.

Citation markers are validated *while streaming*: the evidence numbers are known before the LLM is called, so
"[3]" is shown only if [3] was in the prompt. A possible marker ("[", "[1") is held back until it completes;
an invalid one is dropped together with the space before it — the same rule `strip_invalid_markers` applies
to the final answer. Links get the same treatment (guard.LinkGuard: images, and URLs / emails that no clean passage
contains, are held back and removed; the stream runs one word behind so an address is never shown half-checked).
The streamed text is still provisional: the `final` event carries the validated answer, and if validation turns
the answer into an abstention the client replaces what it showed.
"""

import json
import re

from app.generation.guard import LinkGuard

_ANSWER_KEY = re.compile(r'"answer"\s*:\s*"')
_MARKER = re.compile(r"(\s*)\[(\d{1,3})\]")
_MAYBE_MARKER = re.compile(r"\s*\[\d{0,3}")
_MARKER_START = re.compile(r"\s*\[")
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "", "b": "", "f": "", '"': '"', "\\": "\\", "/": "/"}


class AnswerTextStreamer:
    def __init__(self, valid_citations: set[int], allowed_contacts: set[str] | None = None) -> None:
        self.valid = valid_citations
        self.links = LinkGuard(allowed_contacts or set())  # images / unknown URLs + emails never reach the screen
        self.dropped: list[int] = []
        self._state = "seek"  # seek | string | done
        self._seek_buf = ""
        self._esc: str | None = None  # pending escape: "\\", "\\u", "\\u00", …
        self._high_surrogate: int | None = None
        self._held = ""  # decoded text not yet shown: trailing whitespace or a possible [n] marker

    @property
    def done(self) -> bool:
        return self._state == "done"

    def feed(self, raw: str) -> str:
        """Raw model output in → newly displayable answer text out (possibly "")."""
        if self._state == "seek":
            self._seek_buf += raw
            m = _ANSWER_KEY.search(self._seek_buf)
            if not m:
                self._seek_buf = self._seek_buf[-64:]  # the key may be split across pieces; keep a tail
                return ""
            raw, self._seek_buf, self._state = self._seek_buf[m.end() :], "", "string"
        if self._state != "string":
            return ""
        decoded = self._decode(raw)
        done = self._state == "done"
        return self.links.feed(self._filter(decoded, final=done), final=done)

    def flush(self) -> str:
        """End of stream: release anything held back (an unfinished "[12" is plain text after all)."""
        return self.links.feed(self._filter("", final=True), final=True)

    # --- JSON string decoding -----------------------------------------------------------------------------
    def _decode(self, raw: str) -> str:
        out: list[str] = []
        for ch in raw:
            if self._esc is not None:
                self._esc += ch
                if self._esc[1] == "u":
                    if len(self._esc) < 6:
                        continue
                    try:
                        out.append(self._codepoint(int(self._esc[2:], 16)))
                    except ValueError:
                        pass  # malformed escape: skip it rather than show garbage
                else:
                    out.append(_SIMPLE_ESCAPES.get(ch, ch))
                self._esc = None
                continue
            if ch == "\\":
                self._esc = "\\"
            elif ch == '"':
                self._state = "done"
                break
            else:
                out.append(ch)
        return "".join(out)

    def _codepoint(self, cp: int) -> str:
        if 0xD800 <= cp <= 0xDBFF:  # first half of a surrogate pair (emoji etc.): wait for the second
            self._high_surrogate = cp
            return ""
        if 0xDC00 <= cp <= 0xDFFF and self._high_surrogate is not None:
            cp = 0x10000 + ((self._high_surrogate - 0xD800) << 10) + (cp - 0xDC00)
        self._high_surrogate = None
        return chr(cp)

    # --- citation markers ---------------------------------------------------------------------------------
    def _filter(self, text: str, *, final: bool) -> str:
        h = self._held + text
        out: list[str] = []
        pos = 0
        while True:
            m = _MARKER_START.search(h, pos)
            if m is None:
                tail = h[pos:]
                if final:
                    out.append(tail)
                    h = ""
                else:  # trailing whitespace might precede a marker that turns out invalid: hold it
                    kept = tail.rstrip()
                    out.append(kept)
                    h = tail[len(kept) :]
                break
            out.append(h[pos : m.start()])
            rest = h[m.start() :]
            full = _MARKER.match(rest)
            if full:
                n = int(full.group(2))
                if n in self.valid:
                    out.append(full.group(0))
                else:
                    self.dropped.append(n)  # never shown; the space before it goes too
                pos = m.start() + full.end()
                continue
            if not final and _MAYBE_MARKER.fullmatch(rest):
                h = rest  # "[", "[1", " [12": wait for the next piece
                break
            out.append(h[m.start() : m.end()])  # "[" that is not a marker, e.g. "[see FAQ]"
            pos = m.end()
        self._held = h
        return "".join(out)


def sse(event: str, data: dict) -> str:
    """One Server-Sent Event. json.dumps never emits a raw newline, so `data` is always a single line."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
