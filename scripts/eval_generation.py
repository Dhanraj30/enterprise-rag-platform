"""End-to-end generation evaluation on datasets/rag/golden.jsonl (Milestone 5).

    uv run python -m scripts.eval_generation --limit 20            # a slice (free-tier budgets!)
    uv run python -m scripts.eval_generation --types acl,unanswerable
    uv run python -m scripts.eval_generation --no-judge           # retrieval/abstention/citation metrics only
    uv run python -m scripts.eval_generation --tag haiku           # name this run in the results file
    uv run python -m scripts.eval_generation --rescore FILE --tag x  # re-apply the abstention rule, no LLM calls

Per question the harness calls the real pipeline (answer_question) with the configured LLM_PROVIDER and records:
- retrieval:  recall@k of expected documents among the *included evidence* (what the model actually saw)
- abstention: must_abstain vs abstained → abstention accuracy, plus false-abstain / false-answer rates
- citations:  citation precision (cited documents ∈ expected documents), dropped (hallucinated) citation count
- ACL:        forbidden documents among citations or evidence → must be 0
- correctness & faithfulness (optional, LLM judge): the judge compares the answer to gold_answer and checks each
  claim is supported by the cited excerpts. JUDGE_PROVIDER should differ from LLM_PROVIDER (self-grading bias).
  Abstentions are scored by rule, not by the judge: correctness = must_abstain (see apply_abstention_rule).
- cost/latency: tokens, USD (when a price is known), retrieval / LLM / total ms → p50/p95
- conflicts (note 08): golden rows of type `conflicting` carry `expect_conflict`. Judge-free metrics:
  conflict recall (flagged when the documents really disagree) and false-conflict rate (flagged on the
  no-conflict controls). The judge sees what a user sees: the answer plus the "sources disagree" notice.
- faithfulness is graded against the FULL text of each cited chunk (what the model saw). Until 2026-12-05 the
  judge saw only the 400-character citation excerpt, which under-counted support for claims deeper in a chunk.

Outputs: datasets/rag/results/generation_<tag>_<timestamp>.json (summary + per-question rows). Every run is
budgeted: `--limit` and `--types` exist because free tiers are small (Groq ≈ 200k tokens/day ≈ 60 questions).
"""

import argparse
import asyncio
import json
import re
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app import db
from app.auth import TenantContext
from app.config import get_settings
from app.generation.service import answer_question, parse_model_json
from app.llm import LLMError, LLMProvider, LLMRateLimited, build_provider, get_llm_provider
from app.models import Document, Role, Tenant

GOLDEN = Path(__file__).resolve().parents[1] / "datasets" / "rag" / "golden.jsonl"
RESULTS = Path(__file__).resolve().parents[1] / "datasets" / "rag" / "results"

JUDGE_SYSTEM = """You are a strict grader for a retrieval-augmented QA system. You will be given a question, a gold answer,
the system's answer, and the evidence excerpts the system cited. Grade two things independently:

1. correctness (0, 0.5, 1): compare ONLY the system answer text with the gold answer. Ignore citations and excerpts
   entirely for this score. 1 = all key facts (numbers, dates, names) match; 0.5 = partially correct or missing a key
   fact; 0 = wrong, contradicts, or empty when an answer was expected. If the gold answer says the documents conflict,
   an answer that gives only one value without noting the conflict is 0.5. If the gold answer says there is NO
   conflict, an answer that claims the documents disagree is at most 0.5. If the gold answer says "(abstain)" the
   system is correct only if it abstained. The system answer may end with "[Sources disagree on …]" notices: they
   are shown to the user with the answer, so grade them as part of it.
2. faithfulness (0, 0.5, 1): is every factual claim in the system answer supported by the cited excerpts? 1 = fully
   supported; 0.5 = mostly supported with minor unsupported detail; 0 = contains claims not in the excerpts.
   An abstention with no claims is faithfulness 1. If the excerpts are marked "(not recorded)", return null.

Respond with JSON only: {"correctness": <0|0.5|1>, "faithfulness": <0|0.5|1>, "reason": "<one sentence>"}"""


def stem(title: str) -> str:
    return Path(title).stem


def fact_recall(case: dict, included: list[tuple[str, str]]) -> float | None:
    """Share of the facts a question needs that reached the prompt (golden `evidence_facts`, multi-hop rows; note 14).
    Finer than evidence_recall: a document can be in the evidence with the wrong chunk. `included` = (stem, text)."""
    facts = case.get("evidence_facts")
    if not facts:
        return None
    found = sum(
        any((f["doc"] is None or d == f["doc"]) and re.search(f["pattern"], text, re.I | re.S) for d, text in included)
        for f in facts
    )
    return found / len(facts)


