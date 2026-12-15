# How the writing assistant works

Read this with the three isolated checkouts open. The rows in [the placement ledger](PLACEMENTS.md) link field numbers, scope checks and tests. This inventory covers the expansion relative to the replayed AI feature, including integration fixes. The pre-existing Daily Report machinery remains the starting point.

## 1. Follow one suggestion

Start in the Angular event modal. With a synthetic title, date and no location, focus the empty description. The form holds the actual title and date. Its writing adapter separates four pieces of state.

* The current editable value is empty.
* A local scope describes create or edit and any relevant selected IDs. That part stops at Nursery.
* The generation context contains only `actor="center"`, `hasTitle=true` and `hasDate=true`.
* The local substitution map associates `[EVENT_TITLE]` and `[EVENT_DATE]` with values that remain in Angular.

Complete sends `action="draft"`. Nursery checks the center, edit page, scope and exact vocabulary. FastAPI derives the two required tokens from its own registry. The provider sees a fixed task and token names. A sentence such as “Join [EVENT_TITLE] on [EVENT_DATE].” must pass both services. Angular compares the editor revision, scope, session, value, context and original substitutions again before restoring the local values. Editing the title while the request is running invalidates the result even though the presence flags remain identical.

Now try Notes on a Daily Report. An authorized empty draft reaches FastAPI, which can return its neutral sentence without obtaining an external reservation. A recorded Observation instead uses the approved categories. An outage cannot silently convert those details into an empty report.

For a rewrite, type a synthetic name that is present in the synthetic roster. Nursery substitutes a single-bracket token and retains the identity map in memory. FastAPI sends only the masked text. Nursery validates and restores issued identities before returning the suggestion. Shorten can omit identities. Missing or invented identities during the other rewriting actions are rejected. User input must never be used as a system message.

## 2. Read the Angular changes

All shared paths below start in `src/app/shared/components/ai-writing-assistant` unless indicated otherwise.

| File | Why it exists and how it works | How to test |
|---|---|---|
| `contracts/ai-fields.v1.json` at the repository root | Checked-in projection of the approved field catalog. Review through the canonical manifest. | Run sync_fields without --write. |
| `fields.generated.ts` | Emits exact literal IDs, actions, languages, policies and a SHA-256 digest. | Regenerate once, then run the three-repository comparison. |
| `ai-writing-assistant.models.ts` | Shares generated ID types, preserves the Daily Report tuple and describes optional event and album flags. | Compile the application and test unknown fields and invalid actions at the server boundary. |
| `ai-capabilities.store.ts` | Intersects local enrollment and current page edit rights with server capabilities. Disabled entries cannot be re-enabled by a server response. | Run the capabilities suite, change user, center and read-only session. |
| `ai-writing-assistant.component.ts` | Selects relevant actions, snapshots local data, restores tokens in one pass, verifies limits and rejects stale replies. Uses the original cancellation and undo flow. | Run assistant and adapter specs. Change a local value while a response is pending. |
| `ai-writing-assistant.component.html` | Hides empty toolbars on rewrite-only controls while keeping the existing buttons and keyboard interactions. | Test empty, short and long values. |
| `../ui/form-textarea/field-action-host.ts` | Allows adapters to reject an unsafe write. Existing hosts returning void still work. | Check that an adapter failure leaves the original value intact. |
| `writing-field.component.ts` | Projects the existing control. Reads a signal-backed value and scope, handles focus and user edits, emits the original form setter and snapshots rich text. Inert templates retain approved markup and links locally. Only text runs go to Nursery. Changed run counts and unsupported structures are rejected. | Run the adapter suite and verify link targets, line breaks, undo and the original form validators in a browser. |
| `writing-field.component.spec.ts` | Exercises the toolbar for each new field, presence-only payloads, stale values, local restoration, undo and rich text. | Use the targeted Angular command in the handover. |

### Individual forms

