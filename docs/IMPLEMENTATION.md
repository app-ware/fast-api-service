# iCare writing assistant implementation handover

**Release decision — hold.** The expansion has 24 enabled field policies with source integrations and a locked certificate-template binding. Each center must opt in. Real-world permission, privacy, capacity and language qualification are pending. Nothing has been deployed, pushed or merged.

Read [the individual ledger](PLACEMENTS.md) and [the file and script study guide](STUDY.md). This handover distinguishes implementation evidence from deployment evidence.

## WP0 • Repository preparation

All new work is in isolated local worktrees under `C:\ICare\fast-api-service\.worktrees` on branch `feat/ai-writing-system-wide` in three separate repositories.

| Directory | Initial baseline | Refreshed baseline | Feature replay before expansion |
|---|---|---|---|
| web | 22e26020 | 501ea5b7 | 660e88fd → 812313dd → d241586d |
| nursery | b10339f7 | b39a5c82 | 3f43c220 → 763f87b5 |
| ai | e9764e9f | e9764e9f | Remote default. No develop branch existed |

The original Angular commits were e0b05807, 8c7f82cf and 29fb35b6. The Nursery commits were e69f5942 and 6378ee00. Each was replayed in order. The initial Angular integration combined the report dialog, its specs and translation catalogs. The second refresh retained the password-management translations. A local pre-refresh branch retains the checkpoint in each TypeScript repository. Detached baseline checkouts were used to reproduce failures.

The original Nursery swagger.json modification and untracked .claude/settings.json were preserved. The original FastAPI HTML and PDF study guides were also preserved.

Baseline findings included a local SWC cache permission failure, nullable sleep compilation, missing authentication stubs and old test expectations that submitted untouched report text. The compiler tests now omit unrecorded sleep. The report tests exercise the existing touched-state handlers. The original Angular target had 51 passing tests. The integrated baseline had 85. The original Nest target passed 213 tests, the original FastAPI suite passed 136, and the original cross-service suite passed 11.

## Work package results

| Package | Implemented and locally exercised | Remaining qualification |
|---|---|---|
| WP1 • Provider | Configurable OpenRouter adapter, one approved endpoint, no redirects or automatic fallback, deadline, cached outage suppression, cost gates | No provider, account, license, actual pricing, retention or endpoint reviewed live |
| WP2 • Contract | Versioned JSON, checked-in projections, deterministic generator, local source comparison and cross-repository workflow | Dispatch against the exact proposed commits using authorized read credentials |
| WP3 • Authorization | Existing guards plus exact page resolution, server-side scope rules and ownership checks. Event edits check the center date. Bulk requests require every item. | SQL and account behavior require an isolated integration environment. Certificate check unavailable |
| WP4 • Privacy | Strict vocabulary, synthetic masking, residual screening, protected local restoration and metadata-only operational data | Unstructured text can contain names or identifying details that detectors miss. Do not enable without independent privacy sign-off |
| WP5 • Shared controls | Original inline assistant, projected adapters, conditional actions, stale-source comparison and undo | Browser tests for the additional forms, accessibility and rich-editor variants remain |
| WP6 • Rollout | Two existing integrations and 22 new eligible placements. The 23rd new field is wired with a null scope and locked adapter | No certificate execution. All 25 remain in the ledger |
| WP7 • Complete | Four generation routes. Daily neutral wording needs no external provider. Draft markers use single brackets. | Native-language and product review of the neutral wording, event and album drafts |
| WP8 • Writing quality | Field purposes, preserved Daily Report instructions and multilingual synthetic fixtures | Live model compatibility and human review of English, Arabic and French for all actions |
| WP9 • Reliability | Process-local quotas, circuit recovery, telemetry and synthetic load checks | No distributed limiter or cross-process atomic feedback. Redis and topology qualification required. Dashboards and alerts require operational integration |
| WP10 • Regression | See the evidence below | Outstanding failures and unexecuted tests remain open |
| WP11 • Documentation | This handover, placement ledger and source guide | Update evidence after external qualification |