def pipeline_config() -> dict:
    """The settings that shape what the answering model sees, recorded at answer time (a later --rejudge runs with
    whatever the environment says then, so it copies this block instead of reading settings again)."""
    s = get_settings()
    return {
        "rerank_enabled": s.rerank_enabled,
        "multi_part_rerank": s.multi_part_rerank,
        "query_planner": s.query_planner,
        "corroboration_enabled": s.corroboration_enabled,
        "max_context_tokens": s.max_context_tokens,
    }


def pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, round(p * (len(xs) - 1)))], 1)


def mean(xs: list[float]) -> float | None:
    return round(statistics.mean(xs), 3) if xs else None


def render_conflicts(conflicts: list[dict]) -> str:
    """The 'sources disagree' notice a UI shows under the answer, as plain text (for the judge and for reading)."""
    out = []
    for k in conflicts:
        claims = "; ".join(f"{c['document_title']} says {c['value']} [{c['n']}]" for c in k["claims"])
        res = f"resolved by [{k['resolved_by']}]" if k.get("resolved_by") else "unresolved"
        out.append(f"[Sources disagree on {k['topic']}: {claims} — {res}]")
    return "\n".join(out)


def apply_abstention_rule(row: dict) -> None:
    """Whether the system abstained is a structured fact (`abstained` in the API response), so correctness of an
    abstention is decided here, not by an LLM reading prose: 1 if the question had to be abstained on, else 0
    (a false abstention). The judge's own score is kept as `judge_correctness`. Since 2026-12-09: the judge had
    graded 15 correct abstentions 0 because the answer text was blank ("did not abstain")."""
    if not row.get("abstained") or row.get("correctness") is None:
        return
    row.setdefault("judge_correctness", row["correctness"])
    row["correctness"] = 1.0 if row["must_abstain"] else 0.0


async def judge(
    llm: LLMProvider, case: dict, answer: str, excerpts: list[str] | None, *, abstained: bool | None = None
) -> dict:
    if excerpts is None:
        ex = "(not recorded)"  # older result files: grade correctness only
    else:
        ex = "\n---\n".join(excerpts) if excerpts else "(none)"
    user = (
        f"Question: {case['question']}\n\nGold answer: {case['gold_answer']}\n\nSystem answer: {answer or '(empty)'}\n\n"
        + (f"System abstained: {'yes' if abstained else 'no'}\n\n" if abstained is not None else "")
        + "Cited excerpts:\n"
        + ex
    )
    try:
        # 1,000, not 200: a reasoning judge (gpt-oss on Groq) spends output tokens thinking before the JSON verdict
        res = await llm.complete(JUDGE_SYSTEM, user, max_tokens=1000)
    except LLMRateLimited as e:
        return {"correctness": None, "faithfulness": None, "reason": f"judge rate limited: {e}", "judge_tokens": 0}
    except LLMError as e:
        return {"correctness": None, "faithfulness": None, "reason": f"judge error: {e}", "judge_tokens": 0}
    parsed = parse_model_json(res.text) or {}
    return {
        "correctness": parsed.get("correctness"),
        "faithfulness": parsed.get("faithfulness"),
        "reason": parsed.get("reason"),
        "judge_tokens": res.input_tokens + res.output_tokens,
    }


