# CareerCompass Performance Diagnostic Report

**Run date:** 2026-09-25  
**Runtime tested:** configured PostgreSQL/Supabase deployment, using the existing database rows through Flask test-client sessions. No records, passwords, resumes, or schema data were created, changed, or disclosed.

## Executive summary

The observed slowness is real and is not a generic dashboard-template or browser-JavaScript problem.

1. **`GET /dashboard` took 49.361 s.** Its measured Job Match stage consumed **41.040 s**. Database work consumed another **7.379 s across 10 queries**. The template stage did not cross the 1 s diagnostic threshold.
2. **PostgreSQL/Supabase request latency is also independently high.** A direct pooled `SELECT 1` took 2.594 s in the matrix. In a separate direct psycopg control, repeated `SELECT 1` calls took 0.397–1.160 s in default transaction mode and 0.352–0.712 s in autocommit mode. This is substantial remote database/network latency even for trivial work.
3. **The pool was not exhausted during the run.** It ended with 3 available connections, 0 waiting, out of a 2–10 connection pool. One initial wait was recorded (4.609 s), while all normal route requests reported 0.000 s acquisition time after warmup.
4. **`INTRANS` is explained by normal psycopg transaction semantics, not proven to be a leak.** A read-only `SELECT` starts a transaction when autocommit is disabled. The existing helpers close/return the connection without an explicit commit/rollback for reads, and psycopg-pool rolls it back before reuse. The rollback log is therefore expected cleanup. It is noisy and adds at least a reset round trip, but the run found no checked-out connections at completion.
5. **No 500 response occurred in this diagnostic matrix**, so there is no Python traceback to attribute for the reported browser 500 yet. The added opt-in handler will log the real exception and endpoint when it recurs in a development run.

The primary measured root cause for the student dashboard is repeated sequential semantic Job Match computation. The secondary root cause across nearly every authenticated module is the cumulative effect of remote PostgreSQL operations that each take roughly 0.4–2.4 s. Supabase Storage is a tertiary contributor on applicant/admin pages that check resumes one at a time.

## Diagnostic instrumentation added

The code changes are development-only and disabled unless `PERFORMANCE_DIAGNOSTICS=1` is set.

- Flask request timing: method, route, status, total duration, query count, aggregate query time, and pool acquisition time.
- Slow request marker at a configurable 1 s default threshold.
- PostgreSQL connection acquisition, query, commit, rollback, and pool-return timings. Logs identify the SQL operation/table only; they never log query values, credentials, sessions, or resumes.
- Supabase Storage method, status, and duration logging.
- Dashboard stage timings for lookup, resume metadata/analysis, metrics, active jobs, Job Match, and template rendering.
- An opt-in 500 handler that logs the original Python exception traceback without changing the response.

Run the complete read-only diagnostic again with:

```powershell
$env:PERFORMANCE_DIAGNOSTICS = '1'
python performance_diagnostics.py
```

## Startup and ML measurements

| Measurement | Result | Interpretation |
| --- | ---: | --- |
| Cold `SentenceTransformer` load in a fresh process | 9.266 s | Model is cached locally; it is loaded once per process, then warm access was 0.000 s. |
| Cold initial pool acquisition during the matrix | 4.609 s | First network/pool establishment is material. |
| `python app.py` still initializing after | 25.298 s | The temporary process was deliberately stopped after 25 s; startup had not reached the Flask-serving log line. It had performed schema verification and showed 7.158 s acquire, 1.191 s initial query, 1.161 s `ALTER`, and 1.672 s index DDL timings. Thus full cold startup is **more than 25.298 s** in this environment, not an exact completion time. |
| Warm SentenceTransformer singleton access | 0.000 s | No evidence that model initialization repeats per request in one process. |

The terminal's `Loading weights: 103/103` output is consistent with the intentional one-time startup warmup. It is not the source of the 49 s warm dashboard request.

## Login timing

| Step | Status | Time |
| --- | ---: | ---: |
| `GET /login` | 200 | 0.064 s |
| `POST /api/login` with intentionally invalid credentials | 400 | 0.006 s |
| Authenticated `GET /dashboard` navigation | 200 | 49.361 s |