## Request and scope contract

The existing configuration, assist and feedback routes are preserved. Assist accepts one of the registered actions and requires an empty selectedFactRefs array. Complete is draft. No additional generate flag is needed. Keep the report's studentId, classId, date and optional reportId tuple. Other forms use a closed create/edit scope. Existing records require recordId, media uses item identifiers and media types, and uploads require an accessible album. Scope is validated in Nursery and never included in model messages.

Event title and date must exist locally. Location and deadline are optional for Complete. The form's save requirements still apply. Optional presence flags are omitted when unavailable. Only true is accepted. Album notification requires a name and the enabled push toggle. Local substitution tokens are [EVENT_TITLE], [EVENT_DATE], [EVENT_LOCATION], [EVENT_DEADLINE] and [ALBUM_NAME]. The model never receives their raw values for Complete. Double brackets are invalid. Existing [CHILD] and indexed identity placeholders retain their original syntax.

No-context Notes and no-detail Observation continue through authenticated Nursery and FastAPI without provider admission. A contextual Observation never degrades to an empty neutral observation. The assistant cannot authorize saving or publishing.

## Configuration and launch gates

1. **NestJS** requires AI_SERVICE_URL, AI_SERVICE_API_KEY and the existing AI_ASSIST_ENABLED_CENTERS allowlist. An empty list disables enrollment. AI_ASSIST_DISABLED_FIELDS is a comma-separated denylist. Certificates are locked independently of this setting. Preserve the 30-second Nest timeout.
2. **Admission** requires AI_ASSIST_ADMISSION_MODE set to verified-single-process only after the actual topology has been verified, plus positive integer AI_ASSIST_USER_RPM, AI_ASSIST_CENTER_RPM and AI_ASSIST_CONCURRENCY values. Determine quotas from the verified account. Unknown modes fail closed for provider-bound calls. The existing HTTP throttling remains. Local counters reset on process restart. Neither they nor the per-request feedback lock coordinate multiple instances.
3. **FastAPI** requires AI_INTERNAL_API_KEY matching the dedicated internal credential. AI_PROVIDER_API_KEY stays in the FastAPI secret store. Use the exact OpenRouter HTTPS destination and approved model ID. Leave AI_PROVIDER_FALLBACK_MODELS empty. Any configured fallback is rejected until its routing equivalence can be proved. Keep AI_PROVIDER_OPENROUTER_PRIVACY enabled. Reasoning effort is optional and must match the approval. The provider timeout is 20 seconds, the overall deadline 25 seconds.
4. **AI_ROUTE_APPROVAL** is an expiring JSON object supplied by an operator. It contains model, endpoint, optional reasoning, expires_at in Unix seconds, license_review, pricing_review, compatibility_review and privacy_review evidence references, free_open_source, strict_zdr and single_process_verified confirmations, and positive rpm, daily and concurrent quotas. It must match the configured model. These are operator attestations, not automated live audits. Never promote the synthetic test fixture. Restart the service after approved configuration changes. No paid execution path was enabled.
5. **Privacy** requires independent verification of OpenRouter's organization and account settings including ZDR only for all groups, denied collection, disabled optional content logging and training, endpoint restrictions and review of the documented legal and safety exceptions. See [ZDR](https://openrouter.ai/docs/guides/features/zdr), [collection](https://openrouter.ai/docs/guides/privacy/data-collection) and [routing](https://openrouter.ai/docs/guides/routing/provider-selection). A zero maximum price for prompt, completion and request is sent. Unexpected or unknown cost blocks further use of that provider instance. Configuration cannot establish a contractual guarantee.
6. **Redis** is present in the existing Compose definitions as Redis 7. The deployment starts it and the API depends on its health. The global cache can fall back to process memory. The local Redis connection was refused. Docker and a usable WSL installation were unavailable. No additional service was installed. Verify the deployed pool, namespace, database, ACLs, atomic operations, expiration, eviction, replica counts and outage behavior before implementing or enabling distributed admission. Hold multi-process rollout until tested. The code never silently switches to local counters on Redis failure.
7. **Certificates** need a documented authenticated server-to-server ownership and editability API. Reject missing, foreign, read-only and timeout cases. The client ID is insufficient. Require tests for cross-center access and restore the UI capability only after review.
8. **Monitoring** uses the existing Prometheus registry for icare_ai_active, icare_ai_duration_seconds and icare_ai_feedback_total. FastAPI emits allowlisted latency, token counts and decimal cost metadata with null for unknown values. Build operator views for throughput, p95, availability, failed validation, blocked requests, feedback and token and spend totals. Reconcile costs against provider usage including billed failures. Never aggregate missing costs as confirmed zero or log request contents. Only the original Daily Report save path currently reports acceptance after successful persistence. New adapter forms preserve undo and edit feedback. Acceptance reporting for successful saves on those forms remains incomplete.