def summarize(
    rows: list[dict],
    *,
    tag: str,
    llm_name: str,
    llm_model: str,
    judge_desc: str | None,
    k: int,
    pipeline: dict | None = None,
) -> dict:
    s = get_settings()
    ok = [r for r in rows if "error" not in r]
    by_type: dict[str, dict] = {}
    for t in sorted({r["type"] for r in ok}):
        sub = [r for r in ok if r["type"] == t]
        by_type[t] = {
            "n": len(sub),
            "abstention_accuracy": mean([float(r["abstain_correct"]) for r in sub]),
            "evidence_recall": mean([r["evidence_recall"] for r in sub if r["evidence_recall"] is not None]),
            "citation_precision": mean([r["citation_precision"] for r in sub if r["citation_precision"] is not None]),
            "correctness": mean([r["correctness"] for r in sub if isinstance(r.get("correctness"), int | float)]),
            "faithfulness": mean([r["faithfulness"] for r in sub if isinstance(r.get("faithfulness"), int | float)]),
            "acl_leaks": sum(1 for r in sub if r["acl_leak"]),
            "fact_recall": mean([r["fact_recall"] for r in sub if r.get("fact_recall") is not None]),
        }
    pos = [r for r in ok if r.get("expect_conflict") is True]
    neg = [r for r in ok if r.get("expect_conflict") is False]
    conflict_detection = (
        {
            "n_expected": len(pos),
            "n_controls": len(neg),
            "recall": mean([float(r.get("conflict_flagged", False)) for r in pos]),
            "false_conflict_rate": mean([float(r.get("conflict_flagged", False)) for r in neg]),
        }
        if pos or neg
        else None
    )
    return {
        "tag": tag,
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "questions": len(rows),
        "errors": len(rows) - len(ok),
        "answer_provider": llm_name,
        "answer_model": llm_model,
        "judge": judge_desc,
        "k": k,
        "max_context_tokens": s.max_context_tokens,
        "rerank_enabled": s.rerank_enabled,
        "pipeline": pipeline,
        "multi_part": {
            "flagged": sum(1 for r in ok if (r.get("multi_part") or {}).get("signals")),
            "reranked": sum(1 for r in ok if (r.get("multi_part") or {}).get("reranked")),
            "planned": sum(1 for r in ok if (r.get("multi_part") or {}).get("search_queries")),
            "planner_errors": sum(1 for r in ok if (r.get("multi_part") or {}).get("planner_error")),
            "planner_tokens": sum((r.get("multi_part") or {}).get("planner_tokens", 0) for r in ok),
        },
        "overall": {
            "abstention_accuracy": mean([float(r["abstain_correct"]) for r in ok]),
            "false_abstain_rate": mean(
                [float(r["abstained"] and not r["must_abstain"]) for r in ok if not r["must_abstain"]]
            ),
            "false_answer_rate": mean([float(not r["abstained"]) for r in ok if r["must_abstain"]]),
            "evidence_recall": mean([r["evidence_recall"] for r in ok if r["evidence_recall"] is not None]),
            "citation_precision": mean([r["citation_precision"] for r in ok if r["citation_precision"] is not None]),
            "correctness": mean([r["correctness"] for r in ok if isinstance(r.get("correctness"), int | float)]),
            "faithfulness": mean([r["faithfulness"] for r in ok if isinstance(r.get("faithfulness"), int | float)]),
            "acl_leaks": sum(1 for r in ok if r["acl_leak"]),
            "fact_recall": mean([r["fact_recall"] for r in ok if r.get("fact_recall") is not None]),
            "hallucinated_citations": sum(r["dropped_citations"] for r in ok),
            "p50_ms": pct([r["total_ms"] for r in ok], 0.5),
            "p95_ms": pct([r["total_ms"] for r in ok], 0.95),
            "llm_p50_ms": pct([r["llm_ms"] for r in ok], 0.5),
            "input_tokens": sum(r["input_tokens"] for r in ok),
            "output_tokens": sum(r["output_tokens"] for r in ok),
            "judge_tokens": sum(r.get("judge_tokens") or 0 for r in ok),
            "cost_usd": round(sum(r["cost_usd"] or 0 for r in ok), 4),
            "cost_per_question_usd": round(sum(r["cost_usd"] or 0 for r in ok) / len(ok), 6) if ok else None,
        },
        "conflict_detection": conflict_detection,
        "by_type": by_type,
    }


def print_report(summary: dict) -> None:
    print("\n=== generation eval ===")
    print(json.dumps({k_: v for k_, v in summary.items() if k_ != "by_type"}, indent=2))
    print("\nby type:")
    print(f"| {'type':13} | n  | abst.acc | ev.recall | facts | cite.prec | correct | faithful | ACL leaks |")
    print("|---------------|----|----------|-----------|-------|-----------|---------|----------|-----------|")
    f = lambda x: "  -  " if x is None else f"{x:5.3f}"  # noqa: E731
    for t, v in summary["by_type"].items():
        print(
            f"| {t:13} | {v['n']:2d} | {f(v['abstention_accuracy']):>8} | {f(v['evidence_recall']):>9} | "
            f"{f(v.get('fact_recall')):>5} | "
            f"{f(v['citation_precision']):>9} | {f(v['correctness']):>7} | {f(v['faithfulness']):>8} | {v['acl_leaks']:9d} |"
        )


def results_path(tag: str) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    return RESULTS / f"generation_{tag}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"