No production password was read, guessed, or used. The successful post-login page was measured using Flask's authenticated-session test strategy with an existing opaque student ID, which is the existing test-suite pattern. A successful credential-based `POST /api/login` therefore remains a deliberate measurement gap; the instrumentation will time it safely when an authorized real login is performed.

## Route timing matrix

All listed module routes completed with status 200. Values are server-side test-client timings; they exclude browser CSS/image download, layout, and paint time.

| Area | Endpoint | Time | DB query count / DB time when logged |
| --- | --- | ---: | --- |
| Public | `/` | 0.025 s | — |
| Public | `/login` | 0.004 s | — |
| Public | `/register` | 0.024 s | — |
| Student | `/dashboard` | **49.361 s** | 10 / 7.379 s |
| Student | `/jobs` | 5.800 s | 2 / 5.236 s |
| Student | `/job-match` | 4.230 s | 2 / 2.919 s |
| Student | `/resume` | 5.901 s | 4 / 3.769 s |
| Student | `/resume-ai` | 1.284 s | 1 / 0.843 s |
| Student | `/resume-builder` | 4.213 s | 3 / 2.621 s |
| Student | `/skill-gap` | 2.747 s | 2 / 1.727 s |
| Student | `/courses` | 2.984 s | 2 / 1.761 s |
| Student | `/saved-jobs` | 1.429 s | 1 / 0.908 s |
| Student | `/applications` | 4.592 s | 4 / 3.010 s |
| Student | `/notifications` | 0.013 s | — |
| Student | `/profile` | 5.605 s | 4 / 3.440 s |
| Student | `/settings` | 1.315 s | 1 / 0.748 s |
| Student API | `/api/jobs?page=1&page_size=20` | 4.158 s | 3 / 2.574 s |
| Student API | `/api/notifications/unread-count` | 1.564 s | 1 / 1.084 s |
| Student API | `/api/job-match` | 10.953 s | 6 / 7.327 s |
| Student API | `/api/skill-gap` | 6.051 s | 3 / 4.074 s |
| Student API | `/api/courses` | 4.448 s | 3 / 2.834 s |
| Recruiter | `/recruiter/dashboard` | 8.002 s | 8 / 5.613 s |
| Recruiter | `/recruiter/manage-jobs` | 4.354 s | 3 / 3.051 s |
| Recruiter | `/recruiter/applicants` | 8.166 s | 3 / 2.508 s |
| Recruiter | `/recruiter/company-profile` | 8.917 s | 9 / 6.375 s |
| Recruiter | `/recruiter/post-job` | 2.988 s | 2 / 2.180 s |
| Admin | `/admin/dashboard` | 13.991 s | 9 / 6.561 s |
| Admin | `/admin/students` | 1.875 s | 1 / 1.211 s |
| Admin | `/admin/recruiters` | 2.588 s | 1 / 1.559 s |
| Admin | `/admin/jobs` | 1.627 s | 1 / 0.919 s |
| Admin | `/admin/company-registrations` | 4.050 s | 2 / 2.320 s |
| Admin | `/admin/system` | 10.352 s | 8 / 6.601 s |

### Slowest ten

1. `/dashboard` — 49.361 s
2. `/admin/dashboard` — 13.991 s
3. `/api/job-match` — 10.953 s
4. `/admin/system` — 10.352 s
5. `/recruiter/company-profile` — 8.917 s
6. `/recruiter/applicants` — 8.166 s
7. `/recruiter/dashboard` — 8.002 s
8. `/api/skill-gap` — 6.051 s
9. `/resume` — 5.901 s
10. `/jobs` — 5.800 s

## Dashboard decomposition

| Stage | Measured time |
| --- | ---: |
| Student lookup | 1.070 s |
| Resume metadata lookup | 1.238 s |
| Resume analysis lookup | 1.470 s |
| Dashboard metrics | 2.673 s |
| Active-jobs lookup | 1.336 s |
| Canonical Job Match calculation | **41.040 s** |
| Template rendering | <1.000 s (not emitted as slow) |
| Total | 49.361 s |