## Verification commands

Run the following from the corresponding worktree. The examples assume installed lockfile dependencies, Python 3.12 and the existing local Python environment. The synthetic tests need no production credentials.

### Angular

```powershell
$env:NG_BUILD_MAX_WORKERS='2'
$env:VITEST_MAX_WORKERS='2'
node node_modules/@angular/cli/bin/ng.js test --watch=false --include="**/ai-writing-assistant/*.spec.ts" --include="**/student-report-modal.component.spec.ts"
node node_modules/@angular/cli/bin/ng.js test --watch=false
node node_modules/@angular/cli/bin/ng.js build --configuration=development
node --test scripts/i18n/ai-assistant-translations.test.mjs scripts/i18n/localized-dev-config.test.mjs scripts/i18n/serve-localized.test.mjs
```

### NurseryServices-Web

```powershell
node node_modules/jest/bin/jest.js --runInBand --testPathPatterns="modules/ai/" --testPathIgnorePatterns="ai.contract.e2e.spec.ts"
node node_modules/jest/bin/jest.js --runInBand --workerIdleMemoryLimit=750MB
node node_modules/typescript/bin/tsc --noEmit --pretty false -p tsconfig.build.json
```

The runner emitted a Starlette warning about future TestClient httpx support and a Node experimental localStorage warning. Neither prevented the synthetic tests.

The Jest contract is deliberately skipped without AI_E2E_URL, AI_E2E_KEY and AI_E2E_PROVIDER_LOG. Run the Python contract runner separately. It sets these only for a loopback test process.

### FastAPI

```powershell
python -m pytest -q
python -m ruff check
python -m ruff format --check
python -m mypy app
python scripts/sync_fields.py --web ../web --nursery ../nursery
python -m scripts.contract --nursery ../nursery
python -m scripts.benchmark
```

For intentional contract updates only, use the same synchronization command with --write. Verify again without --write. The AI service maintainer owns the canonical manifest. Security reviewers, form owners and both consumer teams review changes. Bump major for breaking changes, minor for compatible enrollment and patch for compatible corrections. Pin candidate commit IDs alongside the generated digest during release verification.

## Verification evidence

The local Angular tip is 9fe4d285 and the Nursery tip is 3db4913b. The FastAPI version is the commit containing this handover.

The first integrated Angular full run passed 2,601 tests and failed nine. A detached Angular develop comparison at 22e26020 reproduced five failures in 51 selected tests across media approval state, the form checkbox and both notification cards. The JWT strategy failure also reproduced on detached Nursery develop b10339f7. The corresponding files were unchanged between the two develop baselines. A previous AI cancellation test was timing dependent. The revised test waits for an actual loopback request before disconnecting.