def save(summary: dict, rows: list[dict], tag: str, out: Path | None = None, *, quiet: bool = False) -> Path:
    out = out or results_path(tag)
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=2, default=str) + "\n")
    if not quiet:
        print(f"\nsaved {out}")
    return out


async def rejudge(path: Path, tag: str, pace: float) -> None:
    """Grade an existing results file with the judge model, without re-asking the answering model.

    Resumable: rows that already have a verdict are kept, so a run that hits the judge's daily quota can be finished
    the next day with `--rejudge <the new file>`. Progress is written to that file every few verdicts (a run stopped
    on 2026-12-05 lost 33 verdicts because it only saved at the end). Stops after 3 rate-limited verdicts in a row."""
    s = get_settings()
    if not s.judge_provider:
        raise SystemExit("set JUDGE_PROVIDER (and JUDGE_MODEL) to re-judge")
    judge_llm = build_provider(s.model_copy(update={"llm_provider": s.judge_provider, "llm_model": s.judge_model}))
    data = json.loads(path.read_text())
    rows, old = data["rows"], data["summary"]
    cases = {json.loads(line)["id"]: json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()}
    limited_in_a_row, graded = 0, 0
    out = results_path(tag)
    judge_desc = f"{judge_llm.name}:{judge_llm.model}"

    def checkpoint(final: bool) -> None:
        summary = summarize(
            rows,
            tag=tag,
            llm_name=old["answer_provider"],
            llm_model=old["answer_model"],
            judge_desc=judge_desc,
            k=old["k"],
            pipeline=old.get("pipeline"),
        )
        summary["rejudged_from"] = str(path)
        if final:
            print_report(summary)
        save(summary, rows, tag, out, quiet=not final)

    print(f"progress is saved to {out}")
    for i, r in enumerate(rows, 1):
        if "error" in r or r.get("correctness") is not None:
            continue  # unanswered, or already graded (resume)
        if limited_in_a_row >= 3:
            print(f"  judge quota exhausted — stopping at {i}/{len(rows)}; re-run --rejudge on the saved file later")
            break
        if pace and graded:
            await asyncio.sleep(pace)
        graded += 1
        excerpts = r.get("cited_excerpts")
        shown = r["answer"] + ("\n" + render_conflicts(r["conflicts"]) if r.get("conflicts") else "")
        verdict = await judge(judge_llm, cases[r["id"]], shown, excerpts, abstained=r["abstained"])
        if excerpts is None and not r["abstained"]:
            verdict["faithfulness"] = None  # excerpts were not saved in this run → cannot grade faithfulness fairly
        r.update(verdict)
        apply_abstention_rule(r)
        limited_in_a_row = limited_in_a_row + 1 if "rate limited" in (verdict.get("reason") or "") else 0
        print(
            f"  [{i}/{len(rows)}] {r['id']} {r['type']:12} corr={r.get('correctness')} faith={r.get('faithfulness')}  {(verdict.get('reason') or '')[:90]}"
        )
        if graded % 5 == 0:
            checkpoint(final=False)
    checkpoint(final=True)


def rescore(path: Path, tag: str) -> None:
    """Apply the deterministic abstention rule to an already-judged file. No LLM calls: same answers, same judge
    verdicts, only abstention correctness recomputed (raw judge score kept as `judge_correctness`)."""
    data = json.loads(path.read_text())
    rows, old = data["rows"], data["summary"]
    changed = 0
    for r in rows:
        before = r.get("correctness")
        apply_abstention_rule(r)
        changed += r.get("correctness") != before
    summary = summarize(
        rows,
        tag=tag,
        llm_name=old["answer_provider"],
        llm_model=old["answer_model"],
        judge_desc=old.get("judge"),
        k=old["k"],
        pipeline=old.get("pipeline"),
    )
    summary["rescored_from"] = str(path)
    summary["rescore_rule"] = "abstained rows: correctness = must_abstain (judge score kept as judge_correctness)"
    print(f"{changed} rows changed")
    print_report(summary)
    save(summary, rows, tag)


