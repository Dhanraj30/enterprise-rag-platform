// Client for POST /ask/stream (note 09).
// EventSource can only GET and cannot send an X-API-Key header, so we POST with fetch() and parse the
// Server-Sent Events from the response body ourselves: frames are separated by a blank line ("\n\n").
// All model output is rendered with textContent — never innerHTML — so document text can never become markup.
"use strict";

const $ = (id) => document.getElementById(id);
let controller = null;

$("key").value = sessionStorage.getItem("ciq-key") || "";

$("ask").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  sessionStorage.setItem("ciq-key", $("key").value);
  reset();
  controller = new AbortController();
  setBusy(true, "Searching documents…");
  const t0 = performance.now();
  let firstText = null;
  let thought = null; // {tokens, firstAt}: the model's hidden reasoning, as a count only

  try {
    const resp = await fetch("/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-API-Key": $("key").value },
      body: JSON.stringify({ question: $("q").value, include_trace: false }),
      signal: controller.signal,
    });
    if (!resp.ok) {
      // Errors before the stream starts are ordinary HTTP errors (401, 429 budget, 503 provider busy…)
      const body = await resp.json().catch(() => ({}));
      const retry = resp.headers.get("Retry-After");
      throw new Error(`${resp.status}: ${body.detail || resp.statusText}${retry ? ` (retry after ${retry}s)` : ""}`);
    }

    const reader = resp.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += value;
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const frame = buf.slice(0, i);
        buf = buf.slice(i + 2);
        const { event, data } = parseFrame(frame);
        if (event === "evidence") {
          onEvidence(data);
          setBusy(true, "Waiting for the model…");
        } else if (event === "thinking") {
          // The model reasons before it answers. We get a token estimate, never the reasoning text.
          thought = { tokens: data.tokens, firstAt: thought ? thought.firstAt : performance.now() - t0 };
          $("thinking").hidden = false;
          $("thinking").textContent = data.tokens ? `Thinking… ~${data.tokens} tokens` : "Thinking…";
          setBusy(true, "Thinking…");
        } else if (event === "delta") {
          if (firstText === null && data.text) {
            firstText = performance.now() - t0;
            $("thinking").hidden = true;
            setBusy(true, "Writing…");
          }
          $("answer").textContent += data.text;
        } else if (event === "final") onFinal(data, firstText, performance.now() - t0, thought);
        else if (event === "error") throw new Error(`${data.status}: ${data.detail}`);
      }
    }
  } catch (e) {
    if (e.name === "AbortError") setStatus("Stopped.");
    else setStatus(`Error — ${e.message}`);
  } finally {
    $("thinking").hidden = true;
    $("answer").classList.remove("streaming");
    setBusy(false);
  }
});

$("stop").addEventListener("click", () => controller && controller.abort());

function parseFrame(frame) {
  let event = "message", data = "";
  for (const line of frame.split("\n")) {
    if (line.startsWith("event: ")) event = line.slice(7);
    else if (line.startsWith("data: ")) data += line.slice(6);
  }
  return { event, data: data ? JSON.parse(data) : {} };
}

function onEvidence(data) {
  const titles = [...new Set(data.evidence.map((e) => e.document_title))];
  $("sources").textContent = `Reading ${data.evidence.length} passages from ${titles.length} document(s): ${titles.join(", ")}`;
}

function onFinal(r, firstText, total, thought) {
  // The final event is authoritative: replace the streamed text with the validated answer.
  const answer = $("answer");
  answer.textContent = r.answer;
  answer.classList.toggle("abstained", r.abstained);

  for (const c of r.conflicts || []) {
    const box = el("div", "conflict");
    box.append(el("strong", null, `Sources disagree on ${c.topic}: `));
    box.append(c.claims.map((k) => `${k.value} [${k.n}] (${k.document_title}${k.content_date ? `, ${k.content_date}` : ""})`).join(" vs "));
    if (c.resolved_by) box.append(` — current per [${c.resolved_by}]`);
    $("conflicts").append(box);
  }
  for (const c of r.citations) {
    const li = el("li", null, `[${c.n}] ${c.document_title}${c.section_path ? ` › ${c.section_path}` : ""}${c.page_number ? `, p. ${c.page_number}` : ""}`);
    li.append(el("span", "excerpt", c.excerpt));
    $("citations").append(li);
  }
  const parts = [];
  if (r.cached) parts.push("cached answer");
  if (thought) parts.push(`thinking from ${Math.round(thought.firstAt)} ms (~${thought.tokens} tokens)`);
  if (firstText !== null && !r.cached) parts.push(`first words after ${Math.round(firstText)} ms`);
  parts.push(`complete after ${Math.round(total)} ms`);
  if (r.usage && r.usage.input_tokens) parts.push(`${r.usage.input_tokens} in / ${r.usage.output_tokens} out tokens`);
  if (r.model) parts.push(r.model);
  $("meta").textContent = parts.join(" · ");
  setStatus(r.abstained ? "No supported answer." : "Done.");
}

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

function reset() {
  $("out").hidden = false;
  for (const id of ["sources", "thinking", "answer", "conflicts", "citations", "meta"]) $(id).replaceChildren();
  $("thinking").hidden = true;
  $("answer").className = "answer streaming";
}

function setBusy(busy, msg) {
  $("go").disabled = busy;
  $("stop").disabled = !busy;
  if (msg) setStatus(msg);
}

function setStatus(msg) {
  $("status").textContent = msg;
}
