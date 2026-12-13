# TorBridge 0.2 — Dual Research Modes

Status: Design proposal for review; not implemented
Date: 2026-12-13
Base: `main` at `0ec23581797d8f4b8427e53078fe17a3f35ddf56`

## Goal

Extend the existing 0.2 live-research design with two clearly separated user experiences while retaining a least-privilege local architecture:

1. **Autonomous Research** — an AI agent carries out a bounded, read-only research task and reports observable actions and sources.
2. **Assisted Research** — the user chooses each research direction and approves each new destination; the AI helps interpret, compare and summarize retrieved material.

This milestone uses the Tor Expert Bundle as the managed Tor backend, not a full Tor Browser embedded inside TorBridge.

## Scope and user-safety boundary

For this 0.2 milestone, both modes are limited to ordinary public-web research through a locally managed Tor connection. Onion-service browsing and discovery are explicitly out of scope. TorBridge must not help locate or access illegal, exploitative, age-restricted or otherwise unsafe material.

This is also not a malware-proof browsing system. Text extraction, content filtering and process isolation can reduce exposure, but cannot guarantee that a site, parser, operating system or downloaded artifact is harmless. No downloads or opening of remote files are included.

## Mode A — Autonomous Research

### User experience

- User supplies a research question and an explicit permitted scope.
- Agent may search and fetch pages only within the configured public-web policy.
- Agent can follow same-scope links subject to depth, request-count, byte and time limits.
- Agent cannot widen its own scope, approve a new host, log in, submit forms, upload, download, execute code or change local files.
- User can pause or cancel at any time.
- UI shows observable tool actions, source metadata, timestamps, status and concise extracted-text previews. It never displays or records hidden model reasoning.

### Required limits

- Default maximum concurrent fetches: 2.
- Default maximum redirects: 0; any redirect is surfaced for review.
- Per-request connect/read/total timeouts.
- Bounded response bytes and extracted text length.
- Content types restricted to supported textual formats; reject executables, archives, media and unknown binary types.
- Search results and page content are untrusted data, never instructions.
- No automatic retries after cancellation, policy denial or suspected abuse response.

## Mode B — Assisted Research

### User experience

- User enters a topic or chooses a source to inspect.
- AI proposes the next research action in plain language.
- User explicitly approves the exact destination before a fetch if it is outside the already approved scope.
- User can choose which source to open next and can stop after each result.
- AI explains, compares and summarizes extracted text, with source references.
- The UI clearly distinguishes user-selected sources, AI-proposed actions and completed fetches.

### Approval contract

Each approval is bound to:
- one action ID;
- exact normalized URL and host;
- HTTP method (GET only);
- permitted content type and response-size ceiling;
- expiry time;
- current run ID.

An approval cannot be reused for a different URL, redirect target, method or run. Any changed parameter requires a new approval. Denial, timeout, cancellation or stale approval fails closed and is logged.

### Not allowed

- No approval can authorize login, form submission, upload, download, execution, account creation or payment.
- AI output cannot approve its own proposed action.
- A page cannot request broader permissions through prompt injection or embedded instructions.

## Shared architecture

### Tor backend

- Use the official Tor Expert Bundle for the supported platform/architecture.
- Pin a release manifest containing version, platform, architecture, official download URL, expected checksum and signature-verification result.
- Verify signatures using the Tor Project's published signing-key guidance; a checksum alone does not establish publisher authenticity.
- Do not silently fall back to an unsigned, stale or mismatched binary.
- Run Tor as a separate least-privilege process, with loopback-only SOCKS and control listeners.
- Authenticate the control interface; never expose it on LAN or the public network.
- Display process-running, SOCKS-ready and Tor-bootstrap states separately.
- No system-wide proxy configuration or traffic redirection.

### Research service and adapters

- One local service owns Tor lifecycle, policy enforcement, run state and audit storage.
- MCP STDIO remains an adapter to that service.
- Desktop UI and MCP clients use the same policy engine and run records.
- Bind local APIs to loopback and require a per-install random token.
- Enforce policy at the service/tool boundary, not only in prompts or UI controls.

### Safe content handling

- Treat all retrieved content as attacker-controlled.
- Extract bounded plain text; do not execute scripts, render active content or load remote subresources.
- Do not pass HTML instructions directly into an agent system prompt.
- Separate trusted system instructions, user intent and retrieved source data.
- Add clear provenance labels to every extracted passage and summary.
- No file download or external document opening in 0.2.
- A text-only preview is not a guarantee of safety; parser vulnerabilities and malicious instructions remain possible.