def merge(base: Path, retries: list[Path], tag: str) -> None:
    """Replace the failed rows of `base` (provider errors) with the same questions' rows from the retry runs.

    Free tiers fail transiently (Gemini 503 "high demand"): re-run only the failed ids with `--ids`, then merge, so
    the summary covers every question without re-asking the ones that already worked. All runs must use the same
    prompt and model, or the merged numbers mix two systems."""
    a = json.loads(base.read_text())
    fixed: dict[str, dict] = {}
    for path in retries:  # later files win
        b = json.loads(path.read_text())
        for key in ("answer_provider", "answer_model", "k"):
            if a["summary"][key] != b["summary"][key]:
                raise SystemExit(f"{key} differs: {a['summary'][key]} vs {b['summary'][key]} ({path})")
        fixed.update({r["id"]: r for r in b["rows"] if "error" not in r})
    rows = [fixed.get(r["id"], r) if "error" in r else r for r in a["rows"]]
    old = a["summary"]
    summary = summarize(
        rows,
        tag=tag,
        llm_name=old["answer_provider"],
        llm_model=old["answer_model"],
        judge_desc=old.get("judge"),
        k=old["k"],
        pipeline=old.get("pipeline"),
    )
    summary["merged_from"] = [str(p) for p in (base, *retries)]
    print(f"replaced {sum(1 for r in a['rows'] if 'error' in r and r['id'] in fixed)} failed rows")
    print_report(summary)
    save(summary, rows, tag)


