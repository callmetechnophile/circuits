# CIRCUITS Research Architecture

## Purpose
CIRCUITS is an agentic scientific research framework intended to operate within the CUPRUM ecosystem. It aims to make AI-assisted research reproducible by coordinating specialized agents across literature discovery, evidence extraction, hypothesis development, experiment planning, simulation, analysis, and validation.

## Proposed research workflow
1. **Research intake:** Convert a research question into a scoped problem statement and explicit constraints.
2. **Evidence retrieval:** Search scholarly sources and technical references; retain provenance and citations.
3. **Synthesis:** Extract claims, methods, assumptions, and contradictions into structured evidence.
4. **Hypothesis and experiment planning:** Propose falsifiable hypotheses and pre-register measurable outcomes.
5. **Tool-backed execution:** Dispatch approved workloads to CUPRUM-managed tools and environments.
6. **Analysis:** Collect outputs, compare against baselines, quantify uncertainty, and detect failed runs.
7. **Research review:** Produce an auditable report that distinguishes evidence, inference, simulation, and speculation.

## Ecosystem role
CIRCUITS is the research orchestration layer. CUPRUM supplies controlled compute and tool execution; domain repositories such as RADAR supply research workloads; WORKLINE supplies engineering design workflows; SKILLS can provide reusable capability discovery.

## Non-negotiable design constraints
- Every claim must retain source or experiment provenance.
- Agents must not present generated hypotheses as established findings.
- Simulation output is not experimental validation.
- Experiments must record code revision, tool versions, inputs, parameters, seeds, hardware, and outputs.
- Execution must pass CUPRUM policy gates; agents must not bypass isolation or permissions.
- Human review is required for consequential scientific conclusions and external publication.

## Initial implementation boundary
Start with one research coordinator, a small set of bounded specialist roles, a provenance store, and one reproducible experiment runner. Add agents only when an independently testable responsibility justifies them.

## Suggested GitHub topics
`agentic-ai`, `scientific-research`, `multi-agent-systems`, `computational-science`, `simulation`, `research-automation`

## Status
This document defines intended direction, not a claim that the proposed research workflow is already implemented.