| Check | Result and limits |
|---|---|
| Angular on refreshed develop | The first full run passed 2,605 and failed 14 of 2,619. Five report failures involved timeouts. Video tag clearing and three trip-copy cases also failed. All eight focused suites passed when run separately, including all 180 tests covering those four areas and the assistant. |
| Angular expanded toolbar matrix | Final full run with two workers passed 2,638 of 2,642 in 290 passing suites. All 23 new visibility cases passed. The two notification cards and checkbox still failed. The fourth failure was a missing View results toast action in media-list.select-all-matching.spec.ts. The media list source was unchanged from develop, but this failure was not independently reproduced there. Its cause remains open. |
| Build and browser | The development build and three synthetic Daily Report Notes browser cases passed before the second refresh. The browser cases covered toolbar fit and undo at 360, 768 and 1,280 pixels. Seven localization cases passed after the refresh. Tests recompiled Angular on the refreshed checkout. |
| Nursery | 2,728 passed in 220 suites, one JWT assertion failed and 13 contract tests were skipped by design. The JWT test expects no expiry field but receives exp equal to 2. All AI unit and HTTP suites passed in this full run. An earlier targeted run passed 263 tests. The TypeScript build configuration passed its no-emit check. |
| Cross-service | The separately invoked suite passed all 13 cases using NestJS and a loopback FastAPI service. Seven synthetic outbound requests reached the mock HTTP transport and matched all seven reviewed JSON fixtures. The test runner also checked the URL, synthetic authorization header and HTTP method. No live provider calls occurred. |
| FastAPI | 233 tests passed, including cost lockout on malformed success and bounded Retry-After handling. Ruff lint and format passed on 36 Python files. Mypy passed on 17 application files. |
| Manifest | 25 registrations at version 1.0.0 matched across all three local repositories. SHA-256 digest 417482c873bd299238b54721810e5a7fb0fc02f29aa964b5464b444a72c458a5. |
| Synthetic load | 1,000 valid responses from 1,000 synthetic attempts, peak ten in flight, p95 78 ms with a 50 ms simulated provider. This measures only the FastAPI process. |

### Qualification criteria and outstanding work

The benchmark uses provisional engineering thresholds for comparison, pending production approval. At ten simultaneous synthetic requests, require at least 990 valid responses in 1,000, p95 at most eight seconds and exactly 1,000 intercepted attempts. Development spend must be zero. Verify no call for refusal or neutral cases, never exceed configured quotas and allow at most one recovery probe after cooldown. Retry delays are capped at 300 seconds. Unknown cost or a malformed success disables the current route instance until operational review and restart. Measure the complete path separately at approved load before release. No throughput or provider availability guarantee follows from these tests.

* The full browser suite, browser workflows on the new forms, real SQL authorization matrix, SQL-dependent Nest integration suites and remote workflow dispatch remain unexecuted. Use an isolated seeded database for write tests. Verify authorized, read-only, wrong-page, wrong-center, wrong-class and deleted or inaccessible record cases for every applicable row. Test each role and target in bulk operations.
* Independently review provider evidence and permission to run live tests. Use synthetic text only. Record exact requested and served routes, valid responses, timeouts, costs, token counts and quota behavior. Stop on any unexpected charge, unauthorized route, unmasked information or changed protected marker.
* Have language reviewers evaluate each enabled action for English, Arabic and French. Require all approved fixtures to preserve meaning, facts, required markers and formatting with no personal details or invented events. Include right-to-left text, links, punctuation and low-context drafts. No live quality assessment has been made.
* Keep the complete release on hold until the ledger, application regression failures, shared admission, monitoring, save feedback and certificate contract are resolved and production criteria are signed off.

## Release and rollback

Hold the coordinated release. After all verification and separate deployment authorization, deploy compatible FastAPI, Nursery and Angular versions in that order with opt-in disabled. Verify digest agreement, run synthetic smoke tests, then enable approved centers. Disable fields or remove center enrollment on failure. Revert to previously verified compatible revisions if necessary. No live tests, merge, forced push or production deployment are authorized by this handover.