The dashboard invokes `get_dashboard_job_matches()`, which calls the canonical Job Match engine after reading saved/applied job IDs. For every active job it performs `calculate_hybrid_job_match()`, including a semantic comparison. The model is already warm, so the 41.040 s is per-job embedding/similarity work plus its supporting reads, not model loading. This is the direct explanation for the normal dashboard taking nearly a minute.

## Database and pool analysis

### Direct probes

| Probe | Duration |
| --- | ---: |
| Connection acquisition probe after pool initialization | 0.000 s |
| `SELECT 1` | 2.594 s |
| Student lookup | 1.954 s |
| Resume lookup | 2.034 s |
| Dashboard aggregates | 3.941 s |
| Jobs query | 1.663 s |
| Applications query | 4.074 s |
| Notifications query | 1.766 s |

The direct psycopg control further separated server/network query latency from application helper overhead:

- Default transaction mode `SELECT 1` (five calls): 0.964, 0.810, 1.160, 0.397, 0.507 s.
- Autocommit `SELECT 1` (five calls): 0.384, 0.365, 0.352, 0.712, 0.423 s.

This proves the database path is slow before dashboard/application business logic. Autocommit lowers the observed trivial-read range, but this report does **not** change transaction behavior: write helpers depend on explicit commits and must be reviewed separately.

### Pool state

The configured pool is `min_size=2`, `max_size=10`, `max_idle=300`, with no explicit acquire timeout. End-of-run stats:

```text
requests_num=90, requests_queued=1, connections_num=3,
requests_wait_ms=4609, pool_min=2, pool_max=10,
pool_size=3, pool_available=3, requests_waiting=0
```

No connection remained checked out at the end. The single queued request occurred during initial establishment; it does not establish pool exhaustion as the cause of warm route slowness.

### `INTRANS` rollbacks

The code calls `conn.close()` after reads. For PostgreSQL this returns the connection to psycopg-pool. Because psycopg starts an implicit transaction on the first `SELECT`, the connection is `INTRANS`; the pool rolls it back to make it safe for the next user. The messages therefore correspond to nearly every read helper and are expected with the current design. They should not be suppressed blindly.

They are still relevant because this application commonly does one short query per acquired connection. The pool reset is an extra remote interaction and rows such as `/dashboard` and `/admin/dashboard` make 8–10 sequential queries. The diagnostic did not find a connection leak or a database connection held during Supabase/ML work in the measured dashboard path: helpers close each connection before the later work begins.

## Supabase Storage

No normal student dashboard Storage request was observed. Applicant/admin pages did issue resume existence checks:

| Operation | HTTP status | Time |
| --- | ---: | ---: |
| `HEAD` private resume object | 200 | 1.597 s |
| `HEAD` private resume object | 200 | 1.290 s |
| `HEAD` private resume object | 200 | 1.389 s |
| `HEAD` private resume object | 200 | 1.389 s |
| `HEAD` private resume object | 200 | 2.025 s |
| `HEAD` private resume object | 200 | 1.248 s |

`/recruiter/applicants` took 8.166 s with 2.508 s database time; the three sequential `HEAD` requests account for most of the remaining time. `/admin/dashboard` similarly incurred three `HEAD`s. This is an N+1 external-network pattern, not a dashboard behavior.

## ML / Resume AI analysis

- `all-MiniLM-L6-v2` is protected by a process-wide lock and singleton in `resume_intelligence.py`.
- Cold load: 9.266 s; warm singleton access: 0.000 s.
- No dashboard initialization of a fresh model was observed.
- `/resume-ai` page only renders shell HTML (1.284 s); its JavaScript performs a single `/api/resume-ai/analysis` fetch after DOM ready. That endpoint was not included in the authenticated API matrix and should be timed in a follow-up if its UI is reported slow.
- The expensive ML use is dashboard and `/api/job-match` semantic evaluation, not Resume AI model setup.

