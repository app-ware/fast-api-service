# iCare AI writing service

For normal signed-in development on ports 4200, 4444 and 8001, use the [OpenRouter startup and configuration guide](docs/NORMAL_DEVELOPMENT.md).

Historical references include [the expansion handover](docs/IMPLEMENTATION.md), [the placement ledger](docs/PLACEMENTS.md) and [the source guide](docs/STUDY.md). External execution is disabled until the reviewed configuration is present. Certificates remain blocked.

## Historical Daily Report reference

The following reference describes the original two-field release. Its field list and configuration have been superseded. The neutral wording review requirement remains open.


A small FastAPI service that rewrites masked field text or drafts a suggestion from approved form categories. It is called only by the Nursery API (NestJS). The Nursery API does authorization, scope checks, context validation, masking and restoration.

This service has **no** Nursery API client, database, roster, history or context builder. Its only inputs are the request body and its own configuration.

## Contract

`POST /internal/v1/text/assist`. It requires the `X-Internal-API-Key` header, a dedicated server-to-server key.

**Request.** Unknown properties return `422`. Example rewrite and contextual draft requests follow.

```json
{ "fieldId": "dailyReport.remarks", "action": "enhance", "language": "en", "text": "[CHILD] red a story.", "facts": [] }
```

```json
{ "fieldId": "dailyReport.remarks", "action": "draft", "language": "en", "context": { "actor": "student", "moodMorning": "happy", "lunch": "half", "slept": true }, "facts": [] }
```

| Property | Rule |
| :--- | :--- |
| `fieldId` | `dailyReport.remarks` or `dailyReport.notes` |
| `action` | Must be allowed for the field (matrix below) |
| `language` | Output language: `en`, `ar` or `fr` |
| `text` | String, at most 4,000 characters, no control characters. Required and non-blank for rewrites. Empty or omitted for Draft. |
| `context` | Optional object for Observation Draft only. See the categories below. |
| `facts` | Required, and must be `[]` in this release (`facts_not_allowed` otherwise) |

**Response.**

```json
{ "requestId": "<uuid4>", "text": "…", "lang": "en" }
```

**Errors** are `{"error":{"code","message"}}` with fixed messages. Validation errors list `loc` and `type` only and never echo the submitted value.

| Status | Codes |
| :--- | :--- |
| 401 | `unauthorized` |
| 413 | `request_too_large` |
| 422 | `invalid_request`, `draft_unavailable` |
| 502 | `output_truncated`, `empty_output`, `output_too_long`, `unexpected_placeholder`, `wrong_language`, `unsupported_content`, `model_error`, `model_unreachable`, `model_malformed_output` |
| 503 | `service_not_configured`, `model_not_configured`, `model_busy` |
| 504 | `model_timeout`, `deadline_exceeded` |
| 499 | The caller disconnected; the work was cancelled |

`GET /health` returns `{"status":"ok"}` (liveness only, no credential). API docs exist only when `AI_APP_ENV=development`.

### Field and action matrix (pilot)

| Field | Actions | Max output tokens |
| :--- | :--- | :--- |
| `dailyReport.remarks` (Observation) | enhance, shorten, warmer, more_detail, translate, draft | 350 |
| `dailyReport.notes` (Notes) | enhance, shorten, warmer, formal, translate, draft | 250 |

## Safety behaviour

- **Authentication first.** A guard middleware checks the key, with constant-time comparison, on every path except `/health` before any body is read or parsed. An unset key means every call is refused with `503`. The body is capped at 32 KB.
- **Rewrites** use only the masked text. More detail may only clarify what the text already says.
- **Observation Draft** makes one model call for a warm suggestion of up to four sentences. Only the following optional categories are allowed. Omit unrecorded values. Names, identifiers, dates, free text, health readings, hygiene and custom fields are excluded.
  - `actor` defaults to `student`, its only permitted value.
  - `moodMorning`, `moodNoon` and `moodAfternoon` accept `happy`, `neutral` or `sad`.
  - `breakfast`, `lunch`, `snack`, `water` and `milk` accept `all`, `half` or `nothing` consumed.
  - `slept` accepts only `true`. Unanswered sleep and zero duration are indistinguishable.
- **Draft without details never calls the model.** An absent, empty or actor-only context returns the neutral sentence for the field and language (below), or `draft_unavailable` if an entry has been withdrawn.
- **Output checks.** The service rejects a truncated answer (`finish_reason=length`), an empty or over-long answer, a placeholder the input did not contain, the wrong script for the requested language, and new numbers (except translation).
- **Provider.** It calls an OpenAI-compatible `/chat/completions` endpoint (OpenRouter by default) over httpx, with no retries and no redirects. It uses a bounded per-call timeout and a 25 s whole-request deadline, and is cancelled when the caller disconnects. OpenRouter is asked to deny data collection and route to zero-data-retention endpoints. That is a routing preference, not a contractual guarantee.
- **Logging.** One metadata line per request: request id, field, action, language, input length, outcome code, token counts and latency. It never contains text, prompts or answers. Unexpected exceptions are logged by type only and returned as `internal_error`.

## Neutral Draft wording: review gate

These sentences describe only the state of the report field. None of them says anything about the child, the day, attendance, activities, meals, sleep, behaviour, achievements or observations. None claims that no staff record exists elsewhere. They use the portal's own terms: Observation = «الملاحظة» / « Observation », and Notes = «ملاحظات التقرير» / « Notes du rapport ».

| Field | Language | Wording |
| :--- | :--- | :--- |
| Observation | en | No observation details have been included in this report. |
| Observation | fr | Aucun détail d'observation n'a été inclus dans ce rapport. |
| Observation | ar | لم يتم تضمين أي تفاصيل للملاحظة في هذا التقرير. |
| Notes | en | No practical notes have been included in this report. |
| Notes | fr | Aucune note pratique n'a été incluse dans ce rapport. |
| Notes | ar | لم يتم تضمين أي ملاحظات عملية في هذا التقرير. |

**Why each fits its field:**

- **Observation** is a staff statement about the child. The sentence names the observation section and says that this report has none. It makes no observation itself.
- **Notes** holds practical requests and reminders for parents. The sentence says that this report includes none. It deliberately does not say "nothing is needed", which would be a claim.

**Status:** proposed by engineering. Native-speaker (AR/FR) and product review is a **release gate**. To withdraw an entry, set it to `None` in `app/neutral_drafts.py`; Draft then answers `draft_unavailable` instead of inventing content. Tests cover all six combinations, the no-provider-call rule, a banned-claims lint and the withdrawal path.

## Configuration

See `.env.example`. All variables use the `AI_` prefix: `AI_INTERNAL_API_KEY`, `AI_PROVIDER_API_KEY`, `AI_PROVIDER_MODEL`, `AI_PROVIDER_FALLBACK_MODELS`, `AI_PROVIDER_REASONING_EFFORT`, `AI_PROVIDER_TIMEOUT_SECONDS`, `AI_REQUEST_DEADLINE_SECONDS`, `AI_MAX_REQUEST_BYTES` and `AI_APP_ENV`.

**Deployment assumptions** (not provided by this repo):

- A private network reachable only from the Nursery API, with TLS.
- Secrets held in the deployment secret store, with rotation.
- A single command: `uvicorn app.asgi:app --host 0.0.0.0 --port 8000`.

## Development

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # Windows; use .venv/bin/python elsewhere
.venv/Scripts/python -I -m pytest -q
.venv/Scripts/python -I -m ruff check . && .venv/Scripts/python -I -m ruff format --check .
.venv/Scripts/python -I -m mypy
```

Every test uses a fake provider and synthetic text.
