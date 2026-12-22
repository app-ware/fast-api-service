# Live OpenRouter through normal iCare login

Use the regular Angular build, Nest API and FastAPI entry point. Only FastAPI receives the provider key. Open [Daily Reports](http://localhost:4200/reports/daily/students) in your usual browser.

## Daily startup

Use the three existing worktrees. In three fresh PowerShell terminals, start one process per service. Keep these development ports local. The two backend .env files are ignored by Git. Remove any stale shell overrides before starting. No per-start approval export or external database overlay is necessary.

**Angular**

```powershell
Set-Location C:\ICare\fast-api-service\.worktrees\web
npm start -- --port 4200
```

**NestJS**

```powershell
Set-Location C:\ICare\fast-api-service\.worktrees\nursery
npm run start:local
```

Nest's existing development startup regenerates swagger.json. While preserving local edits to that file, replace the npm line with the following command. This protects the file for the duration of the watch process and can give a harmless Swagger write warning.

```powershell
$hold = [System.IO.File]::OpenRead((Resolve-Path .\swagger.json).Path)
try { npm run start:local } finally { $hold.Dispose() }
```

**FastAPI**

```powershell
Set-Location C:\ICare\fast-api-service
.\.venv\Scripts\python.exe -m uvicorn app.asgi:app --host 127.0.0.1 --port 8001 --workers 1 --no-proxy-headers --no-access-log
```


Sign in normally at [Daily Reports](http://localhost:4200/reports/daily/students). Use the existing development centers and test data. No approval export, launcher, mock, extra database or evaluator is needed. A failing startup probe can be checked again with Retry after Nest's ten-second readiness cache expires.

## Development configuration

Keep the existing database and authentication settings. [FastAPI development example](development.env.example) shows the authorized test-data route for this installation. Only reuse the route where that decision applies. The operator authorized generation and classification under the [GLM license](https://huggingface.co/zai-org/GLM-5.3/raw/main/LICENSE) on 20 December 2026. This supersedes the pending development decisions in the earlier qualification notes. It grants no production permission. The protected Windows credential is read by the same Windows user from the existing live.dpapi file. A missing or unreadable file fails closed. Never put provider credentials in the portal or Nest.

Use these additions in the existing Nest development .env, replacing the placeholders with the existing dedicated secret, numeric center lists and actual database pair.

```dotenv
NODE_ENV=development
PORT=4444
AI_SERVICE_URL=http://127.0.0.1:8001
AI_SERVICE_API_KEY=<same secret as AI_INTERNAL_API_KEY>
AI_SERVICE_TIMEOUT_MS=45000
AI_ASSIST_ENABLED_CENTERS=<enabled IDs>
AI_ASSIST_SYNTHETIC_CENTERS=<test center IDs>
AI_ASSIST_SYNTHETIC_DATABASES=<icare-host>:<port>/<catalog>|<isecure-host>:<port>/<catalog>
AI_ASSIST_DISABLED_FIELDS=certificate.description
AI_ASSIST_ADMISSION_MODE=verified-single-process
AI_ASSIST_USER_RPM=10
AI_ASSIST_CENTER_RPM=10
AI_ASSIST_CONCURRENCY=1
```

The database pin checks both SQL destinations in order. SQL_REQUIRE_TRUSTED_TLS=true still enforces trusted TLS independently. Absent that requirement the existing development connection options apply. FastAPI never connects to SQL.

The model list sets order. AI_DEVELOPMENT_ROUTES limits that list to explicitly authorized model, endpoint, reasoning and role combinations. Removing a role or route revokes it after restart. The generation and classification roles share a single counter when they use the same model. All development calls require a free ID, a single pinned endpoint, zero price limits and a reported zero cost. Routes require denied collection and ZDR unless they set `privacy` to `provider_default` (see below). Review privacy, licensing and endpoint changes before updating the allowlist. No renewal on each restart. The in-memory rate and concurrency limits assume one process per service. Never restart to get around a limit.

### Model order and fallback

| Role | Order |
| --- | --- |
| Writer | Gemma 4 31B, GLM 5.3, Nemotron 3.5 Lightning, Gemma 4 26B |
| Reviewer | GLM 5.3, Gemma 4 31B, Nemotron 3 Ultra, Gemma 4 26B |

Nemotron 3.5 Lightning only writes. In live checks on 22 December 2026 it answered NO to every correct draft without reasoning, and used all 512 tokens before answering with low reasoning. Nemotron 3 Ultra, on the same provider, judged five of five English, French and Arabic samples correctly without reasoning. That sample is small.

AI_PROVIDER_FALLBACK_MODELS and AI_CLASSIFIER_FALLBACK_MODELS set these orders. The next model runs when one is busy, unreachable or too slow. AI_PROVIDER_FALLBACK_ON_REJECTED=true also moves on after a cut-off, empty, invalid or ungrounded answer, a request the model does not accept, or a reviewer answer other than YES or NO. A clear NO is final. An account limit or an unverified cost stops the request.

On 22 December 2026 the operator confirmed that test centers 10000 to 10009 contain only fabricated data and allowed `"privacy":"provider_default"` for the Gemma and Nemotron routes. Their providers may log or train on prompts. Remove that setting before any real data enters those centers. Staging and production reject it. GLM keeps denied collection and ZDR.

The OpenRouter account must also permit those endpoints. In [privacy settings](https://openrouter.ai/settings/privacy), turn off account-wide ZDR-only routing and allow free models that may train on prompts. Otherwise they return 404.

Check every route without opening the portal. This spends up to one free request per route, or two with `--review`.

```powershell
.\.venv\Scripts\python.exe -m scripts.check_dev_routes --review
```

`ineligibility_reasons` names the account setting behind a 404. `model_rate_limit` means that model's pool is busy. `account_quota` means the free allowance is used up. That allowance is shared by all models, so fallback cannot extend it.

## Production configuration

Inject [the production settings](../.env.example) through the deployment environment and secret manager. Set AI_APP_ENV explicitly. Production and staging ignore local dotenv files. Leave AI_PROVIDER_ENABLED=false until credentials and environment-bound approvals are provisioned. Use separate production credentials, provider and classifier models, fallback order and timeouts. Keep the FastAPI deadline below Nest's timeout.

For Nest set NODE_ENV=production, SQL_REQUIRE_TRUSTED_TLS=true, the private AI_SERVICE_URL, its dedicated AI_SERVICE_API_KEY, the enabled center IDs, disabled fields and independently authorized admission limits. Omit development synthetic centers and pins. Keep service traffic private and authenticated. Use one process per backend for the in-memory counters.

For generation set AI_ROUTE_APPROVALS to a JSON array of approved records. Set AI_CLASSIFIER_APPROVAL to the independently authorized classifier record. Supply the exact environment, model, endpoint, reasoning if used, expires_at (Unix seconds), license_review, pricing_review, privacy_review, compatibility_review, free_open_source, strict_zdr, single_process_verified, rpm, daily and concurrent. Review fields reference actual evidence. Shared models require identical records. Expired and missing routes do not run. Free routes require free_open_source=true and the :free suffix.

Only production can opt into AI_PROVIDER_COST_POLICY=paid_allowed. Each paid model requires its own approved max_price object with prompt and completion in USD per million tokens and request in USD per request, plus a positive max_cost_usd. The router enforces [price limits](https://openrouter.ai/docs/guides/routing/provider-selection) before generation. The service verifies reported cost afterward and blocks further requests on missing or excessive cost. Set the hard spending budget on the production key. An after-the-fact check cannot reverse a charge.

## Browser verification

The signed-in GET /api/v1/ai/config should report enabled and the permitted fields. A fully authorized center has 24 fields. Success flags may be omitted. Check for modelConfigured or classifierConfigured explicitly false, or mocked true. Readiness does not spend quota or guarantee capacity.

Choose a class, student and date, set a morning mood and use Complete in an empty Observation. Verify the first name and fact, Undo and edit. Save explicitly, then reopen the report. An empty report without selected facts produces a local neutral draft. Improve rewrites existing text. Complete generates a draft. Generate and Rewrite are not separate contract actions. Use the field-specific menu for Make formal, Shorten, Translate, Warmer and More detail.

The full 101 field/action combinations require up to 103 successful calls before retries. Three contextual Complete actions require generation and classification. Notes Complete is local. An account limit stops all models. A busy upstream pool allows the next authorized route in order. If none is available, retry later. Do not remove endpoint restrictions or switch to paid models to restore development capacity.


## Initial verification on 20 December 2026

The regular Chrome session used the development account and real Angular, NestJS and FastAPI services on ports 4200, 4444 and 8001. No requests were intercepted. The signed-in configuration returned 24 enabled fields. After an unavailable readiness check, Retry obtained a healthy configuration in the same session. The database pin and shared service key matched.

Daily Report Notes Complete returned a neutral draft with the selected first name. Undo restored the empty field. A second Complete was explicitly saved to a new test report (HTTP 201). Feedback returned 204. Reopening in Edit returned the same student and identical Notes. This exercised normal database persistence without calling a model.

The provider returned HTTP 429 with limit_source=upstream_provider_shared_pool for Decart. At the last catalog check the live key still had 50 of 50 free requests remaining and zero billed usage. Only the fourth configured model was listed for this account under the required endpoint policy. Daily Report Observation Complete, More detail, Warmer, Notes Improve, Make formal, Shorten and Translate encountered provider capacity limits. The browser displayed the localized busy message with Retry. No external generation succeeded during the initial run. The later capacity check below covers Observation. The full live placement matrix remains unverified.

Retry contextual Complete with a selected mood when capacity returns. A successful result should show both generation and classification for the same request. The other configured models must remain excluded until eligible and authorized.


## Intermittent provider capacity

A later Complete request on the normal FastAPI endpoint succeeded with a fabricated happy morning. Generation and classification both succeeded, and the resulting Observation contained the selected mood and a single masked name marker. Other attempts received a shared-pool rate limit with free account requests remaining.

AI_PROVIDER_SHARED_POOL_RETRY_MAX_WAIT_SECONDS=6 allows one extra attempt per stage after a free upstream shared-pool rejection with a positive Retry-After of at most six seconds. The service tries other eligible models first, respects the existing deadline and admission limits, and cancels the wait on disconnect. Each reviewer uses only its authorized endpoint. Missing timing, unknown limits and account-wide exhaustion never trigger this retry. A second rejection still shows the localized busy message. Set the value to zero to disable the retry, as in the production example.

In the later signed-in Chrome session the previously empty Observation was populated and the assistant showed “Text updated. Undo is available.” The free request counter increased by two during that update, with zero daily spend. This check left Save to the user. Provider capacity remains intermittent.