## Front-end request analysis

There is no polling, `setInterval`, XMLHttpRequest, infinite retry, or duplicate-load loop in the inspected student scripts.

- Login: one `POST /api/login`, then a deliberate 900 ms client redirect delay.
- Dashboard: no dashboard-data fetch. It does make one `/api/notifications/unread-count` request after DOM ready if a badge exists.
- Jobs: one paginated `/api/jobs` fetch on load/filters.
- Job Match: one `/api/job-match` fetch on load; this independently measured 10.953 s.
- Skill Gap/Courses/Resume AI: each makes one analysis API fetch on load.
- Notification badge: one unread-count fetch on DOM ready, not repeated polling.

Browser loading cannot explain the 49.361 s dashboard HTML response. It can add the one badge request, but that was measured separately at 1.564 s rather than blocking the HTML route.

## 500 error analysis

| Endpoint | Status | Time | Exception | Root cause |
| --- | ---: | ---: | --- | --- |
| All matrix routes | no 500 | see timing matrix | none captured | No 500 reproduced in this run. |

The reported production/browser 500 is not dismissed. It simply was not reproduced under the valid authenticated test-client sessions. With diagnostics enabled, a recurrence emits `[PERF][500]` with the endpoint, exception type/message, and original traceback to the development log. The captured log contains no such entry.

## N+1 findings

- **Confirmed external N+1:** recruiter applicants and admin dashboard call private Storage `HEAD` once per shown resume (three in this dataset). This added approximately 3.9–4.7 s before other processing.
- **Sequential DB fan-out:** dashboard makes 10 queries; recruiter/company and admin pages make 8–9. This is not necessarily a classic loop-N+1 for every route, but at current remote per-query latency it has the same user-visible effect.
- **Job Match compute fan-out:** dashboard processes each active job sequentially. This is the main 41.040 s stage and must be treated as bounded batch work, not normal-page work.

## Ranked root causes and recommended fixes (not applied)

1. **Dashboard Job Match is 41.040 s.** Move ranking out of normal dashboard rendering; use a small cached/precomputed top-match snapshot or an async/on-demand fetch, retain the canonical engine, and measure cold/warm before/after. Relevant files: `app.py`, `resume_intelligence.py`, `job_matching.py`, potentially `database.py`. Risk: medium; cache invalidation must follow resume/job/save/application changes.
2. **Remote PostgreSQL latency is 0.35–1.16 s even for direct `SELECT 1`, and 7.379 s of dashboard time.** Review Supabase region/network route, connection endpoint (direct vs pooler appropriate to deployment), and database query plans/indexes with an authorized database-console session. Consolidate route reads only after verifying semantic equivalence. Relevant files: `database.py`, route helpers. Risk: medium.
3. **Eight-to-ten sequential DB helper calls make staff dashboards 8–14 s.** Combine independent dashboard aggregates where possible, then rerun this matrix. Relevant files: `database.py`, `app.py`. Risk: medium.
4. **Sequential Storage existence checks add 3.9–4.7 s.** Do not make a remote `HEAD` per row during list rendering when metadata already identifies the active private object; batch/concurrently verify only where authorization requires it. Relevant files: `app.py`, `resume_storage.py`, recruiter/admin data helpers. Risk: high: preserve private-storage and ownership guarantees.
5. **Read connections return in an implicit transaction.** Evaluate a read-only/autocommit connection path or explicit read transaction cleanup only after a focused compatibility test for every write helper. Do not remove rollbacks or set global autocommit blindly. Relevant files: `database.py`, PostgreSQL integration tests. Risk: high.

## Risk assessment and scope limits

At the time of this initial diagnostic, no performance fix had been applied, and no security hardening, storage privacy, PostgreSQL/Supabase use, resume handling, Job Match, Skill Gap, Courses, recruiter, or admin feature was removed or changed. The later Phase 1 and Phase 2 sections document the focused optimizations subsequently applied.