The paths below are relative to the Angular repository. Each TypeScript file binds the listed value and resolves its parent scope at request time. Each corresponding HTML file places the adapter around the existing control. The reminder template is inline. The table identifies the extra scenario for that pair of files. These are reproducible checks, not a claim that every browser scenario has run.

| Placement | Files | Integration check |
|---|---|---|
| 21 | `src/app/features/calendar/components/modals/reminder-form-modal/reminder-form-modal.component.ts` | Test a new reminder and a cross-center reminder ID. |
| 10, 11 | `src/app/features/center-polls/components/poll-form/poll-form.component.ts`<br>`src/app/features/center-polls/components/poll-form/poll-form.component.html` | Reject output beyond 250 characters. Verify neutral questions and untouched answer options. |
| 23 | `src/app/features/certificates/features/templates/components/modals/add-template-modal/add-template-modal.component.ts`<br>`src/app/features/certificates/features/templates/components/modals/add-template-modal/add-template-modal.component.html` | Verify the hard lock and absence of the toolbar, even for an administrator. |
| 19 | `src/app/features/classes/components/class-form/class-form.component.ts`<br>`src/app/features/classes/components/class-form/class-form.component.html` | Check class edit access and the original validation state. |
| 3 | `src/app/features/classes/features/broadcast/components/add-broadcast-modal/add-broadcast-modal.component.ts`<br>`src/app/features/classes/features/broadcast/components/add-broadcast-modal/add-broadcast-modal.component.html` | Change the selected class before the result returns. |
| 4 | `src/app/features/classes/features/homework/components/add-homework-modal/add-homework-modal.component.ts`<br>`src/app/features/classes/features/homework/components/add-homework-modal/add-homework-modal.component.html` | Exercise add, edit and disabled preview. Confirm the existing homework and destination class are both accessible. |
| 1, 2 | `src/app/features/daily-report/features/reports/features/students/components/student-report-modal/student-report-modal.component.ts`<br>`src/app/features/daily-report/features/reports/features/students/components/student-report-modal/student-report-modal.component.spec.ts` | Recheck touched-state updates, conflict protection and unanswered sleep. Verify the original neutral draft and clearing existing notes. |
| 22 | `src/app/features/evaluation-reports/features/settings/components/add-report-modal/add-report-modal.component.ts`<br>`src/app/features/evaluation-reports/features/settings/components/add-report-modal/add-report-modal.component.html` | Use only the generic report definition. Leave individual evaluation comments alone. |
| 22 | `src/app/features/evaluation-reports/features/settings/components/edit-report-modal/edit-report-modal.component.ts`<br>`src/app/features/evaluation-reports/features/settings/components/edit-report-modal/edit-report-modal.component.html` | Use only the generic report definition. Leave individual evaluation comments alone. |
| 5, 6, 7 | `src/app/features/events/components/event-form-modal/event-form-modal.component.ts`<br>`src/app/features/events/components/event-form-modal/event-form-modal.component.html` | Check the one-line title and ensure Complete is absent. Change title, location or date. Check that only applicable tokens are returned. Rewrite without changing the list of requirements. |
| 25 | `src/app/features/human-resource/time-cards/components/work-schedule-form/work-schedule-form.component.ts`<br>`src/app/features/human-resource/time-cards/components/work-schedule-form/work-schedule-form.component.html` | Check deleted schedules and records from another center. |
| 13, 14 | `src/app/features/media/albums/components/album-form/album-form.component.ts`<br>`src/app/features/media/albums/components/album-form/album-form.component.html` | Check album class assignments and the existing album ID. Disable the notification toggle and verify that Complete disappears. |
| 18 | `src/app/features/media/components/bulk-edit-description/bulk-edit-description.component.ts`<br>`src/app/features/media/components/bulk-edit-description/bulk-edit-description.component.html` | Mix accessible and inaccessible items. The entire authorization must fail. |
| 17 | `src/app/features/media/components/media-edit-form/media-edit-form.component.ts`<br>`src/app/features/media/components/media-edit-form/media-edit-form.component.html` | Change the selected media item and reject a stale suggestion. |
| 15 | `src/app/features/media/photo/components/photo-form/photo-form.component.ts`<br>`src/app/features/media/photo/components/photo-form/photo-form.component.html` | Require an accessible album and omit photo data. |
| 16 | `src/app/features/media/video/components/video-form/video-form.component.ts`<br>`src/app/features/media/video/components/video-form/video-form.component.html` | Require an accessible album and omit video data. |
| 8, 9 | `src/app/features/notifications/features/notification/components/send-notification-modal/send-notification-modal.component.ts`<br>`src/app/features/notifications/features/notification/components/send-notification-modal/send-notification-modal.component.html` | Change recipient scope while composing. Never send a notification automatically. Test paragraphs, bold formatting and links. Reject images, unsupported HTML or a change in run count. |
| 20 | `src/app/features/registration/components/class-category-form-modal/class-category-form-modal.component.ts`<br>`src/app/features/registration/components/class-category-form-modal/class-category-form-modal.component.html` | Check category ownership and the original field setter. |
| 24 | `src/app/features/settings/features/center-profile/pages/center-profile/center-profile.component.ts`<br>`src/app/features/settings/features/center-profile/pages/center-profile/center-profile.component.html` | Use the authenticated center and verify the original settings permission. |
| 12 | `src/app/features/shared-links/components/shared-link-form/shared-link-form.component.ts`<br>`src/app/features/shared-links/components/shared-link-form/shared-link-form.component.html` | Ensure the saved URL never enters the description request. |

