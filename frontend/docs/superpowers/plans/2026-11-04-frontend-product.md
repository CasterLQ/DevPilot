# DevPilot Frontend Product Implementation Plan

> **实施入口已更新（2026-11-04，P2 完成后）：** 后续执行以 [P2 后前端实施计划](2026-11-04-frontend-p2-integration.md) 为准。本文件保留初始规划与已完成小项历史；原 F0–F3 产品范围继续有效，不能依据下文“后端正在开发”推断 P2 尚未完成。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship an independently built and deployed responsive DevPilot web product with real bearer-backed access, task SSE, approval and memory workflows, honest capability states, and one-command Compose startup.

**Architecture:** Next.js serves the UI and a same-origin BFF. The BFF encrypts the backend bearer in an HttpOnly session cookie, forwards allow-listed requests to the private Python API, and streams POST SSE without browser access to backend credentials. A frontend event adapter and typed services map actual backend data into task-focused responsive views.

**Tech Stack:** Next.js App Router, React, TypeScript strict, Tailwind CSS, shadcn/ui, TanStack Query, Zustand, Zod, Lucide, Vitest, Testing Library, Playwright, pnpm.

**Spec:** `DevPilot_Frontend_Codex_Spec.md`; design: `frontend/docs/superpowers/specs/2026-11-04-frontend-design.md`.

**Current status:** Planning and an initial code baseline exist. Milestones remain unaccepted; see `frontend/docs/IMPLEMENTATION_STATUS.md` for actual checks and gaps. Manual event recovery by Last-Event-ID is wired through the BFF and workspace, with service-level tests. Backend changes are ongoing; do not infer absence from older audit snapshots.

## Global Constraints

- Keep the existing Python + Agno + AgentOS backend architecture and data intact.
- Connect available workflows to real APIs; no mock behavior or hardcoded operational metrics.
- Never send backend/model/MCP administrator credentials to browser JavaScript.
- Let server authorization decide access; UI affordances do not enforce security.
- Clearly mark missing metrics, replay, recovery, or management capabilities.
- Verify current package versions before pinning and commit the lockfile.
- Match reference screenshots' information hierarchy while keeping values backend-sourced.
- Do not add fake streaming, seeded operational data, or pretend approval executes a GitHub write.

## Review Focus

- Invalid/expired bearer, missing permission, cross-project resource, 401 logout, and forged Origin must fail without leaking data.
- Duplicate/out-of-order SSE IDs, terminal pause/failure, broken connection, and task GET conflict must not create duplicate messages or false success.
- `task_completed=false` after a terminal native run and `ready/PENDING` after approval remain visibly incomplete.
- A terminal event may be absent at stream close; refetch authoritative task state and show recovery limits.
- Responsive/mobile forms must not hide approval/task state or produce duplicate actions.

---

### Task 1: Contract ledger and application foundation

**Files:**
- Modify: `frontend/docs/BACKEND_AUDIT.md`
- Create: `frontend/package.json`, `frontend/pnpm-lock.yaml`, TypeScript/Next/PostCSS/lint configs, `.env.example`, frontend `Dockerfile`
- Create: `frontend/src/app/*`, `frontend/src/styles/*`, `frontend/src/components/*`, `frontend/tests/*`
- Modify: root `.gitignore` only if new generated output needs exclusion

**Interfaces:** Keep backend files beneath `backend/`; use verified compatible stable versions of requested stack.

- [ ] Verify the working tree and inspect only current auth, business, governance, recovery, and trace contracts.
- [ ] Create tests for responsive shell navigation and honest unavailable/empty states.
- [ ] Initialize Next app, strict TypeScript, design tokens, reusable controls and error/loading boundaries.
- [ ] Run unit, lint, typecheck and production build.

### Task 2: Encrypted session BFF and auth identity contract

**Files:** `frontend/src/lib/server/session.ts`, `frontend/src/app/api/session/route.ts`, `frontend/src/app/api/session/me/route.ts`, `frontend/src/app/api/proxy/[...path]/route.ts`, auth tests; narrowly scoped backend current-user/project route only if missing.

**Interfaces:** AES-256-GCM session payload encrypted with 32-byte `AUTH_SECRET`; HttpOnly, SameSite=Strict, Secure in production, bounded cookie. Login probes backend identity before setting it. `GET /api/session/me` returns safe principal/project data without token/digest. Proxy allow-lists `/devpilot/*`, forwards credentials server-side, and enforces Origin for writes.

- [ ] Add failing tests for encryption, expiry, tamper, cookie flags, 401 and Origin enforcement.
- [ ] Add the minimal authorized-principal/project summary API only if current APIs lack it.
- [ ] Implement session, session routes, proxy method/path allow-list and safe error normalization.
- [ ] Test HTTP error mapping and prove secrets are absent from returned JSON.
- [ ] Run frontend tests plus focused backend auth/API regression tests.