The test-client matrix measures server execution and valid session authorization, not a browser waterfall or actual credential submission. A real authorized browser session with browser network tooling is the next step if the reported 500 only occurs there. Run it with `PERFORMANCE_DIAGNOSTICS=1`; the endpoint traceback and timing will be captured without exposing private values.

## Phase 1 optimization results (2026-09-25)

### Changes applied

- The normal dashboard no longer invokes the canonical Job Match engine. Its Top Matches panel now explicitly directs a student with an active resume to the existing Job Match module; it renders no cached, inferred, or fabricated match percentage.
- `/api/job-match` and `/job-match` retain the canonical engine and scoring formula. The API reuses the resume metadata it already fetched instead of reading it twice.
- The dashboard asks for only the five active jobs it renders as latest opportunities.
- Recruiter applicants and the admin dashboard now use current-upload metadata to decide whether to show a resume action. They no longer send a private Storage `HEAD` per list row. The authorized resume view/download route still checks the current private object immediately before reading it.
- No pool, transaction, model, matching-algorithm, storage-privacy, authorization, or ownership behavior was changed.

### Verification

- Full suite: **288 passed, 5 skipped, 0 failed** (`python -m pytest -q`).
- Focused Job Match, storage, recruiter/admin authorization, dashboard workflow, and hardening group: **59 passed, 1 skipped**.
- The added focused tests confirm that dashboard rendering does not call the canonical matching function and that recruiter list rendering does not call the Storage-existence helper.

### Post-change read-only diagnostic comparison

The before/after matrix uses separate runs against the same configured deployment, so database/network variation remains visible. Values below are measured server-side times.

| Endpoint / measure | Before | After | Result |
| --- | ---: | ---: | --- |
| `/dashboard` total | 49.361 s | **7.864 s** | 84.1% lower |
| Dashboard canonical Job Match stage | 41.040 s | **not invoked** | removed from critical path |
| `/dashboard` DB queries | 10 | **8** | two matching-support reads removed |
| `/dashboard` aggregate DB time | 7.379 s | **5.370 s** | lower; remote DB remains dominant |
| `/api/job-match` | 10.953 s | 17.892 s | still canonical; this run was the process's first semantic-match request, so it included model warm-up and network variance |
| `/jobs` | 5.800 s | 1.561 s | observed improvement; no Jobs behavior change in this phase |
| `/resume` | 5.901 s | 4.818 s | observed improvement; no Resume behavior change in this phase |
| `/admin/dashboard` | 13.991 s | **7.157 s** | private Storage list `HEAD`s removed |
| `/recruiter/applicants` | 8.166 s | **3.459 s** | private Storage list `HEAD`s removed |

Dashboard stages after the change were: student lookup 1.190 s, resume metadata 1.108 s, resume analysis 1.499 s, metrics 2.739 s, active-jobs lookup 1.094 s, and template rendering below the 1 s diagnostic threshold. The post-change request recorded 8 database queries and 5.370 s aggregate query time.

The remaining primary bottlenecks are remote PostgreSQL/Supabase latency (the new direct `SELECT 1` was 1.117 s) and the intentional canonical semantic work in `/api/job-match` (17.892 s in this cold-first-match run). No 500 response was observed in the post-change diagnostic.

## Phase 2 canonical Job Match investigation (2026-09-25)

### Safe changes applied

- Added opt-in, aggregate-only `/api/job-match` stage telemetry. It records no values from resumes, sessions, credentials, or SQL parameters. It emits request/session setup, student lookup (zero: this endpoint correctly needs only the session ID), resume metadata, resume analysis, active jobs, interaction membership state, model acquisition, resume/job embedding, semantic similarity, deterministic matching, ranking, serialization, job count, embedding counts, model-cold status, and existing DB aggregates.
- Kept the canonical matching formula intact. The resume embedding was already correctly computed once per request and remains so. The one loaded singleton model is now passed through the canonical request so per-job semantic work does not repeatedly acquire it.
- Combined the current student's saved-job and applied-job membership reads into one student-scoped PostgreSQL/SQLite-compatible `UNION ALL` query. This changes API DB query count from 5 to **4**, without changing saved/applied annotations.
- Did **not** introduce batch job encoding. The configured deployment has one active job; batch output was identical (maximum embedding delta 0.0) but its measured performance was within noise and once slower. Batching is not justified at this dataset size.
- No global cache, autocommit change, transaction-cleanup change, score change, authorization change, ownership change, dashboard behavior change, or Storage change was made.

