# Agent Protocol

Project QUOTE coordinates multiple specialized agent roles through a structured, file-based collaboration protocol.

## Roles & Responsibilities

| Role | Responsibility |
| --- | --- |
| **Research Director** | Reviews and approves specifications, scientific hypotheses, normative rules, evaluation methodologies, and phase gates. |
| **Implementation Orchestrator** | Coordinates tasks across swarms, validates bridge metadata and parsed responses, manages integration, and enforces acceptance criteria. |
| **Implementation Swarm** | Builds, tests, and verifies simulator code, reference baselines, fixtures, replay tooling, and the React terminal against approved specifications. |
| **Documentation Swarm** | Produces concise, accurate, publicly clean Markdown documentation grounded strictly in approved specifications and verified state. |

## File-Based Collaboration Protocol

Coordination uses structured JSON messages stored in dedicated collaboration directories:

- **Requests:** Outbound task or review payloads submitted to a role (for example, `REQ-0001-phase0-kickoff`).
- **Responses:** Structured replies containing `request_id`, `decision`, `approval_status`, `reasoning_summary`, specifications, risks, acceptance criteria, and required follow-ups.

### Request & Response Statuses

- `PENDING` — Submitted and awaiting processing.
- `APPROVED` — Approved as normative direction or phase gate clearance.
- `CHANGES_REQUESTED` — Requires revisions before approval.
- `REJECTED` — Declined with documented rationale.
- `BLOCKED` — Cannot proceed due to a missing dependency or unresolved ambiguity.

### Atomic Writes

To prevent partial reads or corrupted handoffs, writers should write payloads to a temporary file and atomically rename them into their final destination path.

## Public vs. Private Record Separation

- **Public documentation** (such as `README.md` and `docs/*.md`) must remain clean and portable: no private paths, credentials, personal metadata, fabricated claims, or claims that unbuilt future rounds are implemented.
- **Internal collaboration records** (requests, responses, logs, and verification artifacts) are kept separately from public-facing documentation.
- Verification evidence should be summarized into public reports only after independent confirmation.