## 3. Understand the NestJS trust boundary

All paths except the two root files are under `src/modules/ai`. Start with the controller and read the service in call order. The scope checks run before masking or inference.

| File | Why and how | Check |
|---|---|---|
| `.env.example` | Documents the opt-out list and explicit admission settings. No production values are supplied. | Leave them unset and verify external requests are refused. |
| `contracts/ai-fields.v1.json` and `fields.generated.ts` | Pin the reviewed catalog and project the TypeScript registry. | Run the digest check with all three checkouts. |
| `ai.module.ts` | Makes the existing center time-zone service available to policy checks. | Build and exercise an event in the past. |
| `ai.controller.ts` | Requires authenticated center membership and one enrolled page edit right on every endpoint. Keeps the original abort signal. | Run route metadata, cancellation and HTTP tests. |
| `ai-field-registry.ts` | Resolves the specific field policy and allowed action from the generated map. Disabled fields fail explicitly. | Run registry tests including unknown fields. |
| `ai-errors.ts` | Adds a fixed 429 response for local capacity limits. | Exhaust a synthetic quota. |
| `dto/ai-assist.dto.ts` | Accepts the legacy report tuple or a scoped form object. Preserves raw properties for strict policy checks. | Supply an unexpected center ID, a string ID and missing scope. |
| `services/ai-assist.service.ts` | Orchestrates session, exact page, availability, context, record checks, masking, admission, restoration and feedback. Releases reservations on all exits. | Exercise the HTTP and contract suites. Check authorized events with no report permission. |
| `services/ai-scope.service.ts` | Retains the report enrollment and approval checks. Resolves the center clock for event edits and retrieves center names for local masking on other forms. | Use synthetic, scoped records. Simulate failed name lookups. |
| `services/field-scope.ts` | Validates bounded positive IDs, closed scope keys and operation types. Uses server-controlled SQL fragments and bound parameters. Queries accessible classes and albums. The bulk predicate rejects a single denied item. | Inspect against domain write queries. Exercise edit, create and a mixed-ownership batch in an isolated SQL fixture before enabling. |
| `services/ai-availability.service.ts` | Preserves center opt-in and support restrictions, reads disabled IDs and owns process-local admission and metrics. | Test an opted-out center and a disabled field. |
| `services/ai-admission.ts` | Counts per-user and center attempts over one minute and caps concurrent operations. Never silently switches to an in-memory fallback. | Test an unset topology, concurrent reservations and double release. |
| `services/ai-request-registry.service.ts` | Serializes overlapping feedback consumes per request ID in the current process. Verifies page and ownership before removing the existing 24-hour entry. | Race two submissions and try a different user first. Distributed atomic consumption still requires verified infrastructure. |
| `services/ai-metrics.ts` | Registers a gauge, histogram and feedback counter with the existing metrics registry. Labels are bounded. | Scrape a test process with metrics enabled. Confirm no personal labels. |
| `privacy/generation-context.ts` | Rebuilds the context from the policy. Rejects foreign, missing required and invalid values. | Submit false, null, numeric and extra keys. |
| `privacy/text-masker.ts` | Rejects reserved markup and sensitive text, replaces known identities and contacts and screens the residual text. The substitution map is request-local. | Use synthetic English, Arabic and French canaries. Inspect intercepted HTTP data. |
| `privacy/output-validator.ts` | Enforces identity restoration rules and exactly-once generated markers. Rejects malformed, nested and unexpected markers. | Mutate a marker or add an unknown contact. |
| `ai.controller.spec.ts` and `ai-field-registry.spec.ts` | Cover metadata, enabled page lists, all registered IDs and the locked certificate entry. | Run the targeted Jest suite. |
| `ai.http.spec.ts` | Exercises real Nest guards and validation against a synthetic service and DB. Cancellation waits for the upstream request to exist. | Run with Jest in band. |
| `services/ai-assist.service.spec.ts` | Supplies synthetic roles and admission and checks masking and safe error handling. | Run independently with Jest. |
| `services/field-scope.spec.ts` | Parameterizes scope shape and denial checks across the matrix. Also checks quotas. The DB double returns allowed or denied. | Run this file and inspect the corresponding predicates separately. |
| `ai.contract.e2e.spec.ts` | Drives real Nest and FastAPI over loopback. Checks masking, neutral drafts, translation and the two new generation contracts. | Use the contract runner, which supplies the three required environment settings. |
| `doc/README.md` | Identifies the legacy pilot guide and points to the expanded workflow. | Compare it with current configuration before running examples. |