### Canonical Job Match decomposition

Fresh-process `/api/job-match` measurements with one active job:

| Stage / measurement | Cold request | Warm requests |
| --- | ---: | ---: |
| Total | 13.305 s | 5.021, 4.792, 4.788 s (avg **4.867 s**) |
| PostgreSQL queries / aggregate DB time | 4 / 3.127 s | 4 / 3.262, 3.060, 3.089 s |
| Model acquisition | 8.538 s (cold) | 0.000 s |
| Resume embedding | 0.052 s | 0.041–0.073 s |
| Job embedding | 0.025 s | 0.023–0.035 s |
| Semantic calculation | 0.025 s | 0.023–0.035 s |
| Deterministic calculation | 0.010 s | 0.003–0.006 s |
| Ranking / response serialization | <0.001 s | <0.001 s |
| Jobs evaluated / resume embeddings / job embeddings | 1 / 1 / 1 | 1 / 1 / 1 |

The full post-change route diagnostic independently recorded `/api/job-match` at 12.564 s in a fresh process: model acquisition 8.135 s, four DB queries totaling 2.872 s, one resume embedding (0.052 s), one job embedding/semantic calculation (0.018 s), and one deterministic calculation (0.010 s). This confirms that cold model load and remote database work, rather than canonical scoring itself, account for nearly all observed latency.

### Job embedding benchmark

With the same single active-job set and warm model, sequential encoding was 0.033 s and batch encoding was 0.044 s; maximum per-element embedding delta was 0.0. An earlier fresh-process sample was 0.048 s sequential and 0.024 s batch, also with delta 0.0. The direction varies at this tiny size, so batch encoding was left unimplemented.

### PostgreSQL findings

- The configured endpoint is a Supabase pooler endpoint. The application pool remained healthy (2–10 configured connections; final diagnostic: 3 available, 0 waiting).
- Direct `SELECT 1` was 1.048 s in the final matrix. The query plan for the active-jobs selection is inexpensive on the current one-row dataset (sequential scan plus primary-key recruiter lookup); the combined membership query uses `idx_saved_jobs_student` and `idx_applications_student_job`.
- Read transactions still return as `INTRANS` and are reset by psycopg-pool. This was left unchanged: rollback cleanup and write transaction behavior remain correct. Pool return/reset can itself add a remote round trip (one 1.518 s return was observed), so endpoint/region/network placement remains the primary unresolved systems-level bottleneck.

### Final route matrix

| Endpoint | Phase 1 after | Phase 2 final diagnostic |
| --- | ---: | ---: |
| `/dashboard` | 7.864 s | **6.484 s** |
| `/api/job-match` | 17.892 s cold-first-match | **12.564 s** cold-model matrix run |
| `/jobs` | 1.561 s | 1.452 s |
| `/resume` | 4.818 s | 4.287 s |
| `/recruiter/applicants` | 3.459 s | 3.241 s |
| `/admin/dashboard` | 7.157 s | 7.609 s |

The variation in staff-page and cold-request values is consistent with the independently measured remote DB/network latency. No 500 response occurred.

### Phase 2 verification

- Focused Job Match, matching-engine, Phase 1 dashboard, resume workflow/storage, and hardening tests: **75 passed, 0 failed**.
- Full suite: **288 passed, 5 skipped, 0 failed**.
- Existing Job Match tests continue to verify canonical weights, semantic behavior, missing skills, Java/JavaScript and SQL/MySQL/PostgreSQL distinctions, experience/education handling, active-resume replacement, and authorization behavior.

## Final presentation-ready validation (2026-09-25)

### Final architecture status