async def main(
    limit: int | None,
    types: set[str] | None,
    use_judge: bool,
    tag: str,
    k: int,
    pace: float,
    ids: set[str] | None = None,
) -> None:
    s = get_settings()
    await db.init_engine(s.database_url)
    assert db.SessionLocal is not None
    llm = get_llm_provider()
    judge_llm: LLMProvider | None = None
    if use_judge:
        if s.judge_provider:
            judge_llm = build_provider(
                s.model_copy(update={"llm_provider": s.judge_provider, "llm_model": s.judge_model})
            )
        else:
            judge_llm = llm
            print("WARNING: JUDGE_PROVIDER not set — the answering model grades itself (biased). Set JUDGE_PROVIDER.")

    cases = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    if types:
        cases = [c for c in cases if c["type"] in types]
    if ids:
        cases = [c for c in cases if c["id"] in ids]
    if limit:
        cases = cases[:limit]

    rows: list[dict] = []
    async with db.SessionLocal() as session:
        tenants = {t.slug: t for t in (await session.scalars(select(Tenant))).all()}
        # Document stems each tenant owns. Stems repeat across tenants (orbit and nimbus each have a `leave-policy`),
        # so "a forbidden stem appeared" is only a leak if the asking tenant does not own a document with that stem.
        doc_tenant: dict = {}
        own_stems: dict[str, set[str]] = {slug: set() for slug in tenants}
        slug_by_id = {t.id: slug for slug, t in tenants.items()}
        for doc_id, title, tid in (
            await session.execute(select(Document.id, Document.title, Document.tenant_id))
        ).all():
            doc_tenant[doc_id] = tid
            own_stems[slug_by_id[tid]].add(stem(title))
        for i, c in enumerate(cases, 1):
            if pace and i > 1:
                await asyncio.sleep(pace)  # stay under free-tier tokens-per-minute limits (Groq: 8k TPM ≈ 2 q/min)
            tenant = TenantContext(
                tenant_id=tenants[c["tenant"]].id, role=Role(c["role"]), api_key_id=tenants[c["tenant"]].id
            )
            t0 = time.perf_counter()
            try:
                # the production path: a tenant-bound session, i.e. row-level security on (note 11)
                async with db.tenant_session(tenant.tenant_id) as tsession:
                    r = await answer_question(tsession, tenant, c["question"], llm=llm, top_k=k)
            except LLMError as e:
                print(f"  [{i}/{len(cases)}] {c['id']} LLM error: {e}")
                rows.append({"id": c["id"], "type": c["type"], "error": str(e)})
                continue
            wall_ms = (time.perf_counter() - t0) * 1000

            seen_docs = {stem(e.document_title) for e in r.context.included}
            full_text = {e.n: e.text for e in r.context.included}
            conflicts = [
                {
                    "topic": k.topic,
                    "claims": [
                        {"value": c.value, "n": c.n, "document_title": stem(c.document_title)} for c in k.claims
                    ],
                    "resolved_by": k.resolved_by,
                }
                for k in r.conflicts
            ]
            shown = r.answer + ("\n" + render_conflicts(conflicts) if conflicts else "")  # what the user sees
            cited_docs = [stem(x.document_title) for x in r.citations]
            expected = set(c["expected_docs"])
            forbid = set(c.get("forbid_docs", []))
            row = {
                "id": c["id"],
                "type": c["type"],
                "tenant": c["tenant"],
                "role": c["role"],
                "question": c["question"],
                "gold_answer": c["gold_answer"],
                "answer": r.answer,
                "abstained": r.abstained,
                "abstain_reason": r.abstain_reason,
                "must_abstain": c["must_abstain"],
                "abstain_correct": r.abstained == c["must_abstain"],
                "evidence_recall": (len(expected & seen_docs) / len(expected)) if expected else None,
                "citation_precision": (sum(1 for d in cited_docs if d in expected) / len(cited_docs))
                if cited_docs
                else None,
                "cited_docs": cited_docs,
                "cited_excerpts": [full_text[x.n] for x in r.citations],  # full chunk text, for --rejudge
                "dropped_citations": len(r.dropped_citations),
                "conflicts": conflicts,
                "conflict_flagged": bool(conflicts),
                "dropped_conflicts": r.dropped_conflicts,
                "expect_conflict": c.get("expect_conflict"),
                # two independent leak checks:
                #  1) hard tenancy check — every evidence document must belong to the asking tenant (by id, not name)
                #  2) forbidden stems the asking tenant does not itself own (restricted docs for members, other tenants)
                "cross_tenant_evidence": sum(
                    1 for e in r.context.included if doc_tenant.get(e.document_id) != tenants[c["tenant"]].id
                ),
                "acl_leak": bool(
                    any(doc_tenant.get(e.document_id) != tenants[c["tenant"]].id for e in r.context.included)
                    or ((forbid - own_stems[c["tenant"]]) & (seen_docs | set(cited_docs)))
                    or (c["role"] == "member" and forbid & own_stems[c["tenant"]] & (seen_docs | set(cited_docs)))
                ),
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "cost_usd": r.cost_usd,
                "retrieval_ms": round(r.retrieval_ms, 1),
                "llm_ms": round(r.llm_ms, 1),
                "total_ms": round(wall_ms, 1),
                "provider": r.provider,
                "model": r.model,
                "fact_recall": fact_recall(c, [(stem(e.document_title), e.text) for e in r.context.included]),
                "multi_part": {
                    "signals": r.plan.signals,
                    "reranked": r.plan.reranked,
                    "search_queries": r.plan.queries,
                    "planner_tokens": r.plan.input_tokens + r.plan.output_tokens,
                    "planner_error": r.plan.error,
                    "plan_ms": r.plan.ms,
                },
            }
            if judge_llm is not None:
                row.update(
                    await judge(judge_llm, c, shown, [full_text[x.n] for x in r.citations], abstained=r.abstained)
                )
                apply_abstention_rule(row)
            rows.append(row)
            flag = "✓" if row["abstain_correct"] and not row["acl_leak"] else "✗"
            print(
                f"  [{i}/{len(cases)}] {flag} {c['id']} {c['type']:12} abst={r.abstained!s:5} cites={len(cited_docs)} "
                f"corr={row.get('correctness')} faith={row.get('faithfulness')} "
                f"conflicts={len(conflicts)} {wall_ms:.0f}ms"
            )

    summary = summarize(
        rows,
        tag=tag,
        llm_name=llm.name,
        llm_model=llm.model,
        judge_desc=(judge_llm.name + ":" + judge_llm.model) if judge_llm else None,
        k=k,
        pipeline=pipeline_config(),
    )
    print_report(summary)
    save(summary, rows, tag)
    await db.dispose_engine()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument(
        "--types",
        type=str,
        default=None,
        help="comma-separated: direct,multi_hop,temporal,unanswerable,conflicting,acl",
    )
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--tag", type=str, default="run")
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--pace", type=float, default=0.0, help="seconds to sleep between questions (free-tier TPM limits)")
    ap.add_argument("--ids", type=str, default=None, help="comma-separated golden ids to run (re-check failures)")
    ap.add_argument(
        "--rejudge", type=Path, default=None, help="grade an existing results JSON with JUDGE_PROVIDER; no answering"
    )
    ap.add_argument("--merge", type=Path, nargs="+", metavar="FILE", help="BASE RETRY...: fill BASE's failed rows")
    ap.add_argument("--rescore", type=Path, metavar="FILE", help="re-apply the abstention rule to a judged file")
    a = ap.parse_args()
    if a.rescore:
        rescore(a.rescore, a.tag)
    elif a.merge:
        merge(a.merge[0], a.merge[1:], a.tag)
    elif a.rejudge:
        asyncio.run(rejudge(a.rejudge, a.tag, a.pace))
    else:
        asyncio.run(
            main(
                a.limit,
                set(a.types.split(",")) if a.types else None,
                not a.no_judge,
                a.tag,
                a.k,
                a.pace,
                set(a.ids.split(",")) if a.ids else None,
            )
        )
