# ANTIGRAVITY EXECUTION PROMPT — M5 — GitHub and ChatGPT-Compatible Context Exchange

**Project:** ECB — Engineering Context Bridge  
**Milestone:** M5 / V0.1  
**Execution mode:** Inspect → plan → implement → test → report  
**Required output file:** `output-v5.md`

---

## 1. Your role

Act as the lead implementation engineer for ECB. You are modifying the actual repository, not writing a proposal. Make working, testable changes. Do not claim that a feature exists merely because a file or interface was generated.

## 2. Mandatory reading order

Read these files before changing code:

1. `BUILD.md` — complete master specification.
2. `build-v5.md` — this milestone prompt.
3. Read and validate output-v4.md and every earlier output-v*.md in order. Verify their claims against the actual repository, tests and Git history.
4. Inspect all relevant source files, tests, migrations, configuration and Git history.

If the repository does not contain the required documents, stop and report the missing files instead of inventing prior milestone completion.

## 3. Current milestone objective

Create a reliable repository-backed exchange path for specifications, decisions and implementation reports, plus a GitHub adapter with least-privilege access.

## 4. Required implementation tasks

1. Read and verify M1–M4 outputs and actual code.
2. Define which records are mirrored to Git and which remain database-only. Never mirror secrets, credentials, private logs or unrestricted source content.
3. Implement a GitHub adapter using supported APIs and least-privilege authentication. Prefer GitHub App or narrowly scoped tokens; never hardcode credentials.
4. Implement export/import of approved project context artifacts using deterministic Markdown/JSON formats with schema/version metadata.
5. Use stable file paths and avoid overwriting unrelated user documentation. Detect concurrent Git changes and create a conflict rather than force-pushing.
6. Implement provenance metadata linking exported files to ECB record IDs, revisions and event IDs.
7. Implement an implementation-report publishing workflow that can create a branch/commit or pull request only when configured and authorized. Default to non-destructive behavior.
8. Document the ChatGPT fallback workflow: retrieve repository artifacts through the connected GitHub integration or normal repository access. Explicitly distinguish this from native MCP connectivity.
9. Keep the remote MCP endpoint client-neutral. Do not assume ChatGPT Go supports arbitrary custom MCP servers.
10. Add tests for export determinism, import validation, duplicate imports, Git conflicts, permission failures and secret redaction.
11. Document setup, scopes, credential rotation and revocation.

## 5. Acceptance criteria

- [ ] Approved specifications and decisions can be exported as versioned artifacts.
- [ ] Implementation reports can be published with commit provenance.
- [ ] Re-importing the same artifact is idempotent.
- [ ] Concurrent Git changes are detected without destructive overwrite.
- [ ] Secrets and sensitive values are excluded from exports.
- [ ] GitHub permission failures are handled safely.
- [ ] ChatGPT fallback workflow is documented and accurately described.
- [ ] Tests pass with exact evidence recorded.

Every checkbox must be marked `PASS`, `FAIL` or `NOT RUN` in `output-v5.md`, with evidence. Do not mark a criterion PASS based on code inspection alone when execution is required.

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
10. Complete `output-v5.md` using the report template below.
11. Do not automatically start milestone M6. Stop and report.

## 8. Required output report format

Write `output-v5.md` with these headings:

```markdown
# ECB Milestone M5 Output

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