CareerCompass remains a Flask application using PostgreSQL/Supabase through a psycopg connection pool (2–10 connections) and private Supabase Storage for PDFs. Resume AI and the canonical hybrid Job Match engine remain local and unchanged in behavior. The dashboard intentionally does not calculate Job Match; it links the user to the dedicated Job Match module. CSRF, secure session settings, authorization/ownership checks, private-object verification on resume delivery, PDF validation, and environment-based secrets remain in place.

### Final performance comparison

All values are server-side, read-only diagnostic measurements. Route values vary with the remote database path; the final sweep had no 500 response.

| Endpoint | Original baseline | Phase 1 | Phase 2 | Final sweep |
| --- | ---: | ---: | ---: | ---: |
| `/dashboard` | 49.361 s | 7.864 s | 6.484 s | **6.542 s** |
| `/api/job-match` | 10.953 s | 17.892 s cold | 12.564 s cold | **12.429 s cold** |
| `/jobs` | 5.800 s | 1.561 s | 1.452 s | **1.420 s** |
| `/resume` | 5.901 s | 4.818 s | 4.287 s | **4.307 s** |
| `/applications` | 4.592 s | 3.703 s | 3.601 s | **3.736 s** |
| `/profile` | 5.605 s | 4.531 s | 4.461 s | **4.360 s** |
| `/recruiter/dashboard` | 8.002 s | 6.784 s | 8.394 s | **6.379 s** |
| `/recruiter/applicants` | 8.166 s | 3.459 s | 3.241 s | **3.193 s** |
| `/admin/dashboard` | 13.991 s | 7.157 s | 7.609 s | **6.740 s** |
| `/admin/system` | 10.352 s | 6.154 s | 5.893 s | **5.549 s** |

Final dashboard DB work was 8 queries / 4.610 s, and the canonical Job Match stage was **not invoked**. Final cold Job Match was 12.425 s: 8.119 s model acquisition, 2.791 s across four DB queries, 0.041 s resume embedding, 0.020 s job embedding, 0.021 s semantic calculation, 0.008 s deterministic calculation, and one job evaluated. The controlled Phase 2 warm-request average remains 4.867 s.

### Final database and pool finding

No additional production code optimization was applied in this final pass because repeated evidence attributes the remaining delay to the Supabase pooler/network path rather than a query-plan problem:

| Read-only probe (8 samples) | Min | Median | Average | Max |
| --- | ---: | ---: | ---: | ---: |
| Pooled connection acquisition | 0.000 s | 0.000 s | 0.284 s | 2.272 s |
| `SELECT 1` execution path | 0.679 s | 0.684 s | 0.700 s | 0.742 s |
| Return/reset to pool | 0.333 s | 0.345 s | 0.345 s | 0.358 s |

The configured endpoint is the Supabase pooler on port 5432. The pool ended healthy (3 available connections, 0 waiting). `EXPLAIN (ANALYZE, BUFFERS)` for the active-jobs query reported 1.208 ms planning and 0.160 ms execution, versus roughly 0.7 s observed transport time for trivial `SELECT 1`. Existing indexes also support the combined saved/applied interaction query. Changing autocommit, removing reset/rollback, adding speculative indexes, or changing infrastructure automatically would not be safe or evidence-based.

### Final validation and preserved features

- Full test suite: **288 passed, 5 skipped, 0 failed**.
- Read-only final route sweep: all listed public, student, recruiter, and admin routes returned expected success statuses; no unexpected 500 occurred. Protected-route and authorization coverage remains in the regression suite.
- Preserved: Resume upload/replacement/deletion, Resume AI, Resume Builder, Job Match, Skill Gap, Courses, Jobs, Saved Jobs, Applications, Notifications, Recruiter, Admin, company verification, private Storage, CSRF, session hardening, authorization, ownership, and PDF validation.

### Final limitation

The remaining measured limitation is external request latency to the configured Supabase pooler, plus the intentional one-time SentenceTransformer cold load. Canonical scoring itself is not the bottleneck in the one-active-job diagnostic dataset. The application is left stable; no further redesign, caching, model replacement, database rewrite, or infrastructure change is proposed.