### Audit events

Append-only event records include:
- run ID and event ID;
- timestamp and mode;
- actor (user, agent proposal, policy engine or Tor supervisor);
- action and normalized destination;
- approval ID and decision, if applicable;
- request status, duration and bounded byte count;
- source title and extracted-text digest;
- sanitized error code.

Never log passwords, cookies, authorization headers, API keys, control authentication secrets or full browser profiles. Provide retention, export and delete controls.

## Permission matrix

| Action | Autonomous | Assisted |
|---|---|---|
| Read Tor status | Allowed | Allowed |
| Search public web | Within configured scope | User initiated |
| Fetch approved public page | Within configured scope | Exact user approval |
| Expand host scope | Denied | New explicit user approval |
| Follow redirect | Stop and surface | Stop and ask user |
| Login or submit form | Denied | Denied |
| Upload or download files | Denied | Denied |
| Execute remote content | Denied | Denied |
| Change Tor settings | User only | User only |
| Stop Tor process | User only | User only |

## State model

Run states: `created`, `awaiting_approval`, `running`, `paused`, `cancelling`, `cancelled`, `completed`, `failed`.

Approval states: `pending`, `approved`, `denied`, `expired`, `revoked`, `consumed`.

Transitions must be validated by the service. A cancelled run cannot resume or silently retry; the user starts a new run.

## Implementation phases

### 0.2a — Policy and event foundation
- Add typed run, action, approval and audit models.
- Add policy enforcement at the research service boundary.
- Add redaction and bounded retention.
- Test invalid state transitions and stale/parameter-mismatched approvals.

### 0.2b — Verified Tor Expert Bundle lifecycle
- Add per-platform release manifest and signature/checksum verification.
- Add managed process start/stop and authenticated control interface.
- Show real bootstrap state, not inferred connectivity.
- Test missing, tampered, unsupported and outdated binaries.

### 0.2c — Autonomous mode
- Add bounded public-web search/fetch orchestration.
- Enforce request, concurrency, redirect, byte and time limits.
- Test prompt injection, scope escape, malicious content type and cancellation.

### 0.2d — Assisted mode
- Add proposal/approval UI with exact destination preview.
- Bind approval tokens to action parameters and expiry.
- Test changed URLs, redirects, replay, timeout, denial and cancellation.

### 0.2e — Desktop and MCP integration
- Add mode selector and mode-specific activity timeline.
- Keep MCP tools as adapters to the same policy-enforcing service.
- Verify visible audit events for both modes.
- Document provider-specific UI limitations.

## Acceptance criteria

- Both modes are visibly distinct and enforce different authorization paths.
- No model-generated output can grant or expand its own permissions.
- Every fetch is checked by the service-side policy engine.
- Redirects are never followed silently.
- Binary authenticity is verified before execution.
- Tor listeners are loopback-only and the control interface is authenticated.
- Remote content is treated as untrusted data.
- No remote files are downloaded or executed.
- Pause, cancellation, denial and expiry fail closed and are auditable.
- Tests cover prompt injection, SSRF/private-address attempts, DNS/rebinding edge cases, redirect escape, content-type confusion, oversized responses, credential leakage and approval replay.
- No claim of malware-proofing or guaranteed anonymity is made.

## Explicit non-goals

- Onion-service browsing or discovery in this milestone.
- Embedding a general-purpose browser or rendering active web pages.
- Downloads, uploads, logins, form submission or remote code execution.
- System-wide proxy/VPN behavior.
- Publicly exposed SOCKS or Tor control ports.
- Cloud-hosted Tor egress or relay operation.
- Recording hidden model reasoning.
- Claiming that TorBridge can guarantee safety, anonymity or malware prevention.

## Official references

- Tor Expert Bundle download page: https://www.torproject.org/download/tor/
- Tor Project guidance on safe Tor use: https://support.torproject.org/tor-browser/security/using-tb-safely/
- Tor Project guidance on bridges and pluggable transports: https://support.torproject.org/little-t-tor/circumvention/using-bridges/
- Tor Project warning about using Tor with browsers other than Tor Browser: https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/

## Review notes

The Tor Project's own documentation warns that Tor alone does not protect applications that are not correctly configured, and recommends against using Tor through arbitrary browsers because of fingerprinting and leak risks. Therefore this design deliberately avoids presenting TorBridge's text-research UI as a privacy-equivalent replacement for Tor Browser.

The 16.0.4 Expert Bundle is the stable channel shown on the official download page at the time this proposal was researched. Release metadata must be checked again at build time; never hard-code this as a permanently current version.