### Task 3: Typed API client and real SSE adapter

**Files:** `frontend/src/types/{api,events}.ts`, `frontend/src/services/{api-client,tasks,events}.ts`, event tests.

**Interfaces:** `ApiError` carries HTTP status and safe user message. `streamTask(input, signal, onEvent)` POSTs JSON to same-origin proxy, incrementally parses SSE, de-duplicates `event_id`, maps seconds to ISO time, and safely represents unknown events. After stream completion, fetch `GET /devpilot/tasks/{task_id}?project_id=...` for final status.

- [ ] Test dedupe, split SSE frames, multiline data, unknown/malformed events, abort, EOF and paused result.
- [ ] Implement typed client/parser/adapter against current backend contract.
- [x] Verify the current `GET /devpilot/tasks/{task_id}/events` contract and forward `Last-Event-ID` through the BFF for manual recovery. Backend tests cover duplicate/foreign/invalid cursors and app restart replay. Browser proxy behavior, mid-stream auth revocation and automatic reconnect are still unverified.
- [x] Run frontend unit tests and typecheck for the adapter and manual recovery service.

### Task 4: Agent Chat, persisted run view, execution inspector

**Files:** `frontend/src/features/workspace/*`, `frontend/src/stores/workspace-store.ts`, product workspace route, workspace tests and Playwright spec.

**Interfaces:** Composer uses authorized `project_id`, `message`, optional `session_id`, `stream:true`. Render server events separately from final response; never claim token streaming. Cancel calls actual cancel endpoint. Refresh re-reads task view and identifies replay limits.

Cancel/resume must be gated by task-kind capability: governance task routes do not establish general analysis cancellation. A browser AbortController only disconnects the stream. Verify current backend support before enabling any general task cancellation control.

- [ ] Test server-only event content, business completion/insufficient evidence, errors and duplicate events.
- [ ] Implement three-pane desktop layout, responsive mobile panes, Agents/Tools/Sources/Trace inspector, cancellation, interruption and restore states.
- [ ] Add Playwright end-to-end against isolated temporary backend state and explicit local test identity.
- [ ] Run frontend suite and browser E2E.

### Task 5: Task Center and Approval Center

**Files:** Task/approval feature routes, tests and E2E; `backend/src/devpilot/api.py` plus focused test for authorized task listing only if no safe list API exists.

**Interfaces:** Task detail reuses real GET; paged task list returns only authorized rows. Approval decision posts `{decision,expected_version}`; stale state refreshes detail; ready/PENDING is not external execution success.

- [ ] Test filters, empty/error, paging, permissions, 409 refresh, duplicate clicks and rejection.
- [ ] Implement task list/detail/cancel and approve/reject/revoke from real APIs.
- [ ] Add E2E for analysis to preview to reject, with no claim of a GitHub write.
- [ ] Run focused backend and frontend regression suites.

### Task 6: Dashboard and Memory

**Files:** Dashboard/Memory feature routes and tests; minimal backend metrics/session list only after source capability check; reuse existing memory routes.

- [ ] Test no-data without fabricated zero or seeded values, memory scope, edit/delete persistence and confirmation.
- [ ] Implement confirmed metrics only; absent counters show “未采集/未接入”.
- [ ] Implement real memory list, capture, edit and delete and invalidate queries after confirmed success.

### Task 7: MCP, Knowledge, Observability and settings

**Files:** MCP/Knowledge/Observability feature routes/tests, `frontend/docs/API_INTEGRATION.md`; minimal backend routes only when confirmed safe and source-backed.

- [ ] Prove current API coverage before enabling commands; otherwise show explanatory unavailable states.
- [ ] Implement real server/tool history, knowledge indexing/search, and collected metrics only where APIs exist.
- [ ] To accept the complete product, provide all required resource-management APIs through minimal backend adapters and tests if still missing. Explanatory unavailable pages are interim states, not completion of MCP/Knowledge/Observability.
- [ ] Document exact endpoint, schema, permissions and unsupported operations.
- [ ] Test upload limits/indexing failures and absence of fabricated metrics if applicable.

### Task 8: Docker Compose, Nginx and quality gates

**Files:** root `docker-compose.yml`, `deploy/nginx/devpilot.conf`, `backend/Dockerfile`, init/healthcheck scripts if required, root/frontend deployment docs.

- [ ] Build independent backend/frontend services with internal-only API network, persistent SQLite/vector volumes and Nginx `/` + `/api` routing.
- [ ] Disable SSE proxy buffering and configure read timeout/body size.
- [ ] Add health checks, secret-free production env example, backup/restore and upgrade instructions.
- [ ] Run lint, typecheck, unit/component, E2E, production builds, secret scan, Compose validation and a local Compose smoke test.
- [ ] Report unsupported backend capabilities, launch commands/URL, and production identity limits.