## 4. Understand FastAPI

| File | Why and how | Check |
|---|---|---|
| `contracts/ai-fields.v1.json` | Canonical versioned catalog. Each field specifies stable identity, actions, prompt purpose, editor type, scope, size, context values, required keys and protected tokens. | Run synchronization and reject any unapproved matrix change. |
| `app/fields_generated.py` | Packages the identical catalog and typed field IDs with the Python distribution. | Check the digest and regenerated content. |
| `app/fields.py` | Instantiates model-independent writing profiles. Preserves specialized Daily Report rules. | Run every enabled rewrite pair and compare token ceilings. |
| `app/context.py` | Uses one strict dictionary with a per-field vocabulary, presence requirements and token derivation. | Run the context and expansion suites. |
| `app/schemas.py` | Validates the HTTP envelope, action, language, empty facts, text limits and context combinations. | Try a draft with text and an edit with context. |
| `app/prompts.py` | Builds writing tasks for each profile. Event and album generation uses token names. | Inspect synthetic captured messages. |
| `app/assist.py` | Handles neutral drafts before invoking the model, preserves deadlines, validates field output and emits metadata. | Run neutral and cancellation tests with provider failures. |
| `app/config.py` | Defines expiring route approvals and optional reasoning effort. Deployment configuration owns model choice. | Supply no approval, a mismatched model or an expired review. |
| `app/admission.py` | Keeps a bounded attempt history, active count and failure state. A cooldown suppresses provider calls. Only a single recovery attempt can run. | Advance the synthetic clock in test_admission. |
| `app/provider.py` | Builds a constrained OpenRouter request, checks the response, separates unknown usage from zero and blocks the route on unverifiable cost. | Use the HTTP transport and provider tests. |
| `app/output.py` | Validates completion status, lengths, script, numeric claims and marker multiplicity. A script check alone cannot distinguish French from English. | Supply wrong script, unsupported digits, broken placeholders and incomplete output. |
| `app/logging_config.py` | Extends the metadata allowlist with reported USD cost. | Run the logging tests and check that messages and credentials are absent. |
| `.env.example` | Supplies a blank model and empty fallback list. | Confirm clean configuration cannot contact a provider. |
| `pyproject.toml` | Excludes generated Python from formatting. The synchronization check validates that file separately. | Run Ruff and synchronization together. |
| `tests/conftest.py` | Provides fake clients, synthetic credentials and a default masked sentence consistent with the default mock response. | Run pytest without a network. |
| `tests/test_assist.py` | Runs each enabled rewrite combination and verifies field-dependent budgets. | Run pytest on this file. |
| `tests/test_provider.py` | Checks HTTP routing, error mapping, unapproved fallback denial and mandatory privacy settings. | Run pytest with no provider key. |
| `tests/test_expansion.py` | Adds synthetic expiring review fixtures and draft marker checks. | Test missing, duplicate, injected and malformed markers. |
| `tests/test_admission.py` | Exercises the cached outage, neutral paths, recovery, unknown cost and route mismatch. | Run with the injected synthetic clock. |
| `README.md` | Provides navigation and separates the original pilot notes from the current release instructions. | Start with the handover. |

