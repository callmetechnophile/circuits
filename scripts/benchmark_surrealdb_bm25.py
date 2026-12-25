"""Reproducible 10,000+ record synthetic BM25 benchmark & retrieval-quality evaluator.

Uses the actual SurrealDB schema (`apply_surrealdb_schema`) and actual ECB search
implementation (`ContextService.search`). Never claims synthetic results as production data.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from adapters.surrealdb import SurrealConfig, SurrealDatabase, apply_surrealdb_schema
from ecb.config import Settings
from ecb.domain.enums import RecordState, Role, TestStatus
from ecb.domain.models import (
    ContextRecordCreate,
    DecisionCreate,
    DecisionTransition,
    ExperimentCreate,
    HandoffCreate,
    ImplementationReportCreate,
    ProjectCreate,
    SpecificationCreate,
    TestRunCreate,
)
from ecb.security.context import CallerContext
from ecb.services.container import build_container

ADMIN = CallerContext(
    client_id="bench-admin",
    origin="benchmark",
    roles=frozenset({Role.ADMIN}),
    is_admin=True,
)

PROJECTS = (
    ("radar-dsp", "Radar DSP Pipeline"),
    ("cuprum-runtime", "Cuprum Runtime Engine"),
    ("circuits-core", "Circuits Research Core"),
    ("workline-eda", "Workline Hardware EDA"),
    ("ecb-platform", "ECB Context Platform"),
)

DOMAINS: dict[str, list[str]] = {
    "radar-dsp": [
        "chirp pulse compression",
        "Doppler FFT windowing",
        "CFAR threshold estimator",
        "phase-locked loop jitter",
        "matched filter sidelobe suppression",
        "FMCW beat frequency calibration",
    ],
    "cuprum-runtime": [
        "sandboxed tool isolation",
        "container resource quotas",
        "ephemeral worker lifecycle",
        "capability token scoping",
        "artifact digest attestation",
        "deterministic execution replay",
    ],
    "circuits-core": [
        "falsifiable hypothesis tracking",
        "provenance graph lineage",
        "experimental uncertainty bounds",
        "baseline comparison matrix",
        "evidence classification schema",
        "peer validation checklist",
    ],
    "workline-eda": [
        "differential pair impedance",
        "PCB thermal via stitching",
        "KiCad schematic ERC rules",
        "power rail decoupling capacitors",
        "four-layer stackup crosstalk",
        "BOM supplier lifecycle risk",
    ],
    "ecb-platform": [
        "transactional outbox synchronization",
        "SurrealDB RocksDB persistence",
        "BM25 English snowball analyzer",
        "frozen decision immutability",
        "explicit supersession lineage",
        "constant-time API key verification",
    ],
}

ADJECTIVES = ("primary", "auxiliary", "proposed", "verified", "legacy", "optimized", "bounded")
ACTIONS = ("calibrates", "enforces", "validates", "isolates", "measures", "tracks", "indexes")


@dataclass(frozen=True)
class QuerySpec:
    name: str
    category: str
    project_slug: str
    query: str
    relevant_keys: tuple[str, ...]


GOLD_QUERIES: tuple[QuerySpec, ...] = (
    QuerySpec(
        name="exact_adr_id",
        category="exact_identifier",
        project_slug="ecb-platform",
        query="ADR-0142",
        relevant_keys=("gold/adr-0142-surreal", "gold/adr-0142-notes"),
    ),
    QuerySpec(
        name="exact_spec_id",
        category="exact_identifier",
        project_slug="radar-dsp",
        query="SPEC-4409",
        relevant_keys=("gold/spec-4409-cfar",),
    ),
    QuerySpec(
        name="exact_commit_id",
        category="exact_identifier",
        project_slug="cuprum-runtime",
        query="COMMIT-a7f39c12",
        relevant_keys=("gold/commit-a7f39c12",),
    ),
    QuerySpec(
        name="exact_rf_id",
        category="exact_identifier",
        project_slug="workline-eda",
        query="RF-PLL-24GHZ",
        relevant_keys=("gold/rf-pll-24ghz", "gold/rf-pll-24ghz-layout"),
    ),
    QuerySpec(
        name="phrase_sidelobe",
        category="technical_phrase",
        project_slug="radar-dsp",
        query="kaiser window sidelobe attenuation",
        relevant_keys=("gold/radar-kaiser-1", "gold/radar-kaiser-2"),
    ),
    QuerySpec(
        name="phrase_outbox",
        category="technical_phrase",
        project_slug="ecb-platform",
        query="idempotent inbox conflict preservation",
        relevant_keys=("gold/ecb-outbox-1", "gold/ecb-outbox-2"),
    ),
    QuerySpec(
        name="phrase_thermal",
        category="technical_phrase",
        project_slug="workline-eda",
        query="microvia thermal resistance copper pour",
        relevant_keys=("gold/eda-thermal-1", "gold/eda-thermal-2"),
    ),
    QuerySpec(
        name="nl_hypothesis",
        category="natural_language",
        project_slug="circuits-core",
        query="how uncertainty bounds separate simulated evidence from measurements",
        relevant_keys=("gold/circuits-uncert-1", "gold/circuits-uncert-2"),
    ),
    QuerySpec(
        name="nl_sandbox",
        category="natural_language",
        project_slug="cuprum-runtime",
        query="restricting worker filesystem permissions without shell escapes",
        relevant_keys=("gold/cuprum-sec-1", "gold/cuprum-sec-2"),
    ),
    QuerySpec(
        name="scoped_cross_project_check",
        category="project_scoped",
        project_slug="ecb-platform",
        query="ZIRCONIUM_ISOLATION_TOKEN",
        relevant_keys=("gold/ecb-zirconium",),
    ),
)

GOLD_DOCS: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "ecb-platform",
        "gold/adr-0142-surreal",
        "ADR-0142 SurrealDB Cloud Persistence",
        "ADR-0142 approves native SurrealDB RocksDB persistence for cloud authoritative storage.",
        "decision",
    ),
    (
        "ecb-platform",
        "gold/adr-0142-notes",
        "ADR-0142 Migration Notes",
        "Operational rollback checklist accompanying ADR-0142 cloud migration.",
        "note",
    ),
    (
        "radar-dsp",
        "gold/spec-4409-cfar",
        "SPEC-4409 Adaptive CFAR Detector",
        "SPEC-4409 defines false-alarm regulation with guard cells and reference window averaging.",
        "specification",
    ),
    (
        "cuprum-runtime",
        "gold/commit-a7f39c12",
        "Worker Digest Verification COMMIT-a7f39c12",
        "COMMIT-a7f39c12 hardens artifact digest verification before job completion.",
        "implementation",
    ),
    (
        "workline-eda",
        "gold/rf-pll-24ghz",
        "RF-PLL-24GHZ Loop Filter Design",
        "RF-PLL-24GHZ third-order passive loop filter targets sub-degree RMS phase jitter.",
        "architecture",
    ),
    (
        "workline-eda",
        "gold/rf-pll-24ghz-layout",
        "RF-PLL-24GHZ Coplanar Waveguide",
        "Controlled 50-ohm coplanar waveguide routing rules for RF-PLL-24GHZ.",
        "hardware",
    ),
    (
        "radar-dsp",
        "gold/radar-kaiser-1",
        "Doppler Filter Windowing Study",
        (
            "Kaiser window sidelobe attenuation reaches -62 dB at beta 8.6 "
            "for Doppler clutter rejection."
        ),
        "experiment",
    ),
    (
        "radar-dsp",
        "gold/radar-kaiser-2",
        "Clutter Rejection Comparison",
        (
            "Comparing Hamming against Kaiser window sidelobe attenuation "
            "on synthetic range-Doppler maps."
        ),
        "experiment",
    ),
    (
        "ecb-platform",
        "gold/ecb-outbox-1",
        "Sync Engine Guarantees",
        (
            "Transactional outbox paired with idempotent inbox conflict "
            "preservation avoids silent overwrites."
        ),
        "architecture",
    ),
    (
        "ecb-platform",
        "gold/ecb-outbox-2",
        "Conflict Ledger Design",
        (
            "Why idempotent inbox conflict preservation stores both local "
            "and remote payloads verbatim."
        ),
        "note",
    ),
    (
        "workline-eda",
        "gold/eda-thermal-1",
        "QFN Exposed Pad Cooling",
        "Staggered microvia thermal resistance copper pour reduces junction temperature by 11 C.",
        "hardware",
    ),
    (
        "workline-eda",
        "gold/eda-thermal-2",
        "Thermal Stackup Measurements",
        "Microvia thermal resistance copper pour modeling across 2 oz outer layers.",
        "experiment",
    ),
    (
        "circuits-core",
        "gold/circuits-uncert-1",
        "Evidence Uncertainty Policy",
        (
            "Explicit uncertainty bounds separate simulated evidence from "
            "physical measurements inside dossiers."
        ),
        "architecture",
    ),
    (
        "circuits-core",
        "gold/circuits-uncert-2",
        "Simulation vs Validation Rules",
        "How uncertainty bounds separate simulated evidence from measurements in peer review.",
        "note",
    ),
    (
        "cuprum-runtime",
        "gold/cuprum-sec-1",
        "Filesystem Isolation Hardening",
        (
            "Restricting worker filesystem permissions without shell escapes "
            "via read-only bind mounts."
        ),
        "security",
    ),
    (
        "cuprum-runtime",
        "gold/cuprum-sec-2",
        "Runtime Containment Review",
        (
            "Seccomp and namespace rules restricting worker filesystem "
            "permissions without shell escapes."
        ),
        "security",
    ),
    (
        "ecb-platform",
        "gold/ecb-zirconium",
        "Project Isolation Marker",
        "ZIRCONIUM_ISOLATION_TOKEN scoped exclusively to ecb-platform project.",
        "note",
    ),
    # Same token inside a different project to prove strict project scoping
    (
        "radar-dsp",
        "noise/other-zirconium",
        "Radar Distractor Token",
        "ZIRCONIUM_ISOLATION_TOKEN intentionally planted in radar-dsp to verify scoping.",
        "note",
    ),
)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil(pct * len(sorted_vals)) - 1))
    return sorted_vals[idx]


def _seed_corpus(
    db: SurrealDatabase, target_context_count: int, seed: int
) -> tuple[dict[str, str], dict[str, Any]]:
    rng = random.Random(seed)
    apply_surrealdb_schema(db)

    svc = build_container(
        Settings(
            node_mode="cloud",
            cloud_database_backend="surrealdb",
            surrealdb_url=db.config.url,
            surrealdb_namespace=db.config.namespace,
            surrealdb_database=db.config.database,
            surrealdb_username=db.config.username,
            surrealdb_password=db.config.password,
        ),
        surreal_db=db,
    )
    project_ids: dict[str, str] = {}
    for slug, name in PROJECTS:
        p = svc.projects.register(ADMIN, ProjectCreate(slug=slug, name=name))
        project_ids[slug] = p.id

    # Seed realistic auxiliary records (specs, decisions, handoffs, reports, test runs, experiments)
    aux_counts = {
        "projects": len(PROJECTS),
        "specifications": 0,
        "decisions": 0,
        "handoffs": 0,
        "implementation_reports": 0,
        "test_runs": 0,
        "experiments": 0,
    }
    for slug, pid in project_ids.items():
        terms = DOMAINS[slug]
        for i in range(4):
            svc.specs.create(
                ADMIN,
                SpecificationCreate(
                    project_id=pid,
                    key=f"SPEC-{slug[:3].upper()}-{i + 1:02d}",
                    title=f"{terms[i % len(terms)].title()} Requirement",
                    body=f"System {rng.choice(ACTIONS)} {terms[i % len(terms)]} deterministically.",
                ),
            )
            aux_counts["specifications"] += 1
        for i in range(4):
            d = svc.decisions.create(
                ADMIN,
                DecisionCreate(
                    project_id=pid,
                    key=f"ADR-{slug[:3].upper()}-{i + 1:02d}",
                    title=f"Architecture choice for {terms[i % len(terms)]}",
                    rationale=(
                        f"Selected {rng.choice(ADJECTIVES)} approach "
                        f"for {terms[i % len(terms)]}."
                    ),
                ),
            )
            if i == 0:
                d = svc.decisions.transition(
                    ADMIN,
                    d.id,
                    DecisionTransition(expected_revision=1, target_state=RecordState.PROPOSED),
                )
                d = svc.decisions.transition(
                    ADMIN,
                    d.id,
                    DecisionTransition(expected_revision=2, target_state=RecordState.APPROVED),
                )
                svc.decisions.transition(
                    ADMIN,
                    d.id,
                    DecisionTransition(expected_revision=3, target_state=RecordState.FROZEN),
                )
            aux_counts["decisions"] += 1
        ho = svc.coordination.create_handoff(
            ADMIN,
            HandoffCreate(project_id=pid, title=f"Handoff {slug}", summary=f"Deliver {terms[0]}."),
        )
        rep = svc.coordination.publish_report(
            ADMIN,
            ImplementationReportCreate(
                project_id=pid, handoff_id=ho.id, title=f"Report {slug}", summary="Benchmark seeded"
            ),
        )
        svc.coordination.publish_test_run(
            ADMIN,
            TestRunCreate(
                project_id=pid,
                report_id=rep.id,
                suite_name="synthetic-seed",
                command="benchmark_surrealdb_bm25.py",
                status=TestStatus.PASSED,
                passed_count=10,
                failed_count=0,
                skipped_count=0,
                duration_ms=10.0,
            ),
        )
        svc.coordination.publish_experiment(
            ADMIN,
            ExperimentCreate(
                project_id=pid,
                title=f"Baseline {slug}",
                hypothesis=f"Evaluate {terms[1]}",
                parameters={"seed": seed},
                results={"synthetic": True},
                evidence_kind="simulated",
            ),
        )
        aux_counts["handoffs"] += 1
        aux_counts["implementation_reports"] += 1
        aux_counts["test_runs"] += 1
        aux_counts["experiments"] += 1

    # Seed gold relevance documents using ContextService
    t0 = time.perf_counter()
    for slug, key, title, content, cat in GOLD_DOCS:
        svc.context.publish(
            ADMIN,
            ContextRecordCreate(
                project_id=project_ids[slug],
                key=key,
                title=title,
                content=content,
                category=cat,
            ),
        )

    # Batch-insert synthetic corpus records directly (triggers live BM25 index!)
    remaining = max(0, target_context_count - len(GOLD_DOCS))
    batch_size = 200
    now_iso = datetime.now(UTC).isoformat()
    slugs = [s for s, _ in PROJECTS]
    created_count = len(GOLD_DOCS)
    for start in range(0, remaining, batch_size):
        end = min(remaining, start + batch_size)
        stmts: list[str] = []
        params: dict[str, Any] = {}
        for idx in range(start, end):
            slug = slugs[idx % len(slugs)]
            pid = project_ids[slug]
            t1, t2 = rng.sample(DOMAINS[slug], 2)
            rid_str = str(uuid.uuid4())
            seq = idx + 1
            p_i = idx - start
            params[f"rid_{p_i}"] = SurrealDatabase.record_id("context_records", rid_str)
            params[f"doc_{p_i}"] = {
                "entity_id": rid_str,
                "project_id": pid,
                "lineage_id": rid_str,
                "key": f"synth/{slug}/doc-{seq:05d}",
                "title": f"{rng.choice(ADJECTIVES).title()} {t1} record {seq}",
                "content": (
                    f"Synthetic engineering note {seq} for {slug}. "
                    f"Module {rng.choice(ACTIONS)} {t1} alongside {t2} "
                    f"under deterministic revision control and provenance checks."
                ),
                "category": rng.choice(("note", "architecture", "experiment", "review")),
                "revision": 1,
                "is_latest": True,
                "tags": [slug, "synthetic-bench"],
                "metadata": {"seed": seed, "seq": seq},
                "provenance_ref": f"synth:{seq}",
                "author_client_id": "bench-admin",
                "origin": "benchmark",
                "schema_version": "1.0",
                "created_at": now_iso,
            }
            stmts.append(f"CREATE $rid_{p_i} CONTENT $doc_{p_i};")
        db.execute_transaction(stmts, params)
        created_count += end - start

    elapsed_s = time.perf_counter() - t0
    rate = created_count / elapsed_s if elapsed_s > 0 else 0.0
    aux_counts["context_records"] = created_count
    # Audit count populated by services above
    audit_rows = db.query_rows("SELECT count() AS c FROM audit_events GROUP ALL;")
    aux_counts["audit_events"] = int(audit_rows[0]["c"]) if audit_rows else 0

    meta = {
        "seed": seed,
        "corpus_counts": aux_counts,
        "total_records": sum(aux_counts.values()),
        "indexing_elapsed_s": round(elapsed_s, 3),
        "indexing_records_per_sec": round(rate, 1),
    }
    return project_ids, meta


def _run_benchmark(
    db: SurrealDatabase, project_ids: dict[str, str], repeats: int, k: int = 5
) -> dict[str, Any]:
    svc = build_container(
        Settings(
            node_mode="cloud",
            cloud_database_backend="surrealdb",
            surrealdb_url=db.config.url,
            surrealdb_namespace=db.config.namespace,
            surrealdb_database=db.config.database,
            surrealdb_username=db.config.username,
            surrealdb_password=db.config.password,
        ),
        surreal_db=db,
    )
    latencies_ms: list[float] = []
    precisions: list[float] = []
    recalls: list[float] = []
    rrs: list[float] = []
    per_query: list[dict[str, Any]] = []

    for qs in GOLD_QUERIES:
        pid = project_ids[qs.project_slug]
        rel = set(qs.relevant_keys)
        q_lats: list[float] = []
        last_hits: list[str] = []
        for _ in range(repeats):
            t0 = time.perf_counter()
            hits = svc.context.search(ADMIN, pid, qs.query, limit=k)
            q_lats.append((time.perf_counter() - t0) * 1000.0)
            last_hits = [h.key for h in hits]
        latencies_ms.extend(q_lats)
        q_lats_sorted = sorted(q_lats)

        hits_k = last_hits[:k]
        tp = sum(1 for hk in hits_k if hk in rel)
        prec = tp / k
        rec = tp / len(rel) if rel else 0.0
        rr = 0.0
        for rank, hk in enumerate(hits_k, start=1):
            if hk in rel:
                rr = 1.0 / rank
                break
        precisions.append(prec)
        recalls.append(rec)
        rrs.append(rr)
        per_query.append(
            {
                "name": qs.name,
                "category": qs.category,
                "query": qs.query,
                "project": qs.project_slug,
                "p50_ms": round(_percentile(q_lats_sorted, 0.50), 3),
                "p95_ms": round(_percentile(q_lats_sorted, 0.95), 3),
                "precision_at_k": round(prec, 3),
                "recall_at_k": round(rec, 3),
                "reciprocal_rank": round(rr, 3),
                "top_k_keys": hits_k,
                "relevant_keys": list(qs.relevant_keys),
                "no_cross_project_leak": "noise/other-zirconium" not in hits_k,
            }
        )

    latencies_ms.sort()
    return {
        "k": k,
        "repeats_per_query": repeats,
        "total_queries_executed": len(latencies_ms),
        "latency_ms": {
            "p50": round(_percentile(latencies_ms, 0.50), 3),
            "p95": round(_percentile(latencies_ms, 0.95), 3),
            "p99": round(_percentile(latencies_ms, 0.99), 3),
            "mean": round(statistics.mean(latencies_ms), 3),
            "max": round(max(latencies_ms), 3),
        },
        "quality": {
            f"precision_at_{k}": round(statistics.mean(precisions), 4),
            f"recall_at_{k}": round(statistics.mean(recalls), 4),
            "mrr": round(statistics.mean(rrs), 4),
        },
        "per_query": per_query,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", choices=["index-and-bench", "bench-only"], default="index-and-bench"
    )
    parser.add_argument("--url", default="ws://127.0.0.1:8010/rpc")
    parser.add_argument("--ns", default="ecb_bench_10k")
    parser.add_argument("--db", default="ecb_bench_10k")
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", required=True)
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--report-path", type=Path, required=True)
    args = parser.parse_args()

    db = SurrealDatabase(
        SurrealConfig(
            url=args.url,
            namespace=args.ns,
            database=args.db,
            username=args.user,
            password=args.password,
        )
    )
    try:
        version = db.server_version()
        if args.mode == "index-and-bench":
            project_ids, index_meta = _seed_corpus(db, args.count, args.seed)
        else:
            proj_rows = db.query_rows("SELECT * FROM projects;")
            project_ids = {str(r["slug"]): str(r["entity_id"]) for r in proj_rows}
            cnt_rows = db.query_rows("SELECT count() AS c FROM context_records GROUP ALL;")
            index_meta = {
                "seed": args.seed,
                "context_records_present": int(cnt_rows[0]["c"]) if cnt_rows else 0,
            }

        bench = _run_benchmark(db, project_ids, repeats=args.repeats, k=5)
        report = {
            "timestamp": datetime.now(UTC).isoformat(),
            "mode": args.mode,
            "synthetic_data": True,
            "server_version": version,
            "endpoint": args.url,
            "namespace": args.ns,
            "database": args.db,
            "index": index_meta,
            "benchmark": bench,
        }
        payload = json.dumps(report, indent=2)
        args.report_path.write_text(payload + "\n", encoding="utf-8")
        print(payload)
    finally:
        db.close()


if __name__ == "__main__":
    main()
