# ANTIGRAVITY EXECUTION PROMPT — M2 — MCP Server and Application API

**Project:** ECB — Engineering Context Bridge  
**Milestone:** M2 / V0.1  
**Execution mode:** Inspect → plan → implement → test → report  
**Required output file:** `output-v2.md`

---

## 1. Your role

Act as the lead implementation engineer for ECB. You are modifying the actual repository, not writing a proposal. Make working, testable changes. Do not claim that a feature exists merely because a file or interface was generated.

## 2. Mandatory reading order

Read these files before changing code:

1. `BUILD.md` — complete master specification.
2. `build-v2.md` — this milestone prompt.
3. Read and validate output-v1.md and every earlier output-v*.md in order. Verify their claims against the actual repository, tests and Git history.
4. Inspect all relevant source files, tests, migrations, configuration and Git history.

If the repository does not contain the required documents, stop and report the missing files instead of inventing prior milestone completion.

## 3. Current milestone objective

Expose the tested M1 application services through a secure MCP server and a typed HTTP API. Keep transport handlers thin.

## 4. Required implementation tasks

1. Read and verify M1 output and implementation.
2. Implement FastAPI application lifecycle, dependency wiring, health/readiness endpoints and structured request logging.
3. Implement the official MCP Python SDK server using the supported SDK API and transport configuration. Verify exact SDK version/API from installed package documentation; do not invent imports.
4. Implement project, context, specification and decision tools only where corresponding services exist.
5. Add MCP resources/prompts only when they provide useful stable context; do not duplicate every tool as a resource.
6. Add per-client authentication and project-scoped authorization middleware for remote access. For local stdio, define a secure local trust model and document its limitations.
7. Validate all tool inputs with Pydantic schemas and return structured, bounded outputs.
8. Ensure errors are explicit and never return success-shaped placeholder responses.
9. Add MCP protocol/contract tests using an MCP test client or supported SDK testing utilities.
10. Add API integration tests for authorization, validation and error handling.
11. Document local stdio startup and remote Streamable HTTP startup.

## 5. Acceptance criteria

- [ ] MCP server starts using the documented command.
- [ ] A test MCP client can discover and invoke implemented tools.
- [ ] Tool operations call application services rather than embedding domain logic.
- [ ] Invalid inputs are rejected with useful errors.
- [ ] Unauthorized clients and cross-project access are rejected.
- [ ] Health/readiness endpoints behave correctly.
- [ ] No placeholder tool reports a successful mutation.
- [ ] Protocol and API tests pass and are recorded.

Every checkbox must be marked `PASS`, `FAIL` or `NOT RUN` in `output-v2.md`, with evidence. Do not mark a criterion PASS based on code inspection alone when execution is required.

## 6. Engineering constraints

- Preserve all existing working functionality.
- Do not rewrite completed milestones without a demonstrated defect or documented migration need.
- Follow `BUILD.md` frozen architecture decisions.
- Keep domain logic independent from MCP/HTTP transport.
- Use migrations for schema changes.
- Add tests for every new behavior and regression.
- Never commit secrets or real credentials.
- Do not execute destructive operations without explicit user authorization.
- Do not fabricate test results, benchmark numbers, commits, endpoints or deployment status.
- If a dependency/API is uncertain, inspect its installed version and official documentation before coding.
- Keep changes scoped to this milestone.
- If a prerequisite is broken, make the smallest repair, record it, and explain why it was necessary.

## 7. Execution procedure

1. Inspect Git status. Do not discard uncommitted user work.
2. Record starting commit/branch and working-tree state.
3. Build a concise implementation plan based on actual repository state.
4. Implement the milestone in small, reviewable steps.
5. Run formatting, lint, type checking and relevant tests available in the project.
6. Add or update tests for all new functionality.
7. Run migrations against disposable test databases where applicable.
8. Inspect the final diff for accidental changes, secrets, dead code and scope creep.
9. Update documentation affected by the implementation.
10. Complete `output-v2.md` using the report template below.
11. Do not automatically start milestone M3. Stop and report.

## 8. Required output report format

Write `output-v2.md` with these headings:

```markdown
# ECB Milestone M2 Output

## 1. Status
- Status: COMPLETE / PARTIAL / BLOCKED
- Date/time UTC:
- Branch:
- Starting commit:
- Ending commit:
- Working tree status:

## 2. Executive summary

## 3. Repository inspection
- Prior outputs inspected:
- Prior claims verified:
- Existing defects or gaps:

## 4. Deliverables
| File/component | Change | Evidence |

## 5. Implementation details

## 6. Data model / API / protocol changes

## 7. Commands executed
| Command | Exit status | Notes |

## 8. Tests and verification
| Test | Result | Evidence |
Include counts and actual results. Use NOT RUN when not executed.

## 9. Acceptance criteria
Copy every criterion from this prompt and mark PASS / FAIL / NOT RUN with evidence.

## 10. Security and reliability review

## 11. Deviations and rationale

## 12. Known defects and limitations

## 13. Next milestone handoff
- What is ready:
- What is incomplete:
- Exact files the next milestone must inspect:
- Risks:
- Recommended first action:

## 14. Final assessment
COMPLETE / PARTIAL / BLOCKED, with a factual explanation.
```

## 9. Completion rule

A milestone is `COMPLETE` only when all required acceptance criteria pass. If any required criterion fails or is not run, use `PARTIAL` or `BLOCKED`. Be explicit.

**The output report is the handoff contract for the next milestone.** Write it accurately and preserve it in the repository.