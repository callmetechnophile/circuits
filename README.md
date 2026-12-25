# CIRCUITS
### Agentic Scientific Research and Experimental Validation Framework

**CIRCUITS** is a proposed research-orchestration framework for turning engineering questions into traceable, reproducible research workflows. It is designed to coordinate literature discovery, evidence synthesis, hypothesis formation, experiment planning, tool-backed simulation, quantitative analysis, and validation.

CIRCUITS is part of the CUPRUM engineering ecosystem. CUPRUM supplies controlled compute and tool execution; CIRCUITS owns the research workflow, evidence model, and experiment logic.

> **Project status:** Initial architecture and repository foundation. The workflow below defines the intended system; it must not be interpreted as a claim that the agents, integrations, or experiment runner are already implemented.

**Repository:** [github.com/callmetechnophile/circuits](https://github.com/callmetechnophile/circuits)

---

## Research problem

Engineering research is often split across papers, datasheets, simulation tools, notebooks, datasets, and manually maintained experiment records. This makes it difficult to trace a conclusion back to its evidence, reproduce a result, or distinguish a measured outcome from a model-generated hypothesis.

CIRCUITS is intended to provide a structured workflow in which every research claim and experiment has provenance, explicit assumptions, and a validation state.

## Proposed research pipeline

```mermaid
flowchart TD
    Q[Research question and constraints] --> L[Literature and technical evidence retrieval]
    L --> S[Evidence extraction and claim synthesis]
    S --> H[Falsifiable hypothesis]
    H --> P[Experiment plan and measurable criteria]
    P --> X[Tool-backed execution through CUPRUM]
    X --> A[Analysis, baselines, uncertainty]
    A --> V[Validation and human review]
    V --> R[Auditable research report]
    A -->|failed or inconclusive| P
```

## Intended system responsibilities

| Research stage | Intended responsibility | Required output |
|---|---|---|
| Intake | Define research question, scope, constraints, and success criteria | Structured research brief |
| Evidence retrieval | Discover scholarly and technical sources | Source records with provenance |
| Evidence synthesis | Extract claims, methods, assumptions, and contradictions | Evidence matrix |
| Hypothesis development | Formulate falsifiable, bounded hypotheses | Hypothesis record |
| Experiment design | Define variables, controls, baselines, metrics, and stopping criteria | Reproducible experiment specification |
| Execution | Dispatch approved workloads to CUPRUM-managed tools | Run metadata and raw artifacts |
| Analysis | Evaluate results, uncertainty, and baseline comparisons | Analysis report |
| Validation | Check evidence quality and require review where appropriate | Validation decision |
| Reporting | Assemble traceable findings and limitations | Research dossier |

## Architecture principles

- **Provenance by default:** each claim links to its source or experiment, including relevant revisions and extracted evidence.
- **Hypothesis is not evidence:** generated hypotheses remain explicitly labelled until tested.
- **Simulation is not physical validation:** simulated, measured, inferred, and speculative results remain separate.
- **Reproducible experiments:** capture source revision, tool and toolchain versions, input data, parameters, random seeds, hardware context, outputs, and logs.
- **Baseline-driven evaluation:** new methods must be compared against declared baselines using relevant metrics.
- **Uncertainty is reported:** failed runs, missing data, confidence limits, and unresolved contradictions are not hidden.
- **Human review:** consequential conclusions and external publication require human assessment.
- **Policy-bounded execution:** agents cannot bypass CUPRUM isolation, permissions, or workload controls.

## Relationship to the engineering ecosystem

```mermaid
flowchart LR
    C[CIRCUITS<br/>Research orchestration] -->|approved workload| U[CUPRUM<br/>Compute and tool control]
    U --> T[Simulation / EDA / scientific tools]
    T --> O[Artifacts, logs, measurements]
    O --> C
    W[WORKLINE<br/>Engineering design workflows] -. research inputs .-> C
    R[RADAR<br/>Radar-domain research] -. domain experiments .-> C
```

- **CIRCUITS:** research planning, evidence provenance, experiment orchestration, and validation workflow.
- **CUPRUM:** tool environments, compute execution, isolation, and workload records.
- **WORKLINE:** engineering requirements and hardware-design workflows.
- **RADAR:** radar-specific models, signal-processing experiments, and evaluation.

## Initial implementation boundary

The first implementation should remain deliberately small:

1. One research workflow coordinator.
2. A provenance-aware source and claim store.
3. A versioned experiment specification.
4. One reproducible experiment runner integrated with CUPRUM.
5. A report generator that separates evidence, inference, simulation, and speculation.

Additional specialist agents should be introduced only when a distinct role improves measurable quality or throughput. A large multi-agent fleet is not an initial requirement.

## Non-goals

- Replacing domain-specific simulation and EDA tools.
- Treating language-model output as scientific evidence.
- Claiming physical validation from simulation alone.
- Allowing agents unrestricted shell, network, or hardware access.
- Automating publication or consequential research decisions without human review.

## Current status and next engineering gates

The repository currently establishes the research direction and architecture. The next gates are to formalize the provenance schema, define the experiment specification, implement a minimal coordinator, and demonstrate one end-to-end reproducible workflow using a CUPRUM-managed tool.

Until those gates are met, capabilities described in this README remain **proposed**, not released functionality.

**Research focus:** agentic research workflows · scientific provenance · experiment design · reproducible simulation · evidence synthesis · validation engineering

---

## ECB (Engineering Context Bridge) V0.1

This repository now also contains the **ECB V0.1** implementation under `ecb/`, `adapters/`, `apps/`, `contracts/`, `migrations/`, `scripts/`, `deployment/`, and `tests/`, built sequentially from [`ecb/BUILD.md`](ecb/BUILD.md).

- **Architecture:** [`docs/architecture.md`](docs/architecture.md) (local SQLite + SurrealDB cloud on `feature/ecb-surrealdb-v0.1`, PostgreSQL retained for rollback)
- **Data model & setup:** [`docs/data-model.md`](docs/data-model.md), [`docs/setup.md`](docs/setup.md)
- **MCP server & HTTP API:** [`docs/mcp-and-api.md`](docs/mcp-and-api.md) (33 MCP tools via official `mcp==1.30.0` `FastMCP` over `stdio` and Streamable HTTP `/mcp`)
- **Antigravity integration:** [`docs/antigravity-integration.md`](docs/antigravity-integration.md)
- **Offline synchronization:** [`docs/synchronization.md`](docs/synchronization.md)
- **GitHub / ChatGPT fallback exchange:** [`docs/github-and-chatgpt-exchange.md`](docs/github-and-chatgpt-exchange.md)
- **Operations & readiness:** [`docs/operations.md`](docs/operations.md)
- **Milestone evidence reports:** [`ecb/output-v1.md`](ecb/output-v1.md) through [`ecb/output-v6.md`](ecb/output-v6.md)
- **SurrealDB migration report:** [`ecb/migration-surrealdb-report.md`](ecb/migration-surrealdb-report.md)

