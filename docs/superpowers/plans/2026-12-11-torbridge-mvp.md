# TorBridge 0.1 MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a locally runnable read-only MCP documentation fetcher and minimal cross-platform desktop dashboard.

**Architecture:** Python 3.11+ package with URL policy, SOCKS5 HTTP GET, MCP STDIO, CLI and Tkinter dashboard. Provider-specific local MCP templates share one backend; cloud-only providers require a later authenticated relay.

**Tech Stack:** Python 3.11+, asyncio, standard-library html.parser, Tkinter, unittest, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-11-torbridge-mvp-design.md`

## Global Constraints
- No system-wide routing or public SOCKS/MCP listener.
- Local SOCKS5 proxy must be on loopback; default `127.0.0.1:9050`.
- Only allowlisted technical documentation hosts and standard HTTP(S) ports.
- No onion services, URL credentials, redirects, logins, forms, uploads, downloads or write operations.
- Maximum response body 512 KiB; returned text maximum 20,000 characters.
- Python minimum version 3.11.
- SOCKS5 reachability is not proof of Tor bootstrap.

## Review Focus
- Unsupported SOCKS5 authentication method: reject cleanly.
- Chunked response: decode without exceeding the body limit.
- Missing Content-Length: read to EOF within the configured limit.
- HTTPS: preserve certificate verification and correct SNI.
- Prompt injection in page text: expose as untrusted text, never execute it.

---

### Task 1: Local MCP and SOCKS5 vertical slice
- [x] Add URL policy tests before implementation.
- [x] Implement URL policy and text extraction.
- [x] Implement SOCKS5 domain-mode connection and bounded HTTP GET.
- [x] Implement MCP initialize, tools/list, tools/call, ping and STDIO.
- [x] Run the complete unittest suite.

### Task 2: Desktop entrypoints and provider templates
- [x] Add CLI and Tkinter desktop dashboard.
- [x] Add Codex, Claude Desktop, Cursor and VS Code config templates.
- [x] Add Gemini API local function-calling adapter.
- [x] Add local plugin package.

### Task 3: CI, docs and release packaging
- [x] Add cross-platform test workflow for Windows, Linux and macOS.
- [x] Add manual/tag-triggered desktop packaging workflow.
- [x] Document unsupported iOS and cloud-relay scope.
- [ ] Verify CI results and desktop artifacts on GitHub Actions.