## 5. Run and understand the scripts

**scripts/sync_fields.py** loads the canonical JSON, validates its placement inventory, calculates a normalized UTF-8 SHA-256, and renders the Python and TypeScript projections. With `--write`, it replaces only the generated outputs and consumer copies. Without it, the script compares the candidate files and checks Angular placement counts and controller page annotations. Run verification again after generation. Textual annotation checks cannot prove that SQL ownership rules are correct.

**.github/workflows/ai-contract.yml** checks out exact candidate commits with read-only access. It verifies supplied SHAs and runs the comparison without writing. It requires a repository read token for the two sibling repositories. The workflow is manually dispatched and was not invoked remotely.

**scripts/contract.py** creates a temporary synthetic HTTP recorder and a loopback-only FastAPI application with the real provider serializer and an injected mock transport. It launches the selected Jest suite with a synthetic key, service URL and temporary log. The runner requires exactly seven intercepted calls and a successful suite. It compares every decoded request body, including full system and user messages, generation settings, token limits and routing rules, with the checked-in synthetic fixture. It removes the test artifacts when done. Run it only with a trusted local Nursery checkout.

**tests/fixtures/openrouter.synthetic.json** stores the seven synthetic request bodies in test order. It covers a rewrite, two translations, a report draft, a rejected expansion and the event and album drafts. It has no authorization headers. When intentionally changing prompts, inspect the difference first. The contract runner can refresh this file with --record-synthetic using only the trusted synthetic test suite. Review each payload for names, identifiers, routing changes and marker leaks before accepting it. Repeat without that flag to prove equality.

**scripts/benchmark.py** drives 100 batches of ten FastAPI requests. Its injected HTTP transport waits 50 ms and returns a fixed synthetic response. The runner computes p95, peak concurrency and success count. It exits unsuccessfully on missed thresholds. This is an application benchmark with no external spend. The complete browser-to-provider latency still requires separate measurement.

**scripts/study_guide.py** reads IMPLEMENTATION.md, PLACEMENTS.md and STUDY.md from the docs directory. It escapes the source and formats the headings, tables, links and commands into one offline HTML document. Run `python scripts/study_guide.py` after editing any of these documents, then open `docs/writing-assistant.html` and check the three navigation links and the 25 placement rows.

## 6. Enroll a future field

Obtain product, domain-owner and privacy review. Confirm the corresponding write controller, record checks, applicable classes, creation rules and real form limits. Update the versioned catalog and release inventory checks deliberately. Add a scoped authorization handler or reuse a verified equivalent. Choose a profile and actions. Declare required markers and strict context only for a field supporting generation. Generate the projections, bind the existing UI, and add denial, privacy, stale-response, formatting and multilingual tests. Verify three repository revisions and a synthetic cross-service payload before enabling the field.
