# Implementation progress

Plan: docs/superpowers/plans/2026-10-16-trend-agent.md

- Design: shared service, SQLite/FTS, local request queue, scoped memory; recorded.
- Discovery: completed read-only public branch/catalog/menu inspection and sanitized import; source boundaries recorded in research notes.
- Ruling: existing AGENTS.md remains untouched. No Git metadata exists, so worktree/commit automation is inapplicable; implement directly in the explicitly selected workspace.
- Ruling: local execution authorized by the user's build request following the service proposal; no repeated design-approval prompts. No deployment or production writes.
- Ruling: use current official MCP SDK 2.x; keep its API version pinned in the lockfile.
- Task 1: complete. Shared SQLite service, FTS retrieval, session capabilities, memory consent, integer pricing and idempotent local submission.
- Task 2: complete. Strict HTTP validation, scoped progress, staff authority, local agent routing and optional bounded semantic evidence selection.
- Task 3: complete. Official MCP SDK 2.3.0; ten tools, workflow resource, actual stdio list/call/error test. Project-scoped Codex configuration provided.
- Task 4: complete. Public branch/day menu imported: 51 variants and 13 knowledge records. Skill validator passed; independent behavior retest passed four scenarios, simulated without merchant mutations.
- Task 5: complete. Customer/staff browser flow, 375/768/1440 screenshots, automatic axe scan, package build and concurrent latency measurement.
- Regression suite: 49 tests passed; ruff and JavaScript syntax checks passed. Wheel layout smoke imported all 51 items from packaged data outside the source directory.
- Independent review: five Important findings fixed and rechecked; no Critical findings. Additional numeric-ambiguity tests prevent decimal/negative/unsupported compound quantities from becoming wrong quotes.
- Runtime semantics: memory preference30d, working draft15m, quote5m, menu evidence24h, other knowledge max30d. Unsupported customization/fulfillment is clarified, never silently dropped.
- Latency: see docs/evals/latency.json for final300-request/eight-session in-process measurement; this excludes model/network/POS latency.
- Browser: zero captured page errors/network failures or axe violations. Visual regression INCONCLUSIVE without approved baseline; no production CWV or full manual accessibility claim.
- Remaining integration boundary: merchant POS/bank adapters and production deployment are not connected. Operator token is intentionally unset by default. No actual merchant order or customer message was sent.

- Final preview: http://127.0.0.1:8080/; health/customer/staff/favicon HTTP200. Project-config MCP command exercised directly: 10 tools and 51 catalog variants. Current Codex CLI did not auto-load project MCP (`mcp get` not found); configuration is supplied, and host trust/reload remains host-controlled.

## React kiosk — 2026-10-16

Plan: [React kiosk implementation](superpowers/plans/2026-10-16-react-kiosk.md).

- Implemented the approved React/TypeScript/Vite/Tailwind/shadcn (Radix) frontend. Forest green/ivory/terracotta, left categories, product grid, sticky cart and touch layouts. All 51 published variants retained; 49 public product photos optimized to about 0.59 MB. Two missing photos use neutral placeholders. Behance preview informed layout; full reference was not accessible.
- Product details expose published options only. Explicit at-table/takeaway, required table, authoritative server quote and separate confirmation remain intact. No merchant/POS/payment integration added.
- Assistant, sourced answers, support messages, consented preferences/deletion and progress are available in sheets. Staff console preserved.
- Guest token remains in memory. Next guest/reload starts a new session; idle warning at 90 seconds, reset at 120 seconds without interaction. Submitted requests are retained. Late quotes validate both cart revision and guest generation. Submission is guarded against concurrent clicks and remains server-idempotent.
- Radix scroll-lock CSS uses a per-request nonce under the existing CSP. No unsafe-inline permission added. Frontend build cleans only kiosk-assets; source archives explicitly exclude node_modules/runtime.
- Final verification: 50 pytest tests, 7 Vitest tests, TypeScript/Vite build, oxlint, Prettier, ruff check/format and npm audit (zero reported vulnerabilities) passed. Deterministic browser regressions cover late manual/chat quotes, boot retry, old-guest replies, mobile reset and idle reset. Fixture timestamps are refreshed only in the disposable test database.
- Browser checks: 375/768/1080/1440 widths without horizontal overflow; zero captured console/network errors and zero axe violations across menu, detail, review, progress, assistant, mobile review and staff views. Screenshots inspected. Visual regression remains INCONCLUSIVE without an approved baseline; manual screen-reader coverage and field INP are not established.
- Local synthetic performance: five fresh Chromium contexts, menu-ready about 208–319 ms; maximum sampled LCP 292 ms, CLS 0.00023. No network/CPU throttling; not a customer-network SLA. Evidence: [kiosk latency](evals/kiosk-latency.json), [browser QA](evals/browser-qa.json).
- Independent reviewer identified three issues (late assistant quote, hidden mobile reset, boot retry epoch mismatch); all corrected and re-review passed. Additional regression fixes assistant-quoted duplicate line merging.
- Wheel built and smoke-tested outside the source tree: root nonce HTML, JS/CSS, photo manifest/all49 photos, staff page and51 catalog variants. README and frontend guide include development/build commands.
- Preview remains http://127.0.0.1:8080/. Existing AGENTS.md unchanged. No publication, merchant mutation or outbound customer message.

## OpenJarvis / Audio / Visual discovery — 2026-10-17

- [State and timing research](research/openjarvis-kiosk-state.md) maps interaction/voice/speaker/business ownership, selected preset versus defaults, turn/STT/Responder deadlines, cancellation, queues and copied-environment paths.
- OpenJarvis already selects the Audio adapter in its ordering preset; its environment imports the original jarvis/Audio source. OpenAIMK's copied directories do not yet provide a connected Audio/Visual workflow.
- Source-only gap reproduced: one stale near-person observation can enter active and retain a session without fresh events. Frozen-frame emission, timer ownership and session-generation alignment are integration priorities.
- Focused OpenJarvis tests: 48 passed in 13.64s, with two existing dependency warnings. Pure evaluator probe only; no live camera/microphone/model or merchant call. Upstream OpenJarvis application/configuration unchanged; pre-existing dirty files preserved. AGENTS.md unchanged.

## AV Fusion → native Codex voice — 2026-10-17

- Connected copied Audio/Visual and sibling Metric3D within OpenAIMK only. Root AGENTS.md and original jarvis source remain untouched. Current-source imports are validated; model caches/checkpoints stay in `.runtime`.
- Operator arms browser devices once. Visual processed-frame sequence/timestamp and expiring PAD evidence create a fresh guest/thread after continuous presence. Shared server authority controls touch/voice cart, fulfillment, quote, confirmation, payment status and progress.
- Audio uses Sortformer/TitaNet/TSE + VisionAudioBridge and the full requested Visual model stack. Unlocked/stale/rejected/unseparated audio is silenced before native voice. Browser camera is about15fps to support Light-ASD crop windows.
- Native CLI0.163.0 WebRTC works with the current ChatGPT login. Backend owns the media track and only feeds filtered PCM; raw browser RTC is never used. Native WebSocket rejected ChatGPT auth. Code Mode host must remain available for dynamic tools; shell/apps/plugins/web/foreign MCP remain disabled, sandbox read-only, approval never.
- Packet capture and playback are generation-bound; reset discards partial mic/delayed/TSE/playback state. Native process exit disables voice. Complete affirmative customer turn must have a recorded ID/start after the quote; fragments, refusals, unknown IDs and pre-quote speech never authorize submission.
- Independent review findings fixed and rechecked: stale queued touch command, negation/ambiguous confirmation, stale perception provenance and missing-turn fallback. No remaining Important/Critical finding from focused re-review.
- Final checks:79 backend tests,100 copied-Visual tests,9 frontend tests; build/typecheck/oxlint/Prettier/ruff passed. Browser fake-device/fixture flow verifies shared cart, new guest and disarm at375/768/1440, zero captured console/page errors and zero axe violations. No approved visual regression baseline.
- Live native smoke: synthesized speech invoked `kiosk_menu` against a fixture and returned audio. Real warmed Fusion rejected synthesized speech without a live face: no speaker lock and zero user transcripts. Warm controller→listening one sample2,947ms; excludes presence/enrollment and is not p95/SLA.
- Launcher manages only owned workspace processes, API/UI8080 + Visual9877. Remote browser needs one SSH forward to8080. [Workflow](workflows/kiosk-voice.md), [evidence](evals/voice-integration.json).
- At-counter real camera/microphone/PAD/lip-sync/overlap/calibration acceptance remains unverified. Payment/POS remain disconnected; requests stay local pending and payment unverified. No merchant write or outbound customer message performed.
# Merchant QR and multi-item ordering — 2026-10-17

- Fixed whole-utterance menu matching: independent names/queries, accent-insensitive and `cafe` support, per-query unmatched results; actual MCP stdio regression covers three drinks and a single multi-line quote.
- Added atomic native cart `lines` additions and corresponding instructions, preserving quantities/options and preventing partial writes.
- Managed kiosk/project MCP now enable merchant guest checkout after exact quote confirmation. Merchant-generated QR is displayed with amount/expiry; scoped reads refresh payment, including late settlement after QR expiry. Persisted creation claims prevent blind duplicate POSTs; malformed/mismatched responses suppress payment and retain merchant references.
- Validation: 104 backend tests, 11 frontend tests, real isolated-browser checkout; build/lint/format passed. Independent review findings resolved. See [verification](evals/merchant-checkout.md) and [workflow](workflows/merchant-checkout.md).
- Stack kept stopped. No live merchant order or payment was created during verification; actual QR scan/settlement remains field acceptance.

# Avatar assistant layout — 2026-10-17

- Replaced the top voice strip with a fictional Trend barista portrait, actual voice transcript log, PCM-driven waveform and camera/microphone controls. Desktop uses assistant/menu/cart columns; tablet/mobile put the assistant above the menu.
- Optimized the generated portrait to a self-hosted WebP of approximately 138 KB. Asset prompt and interaction details: [design](design/avatar-assistant.md). Portrait is static; no lip-sync renderer is claimed.
- Validation: 14 frontend tests, 104 backend tests, build/lint/format; dedicated browser smoke verified playback waveform, both speakers, shared cart and next-guest clearing. Screenshots/axe at 1440/768/375 had no errors/violations or horizontal overflow. Independent review found no Important/Critical issue. [Verification](evals/avatar-ui.md).
- Managed stack kept stopped; operator starts it when ready. No real device capture or merchant write during checks.

# Spoken menu candidates and automatic invoices — 2026-10-20

- Menu lookup now resolves clear spelling/speech errors and offers up to three real catalog candidates for uncertain names. Reported “trà bắp miền Bắc/Nam” variants surface Trà Bắc; generic beverage words do not invent flavors. Browser displays backend candidate IDs and resets them on manual filtering or guest change.
- Added `print_invoice` / `get_invoice_status` MCP tools, scoped HTTP invoice routes and a durable worker independent of customer page/voice lifetime. Official merchant-completed payment and invoice PDF are required. Unique order/invoice records, held CUPS jobs and persisted transitions prevent duplicate submissions after concurrent calls or restart.
- Launcher/project MCP use GP-C180I on next start; direct serve/MCP can disable via empty `TREND_PRINT_QUEUE`. Existing orders are not automatically enrolled. Stack remained stopped; no merchant order/payment or physical test print was created.
- Final verification: 175 Python tests, 15 frontend tests, build/lint/format; independent invoice review passed. Actual project MCP registered 14 tools. Synthetic PDF raster conversion and isolated browser candidates passed. [Evidence and limits](evals/invoice-and-menu-matching.md), [printer operation](workflows/invoice-printing.md).

# Whole-menu recommendation reasoning — 2026-10-20

- Native sessions now receive all current catalog records and reason about preferences without name/keyword overlap. Selected real IDs control display; unclear name lookup includes the full catalog for agent review. MCP reads the whole menu for recommendation requests. No additional model round trip/provider or fruit-keyword mapping was added.
- Actual Luna medium turns handled `trái cây` and fruit/no-coffee/below-50k preferences using one display call each, valid current IDs/prices, short replies and no order mutation. Browser semantic-ID display passed. 179 Python tests and Ruff passed; stack remained stopped. [Evidence and limits](evals/menu-intent-reasoning.md).

# Order notes and voice output — 2026-10-20

- Added compact per-item/whole-order notes to touch, native voice, HTTP and MCP checkout. Different notes preserve separate cups; typing survives slow server echoes, edits preserve row identity, retries bind normalized notes, and notes clear with the cart/guest. Merchant payload carries both scopes while exact kiosk echo validation remains intact.
- Reproduced packet-boundary distortion from 24→48 kHz browser resampling. Native assistant output and browser playback clock now both use 48 kHz. Real native speech rendered continuously without the prior boundary error; physical speaker listening remains unverified.
- 188 backend/browser tests and 17 frontend tests passed; build/lint/format passed. Actual Luna processed distinct per-cup notes and an order note in one fixture order. Stack remained stopped; no real merchant order/payment/print. [Evidence](evals/order-notes-and-voice.md).

# Streaming speech continuity — 2026-10-21

- Reproduced output loss under backpressure (100 packets → 64), quiet onset clipping and loss of approved microphone audio after a 300 ms scheduler stall. Native media now uses awaited delivery rather than the lossy shared control queue. Input scheduler re-anchors without clearing the approved bounded buffer.
- Native assistant turn boundaries lower the speech threshold for quiet phonemes; idle codec comfort noise remains suppressed so it cannot continually duck customer input.
- Browser playback now uses a continuous AudioWorklet queue, an 80 ms startup target, continuous rate conversion for boundary recordings, and 3 ms ramps at starvation edges. It no longer creates one AudioBufferSource per network packet. Guest reset clears the queue and ignores retired events.
- Chromium tests cover real-time delivery with 45 ms UI stalls, full sample continuity away from edge ramps, and the existing native packet rendering regression. Built UI smoke covers mic, greetings/goodbye, shared cart, notes and guest isolation. Native/model transport jitter and physical speaker listening remain explicit limitations; production stack remains stopped. See [streaming voice evidence](evals/voice-streaming-continuity.md).

# Voice startup and transcript latency — 2026-10-21

- Prefer the default-route ICE candidate; keep the original candidates when no matching route exists. Increased the premature outer 10-second timeout to 30 seconds after observing a valid handshake take 16.737 seconds. Explicitly cancel/await outstanding STUN checks during teardown so retries cannot target closed UDP sockets.
- Prepare one silent, unused voice connection before a guest arrives; reject tools until adoption, expire unused calls, validate catalog and transport, and never reuse a prior guest thread. Arrival joins preparation rather than opening a competing second connection.
- Display incremental transcript in one stable bubble. Keep full menu on backing Luna/medium, short realtime instructions, and no acknowledgment filler. Model/effort and AV Fusion checks remain unchanged.
- Browser playback now adapts its bounded startup buffer to device render batches; the previously failing timed Chromium sample-continuity test passes even with 45 ms UI stalls. Separate 240 ms short-tail deadline preserves tiny utterances without prematurely starting a partial opening.
- Final verification: **200 backend/browser tests**, **20 frontend tests**, production build, Ruff, oxlint, Prettier and responsive browser smoke passed. Test work issued no real order/payment/print.
- Deployed API 8080 and Visual 9877. Stopped only the previously authorized Jarvis Visual process; Trend owns C920 and reports current local frames. Native connection probes improve but do not prove reliability: first improved batch 6/6 within 10 seconds, repeat with kiosk running 5/6. Useful response remains **8.004 seconds** in the latest fixture; requested 1–2 seconds is **not achieved**. Physical microphone/speaker latency remains unverified. [Evidence and remaining limits](evals/voice-connection-latency.md).

- Final live probe under the actual 30-second outer budget: **1/3 connected**, two timed out after ICE completed but before DTLS/data channel readiness. Startup reliability remains unresolved; do not interpret passing local tests or an earlier 6/6 batch as completion. Evidence: `output/connection-cycles-final-30s.json`.

# Persistent voice recovery — 2026-10-21

- Idle voice preparation now renews expired/closed calls and retries failures with bounded backoff. During a guest session, startup/recovery keeps retrying instead of stopping after two failures; each transport attempt is bounded to eight seconds and ownership/cart state remains with that guest. Guest departure/idle expiry stops retries.
- Own/cancel aiortc connect tasks before transport teardown, closing the distinct late-connect/closed-ICE race. Browser reconnect handles server restarts and reset generation counters; explicit mic-off/unmount cancels retry and retired sockets cannot mutate current state.
- Requested Fast/priority for the unchanged Luna/medium backing model, supported by installed model metadata. Useful speech measured 6.260 seconds in one native fixture; 1–2 seconds remains unmet. Maintained native handoff: 6/6, 0.038–0.120 ms, but preparation itself still took 4.120–57.525 seconds including retries. Deployed API/Fusion/native test: `listening` in 0.016 seconds from a prepared call, no audio/order/payment/print sent.
- Verified 203 backend/browser tests; 15 latest focused prepared/socket/AV checks; 20 frontend tests, production build, lint/format and built-browser restart/reconnect/mic-off/guest-isolation smoke. API 8080 and Visual/C920 9877 running. [Evidence and remaining limits](evals/voice-connection-latency.md#recovery-follow-up--2026-10-21).

# Voice speaks before tools — 2026-10-21

- User clarified the desired flow: brief immediate acknowledgment → tool call → actual result. Enabled native delegation acknowledgment and instructed one 4–8-word acknowledgment, no confirmation gate, no success claim before tool results, at most 30 combined words.
- Native fixture: first spoken acknowledgment at **1.624 s**, menu tool starts **5.527 s**, returns **8.528 s** (deliberate three-second fixture delay), then actual menu result is spoken. 17 focused tests and Ruff passed. `output/ack-before-tools.json`.
- Apply the API update after the active customer finishes; retain the current cart during that wait.

- Applied acknowledgment update after the active guest ended; API restarted as owned pid 378120, C920 Visual remained running. Native fixture confirms first speech precedes the tool call.

# Explicit laptop/phone camera selection — 2026-10-21

- User accesses from a home laptop through SSH local forwarding. local_camera_available=true describes the server camera; previously it prevented browser capture and the Visual router also rejected remote frames while local frames were fresh.
- Added Camera tại kiosk / Camera thiết bị này selection before arming. Device mode requests camera and microphone together, keeps browser video despite healthy local telemetry, and forwards a validated preference through the authenticated controller to the owned Visual stream. Default C920 priority, stale/disconnect fallback and Fusion speaker verification remain.
- Witnessed failing regressions before implementation, then 212 root tests, 29 Visual camera/router tests and 20 frontend tests passed. Production build, Ruff, oxlint and Prettier passed. Browser regressions use fake capture and merchant/native fixtures; actual remote-laptop/phone camera quality remains unverified. No real order/payment/printer job was sent.
- Runtime status before deployment: API 8080 and Visual 9877 both not managed/not ready. Source and built frontend updated; subsequent runtime checks determine deployment status.

- Final review also reproduced and fixed video-only loss closing the microphone/session and frozen JPEGs preventing fallback. Final verification: 212 root tests in 52.42s; 20 frontend tests; responsive browser smoke without console/axe errors. Started owned API 8080 / Visual 9877, verified both listening, HTTP health and new served camera selector; passive Visual local availability: true. [Evidence](evals/remote-camera-selection.md). Physical remote-device capture still needs browser permission/testing.

# Audio upstream update deployed — 2026-10-21

- Fast-forwarded Audio main from f0f168eb to latest upstream 7538d785: duplicate diarizer slots belonging to the same customer count as one voice. Visual already matches latest feat/mouth-activity a2289d5; existing kiosk camera/freshness patches preserved.
- Added a host-boundary regression using actual FusionGate and accepted_pcm. Observed failure before update and success afterward; other-speaker overlap and stale-evidence silence remain enforced. Full Audio: 279 passed, 3 skipped; kiosk: 213 passed; selected current Visual: 48 passed. Ruff and diff checks passed; review found no material findings.
- Services were found stopped during validation; their exit cause was not established. Started owned Visual 146382 and API 146421 with new Audio worker 146428. Both ports listen, HTTP health ok, voice_prepared=true. No real customer audio/order/payment/print was sent. Physical acoustic quality and native useful-result latency remain unverified. [Update and deployment evidence](evals/audio-upstream-update.md).

# Website Codex voice settings — 2026-10-23

- Added Giọng nói selector, populated from installed Codex 0.163.0 thread/realtime/listVoices v3 list: 25 voices plus the default option. IDs are validated by the backend; no guessed gender labels or v2/TTS voice mixing. Browser remembers the choice for the current origin.
- Active guest voice/cart remain intact when changing preference; next session uses the new voice. Both PCM/WebRTC carry the per-thread choice; incompatible prepared calls are retired. Browser regressions cover persistence, delayed socket open and guest-boundary-before-settings-ack races. Review found both races, witnessed failures before fixes, and passed the final changes.
- Final verification: 223 root tests, 20 frontend tests, production build/lint/format and responsive browser smoke passed at 1440/768/375 px without browser/axe errors. Isolated real native Maple session connected; no customer audio or business action sent. Prerecorded greeting/goodbye retain their current voice; no all-voice acoustic comparison was performed.
- Started owned Visual 32786 / API 32832 after verification; both ports listen, health ok, voice_prepared=true. Live endpoint returns 25 voices, and deployed browser DOM shows 26 options including default with no page errors. [Evidence and limits](evals/codex-voice-settings.md).
# Consistent selected voice — 2026-10-24

- Greeting, conversation and farewell now share the guest-captured native v3
  voice. Mid-guest selection changes apply from the next guest, including the
  current guest's farewell remaining in their original voice.
- Prepared 48 transcript-verified 48 kHz WAV clips for 23 accessible named voices
  plus native default. Porto/Selva return upstream `forbidden` and are excluded
  from selection; the CLI still advertises both. An offline preparation command
  and manifest preserve the source assets and verification evidence.
- Final backend/browser suite: 234 passed; frontend: 20 passed; production build,
  targeted lint/format and deployed catalog/asset/browser checks passed. Restarted
  only the owned API while idle; Visual stayed running. Existing tabs need reload.
  [Evidence and limits](evals/consistent-kiosk-voice.md).


# Immediate microphone feedback — 2026-10-24

- Reproduced the ready-session display waiting on Fusion speaker lock. Removed
  that lock from local listening/waveform presentation while preserving native
  PCM approval and all business authority.
- Chromium measured 70.8 ms local mic feedback before speaker lock; verified
  silence, backend capture, partial-text updates and disarm cleanup. Full backend/
  browser: 235 passed; frontend: 21 passed; production build/lint/format passed.
- Physical Fusion/native transcript latency remains unresolved by this display
  fix. Owned API/Visual both not managed/not ready; built static files updated,
  no service started/restarted. [Evidence](evals/immediate-microphone-feedback.md).

# Actual native input latency — 2026-10-24

- User clarified that real transcript/spoken-response latency must improve;
  the preceding UI microphone feedback work did not fulfill that request.
- Reproduced and fixed redundant startup silence queued by FilteredTrack before
  approved speech. Actual media replay removes 400 ms; subsequent spoken samples
  and pauses remain intact. Full suite: 236 passed; Ruff lint/format passed;
  independent review passed. Audio/Fusion policy experiments were reverted.
- User authorized other configuration/model trials. Luna low and gpt-live-1 did
  not establish a clear reliable improvement; native V1/V2 were unavailable via
  the tested CLI routes. Production retains its original model/voice settings.
- Owned Visual/API were started and pass health/preparation checks. The broader
  immediate transcript/reply target remains unmet. Realtime API trial needs local
  API credentials; no OPENAI_API_KEY or provisioning tool is currently available.
  [Measured evidence, reproduction and remaining work](evals/native-input-latency.md).

# Native-only latency constraint — 2026-10-24

- User explicitly declined a separate Realtime API path. Continue actual audio/
  transcript/answer latency investigation using ChatGPT/Codex native login only.
  Configuration/model trials remain authorized within that constraint; no API key
  setup is requested. The existing native queue correction stays deployed.

# Native-only follow-up probes — 2026-10-24

- Retained ChatGPT/Codex native login; no separate Realtime API or credential setup.
- Restored-onset, social-prompt, native PCM sideband, smaller Sortformer chunks,
  older Luna/low and speakable final-answer routing were tested in isolation.
  None established a reliable overall latency improvement without another
  regression; no experimental route/model/buffering policy was deployed.
- Short-utterance tests expose real initial-word loss during identity acquisition.
  Post-lock replay restores recognition but can add paced catch-up delay, and a
  complete fast reply is not established. Existing six-row verification remains.
- Current deployed improvement remains the 400 ms startup-silence queue fix.
  Immediate native transcript/reply target remains unmet; the investigation and
  measured tradeoffs are recorded in [native input latency](evals/native-input-latency.md).

# Live merchant tables and automatic at-table selection — 2026-10-26

- Added HTTP `/api/tables`, MCP `get_tables` and native `kiosk_tables`. Each reads
  current merchant table status; questions no longer rely on saved knowledge or
  a claim that the assistant cannot view tables. Unknown status is not free.
- At-table without a specified table picks the first `available` row in merchant
  order. Touch auto-fills an editable input; voice shares the selected table;
  HTTP/MCP checkout handles omitted labels. Explicit choices and idempotent
  retry selections remain intact. Selection is not reservation; full/offline
  states are reported honestly. Local-only mode retains manual entry.
- Updated the service skill and native instructions. Independent review found
  controlled-input and polite-suffix bugs; failing regressions preceded fixes.
  Real Codex native text turns passed five live-tool scenarios using isolated
  merchant fixtures; a separate public merchant GET succeeded. No live order,
  payment or new print request was created by tests/probes.
- Final verification: 267 backend/browser and 21 frontend tests passed; production
  build, lint/format and skill validation passed. Earlier runs exposed an
  intermittent unchanged playback sample-comparison failure, documented rather
  than attributed to table code. [Evidence](evals/live-merchant-tables.md).
- Started the previously stopped owned Visual/API services. Both ports listen;
  deployed health is `ok`, merchant table reads succeed and native voice is
  prepared, with no active guest. Existing tabs need reload; existing MCP
  connections need reconnecting for the newly registered tool.

# Real merchant categories — 2026-10-27

- Replaced the hardcoded category rail and invented display aliases with the
  merchant `/catalogs` IDs, names and order. Kept all eight real groups, including
  empty ones; “Tất cả”, “Bán chạy” and “Món mới” match the merchant customer UI.
  The latter two use actual `isTopSell`/`isNew` product flags, not guessed labels.
- `sync-public` fetches categories plus the approved public menu and persists
  both atomically. Category responses stay complete during product searches;
  filtering uses stable IDs. Existing seed/legacy imports remain supported.
- Witnessed six backend and three responsive-browser regressions fail first.
  Final verification: 276 backend/browser and 21 frontend tests passed, with
  build/lint/format and independent review. Public read verification found
  51 variants, 4 best sellers and 1 new item. No real order/payment/new print
  request was created by validation.
- Refreshed the local production snapshot. Services were found stopped during
  work; started the owned Visual/API and verified health, native preparation,
  all 11 deployed category choices and per-category counts at 1440/768/375 px.
  Existing tabs need reload. [Evidence](evals/merchant-categories.md).

# Simple assistant settings popup — 2026-10-27

- User simplified the separate settings page to a popup and invoked
  `karpathy-guidelines`. Moved the existing voice and camera dropdowns into the
  existing dialog; microphone controls stay on the assistant. No route, new
  dependency, backend or voice/camera hook change.
- Retained selection handlers, busy/armed guards and next-guest voice behavior.
  Three responsive popup cases and six existing voice/camera boundary cases pass.
  Independent review found no material findings.
- Final verification: 279 backend/browser and 21 frontend tests passed, plus
  build/lint/format. Built assets update the running site without restarting
  services; existing tabs need reload. [Evidence](evals/assistant-settings-popup.md).

# Reference order rail and visible removal — 2026-10-27

- Reworked the cart toward the supplied Cuberto/Dribbble reference: narrow right
  rail, stacked centered product photo/name/unit price, compact quantity controls,
  source-measured yellow actions and bottom subtotal/checkout. Removed the
  redundant floating mobile cart bar. Actual merchant photos, VND and Vietnamese
  labels remain. Source font is unavailable; Arial/Helvetica approximates it.
- Product summaries expand their note editors; the whole-order note is a
  disclosure below fulfillment. The user's follow-up moved the remove icon
  outside the disclosure, always visible beside quantity controls, including on
  narrow phones. Submitting locks it with the other cart mutations.
- QR/results expand the rail/full row to retain a readable merchant QR. Standard
  screens keep the footer while products scroll; review found and tests reproduced
  clipping on short landscape screens before adding the scrolling fallback.
- Six responsive cases, customer/merchant journeys and voice smoke cover real
  quantity math/unit prices, notes, removal, retry identity, QR/status, guest
  isolation and reconnect. Frontend 21 tests/build/lint/format and independent
  review passed; runtime read-only browser verification passed without restarting
  services or creating real orders/payments/print requests. Full-suite output and
  measured limitations are in [the evaluation](evals/reference-order-rail.md).
- Final follow-up verification: 285 backend/browser tests passed in 92.52 s,
  21 frontend tests passed, and deployed removal/rail checks passed at 1440/375 px.
  The remove button is visibly accessible without expanding an item.

# Fullscreen idle assistant — 2026-10-27

- Armed kiosk with no active guest now shows only a centered assistant fitted to
  the viewport: avatar, bubbles, waveform and controls. Presence/manual session
  start restores header/menu/cart; ending the guest restores fullscreen waiting.
  Active guests waiting for native voice or speaker ownership retain ordering.
- Kept the assistant mounted through ended/token refresh and closed header settings
  portals on idle. Touch ordering remains available when the microphone is off.
  Proportional width handles tall 1080×1920 kiosks as well as short landscape.
- Five responsive idle cases and six existing presence/speech/camera boundary
  cases pass. Updated stale quick-add test selectors for the existing product-panel
  flow, retaining cart/note/checkout assertions. Final full suite: 290 passed in
  105.05 s; frontend 21 tests/build/lint/format, Python lint/format and voice smoke
  passed. Independent review found no material issue.
- New assets are served by the existing Visual/API processes without a restart.
  No real merchant order/payment/new print action occurred. Reload existing kiosk
  tabs. [Evidence and screenshots](evals/fullscreen-idle-assistant.md).

- Visual follow-up from user screenshot: remove the idle card border/radius and
  outer padding; fill the screen with a muted sage background. Production build
  passed; existing kiosk tabs need reload.

# General settings and styled select menus — 2026-10-27

- Rebuilt Settings around the supplied neutral reference: 760×500 dialog, left
  navigation, three theme tiles and compact right-side controls. General is active
  on open; Profile, Data and About have blank selectable panels. Phones use a
  compact navigation row and contained scrolling.
- Light/Dark/System and VI/EN apply immediately. System tracks live OS changes;
  explicit themes override OS color mode. Theme/language persist only explicit
  browser choices; customer UI labels translate while merchant/user content stays
  intact. Existing voice/camera handlers and capture/next-guest guards remain.
- Follow-up screenshot request replaced platform select menus with installed Radix
  Select for Language/Voice/Camera: floating rounded lists, hover rows, selected
  checkmarks, scrolling, viewport collision handling and CSP nonce. Empty default
  voice decodes back to the existing empty-string API value.
- Five General cases cover preference persistence, locale, menu bounds, selected
  marker, keyboard selection/Escape, unchanged cart and focus. Five idle cases also
  close nested menus at guest end; six speech/camera boundary cases retain their
  original assertions. Independent review verified long-list/default selection and
  zero accessibility violations after two Dark contrast fixes.
- Production build, frontend 21 tests/lint/format and Python lint/format pass. Built
  popup/select styles are served by the existing healthy API without a restart.
  Reload existing tabs. [Evidence and screenshots](evals/general-settings.md).
- Final full-suite verification after the Select update: 292 passed in 119.29 s.

## Product detail popup — 2026-10-28

- Changed the inline product panel to a centered Radix popup following the KFC reference: image, real category/title/price/description/options, quantity row and full width red add button. User confirmed retaining the synchronized public catalog to keep prices consistent with checkout. Removed the staff customization note and synthetic description fallback.
- Back/close/Escape, focus return, viewport scrolling, light/dark themes, add-and-close and guest/idle clearing are supported. Built assets updated; existing services need no restart.
- Validation: 19 affected browser tests passed; final customer/staff journey passed again after CSS cleanup, including four popup viewports and light/dark accessibility checks. Frontend 21 tests, build, lint, format and changed Python lint passed. All ordering checks used isolated fixtures. [Evidence](evals/product-popup.md).
- Popup follow-up: hid the category label, changed the quantity prompt to localized `Số lượng` / `Quantity`, then removed the back button per user request. The close control remains.

## On-demand voice — 2026-10-28

- Removed idle native voice preparation at startup, candidate presence and guest teardown. Local Fusion warmup remains. Greeting is sent once after native voice and Fusion are ready, with generation checks; no early greeting on connection failure or guest exit. Native connection attempt timeout is 20 seconds with retries while a guest remains active.
- API restarted when status showed no active guest; initial new status showed no active or prepared voice call. Both API and Visual were later observed stopped for an undetermined reason. Start the kiosk and reload the frontend. Isolated unit/browser and frontend checks, limits and quota measurement caveat: [evidence](evals/idle-voice-on-demand.md).

## Camera source and departure — 2026-10-28

- Pinned the explicit kiosk/device source, removed browser fallback to an unselected camera, and rejected stale results from the previous camera. Manual guests now end on departure/sensor-loss like automatic guests; ending starts native teardown and clears the active guest state.
- Root suite 300 passed; focused Visual 39 passed; browser subset 11 passed. Wider Visual environment limitations and runtime activation state: [evidence](evals/camera-source-and-departure.md).
- After an active-customer check deferred restart, the user explicitly authorized interrupting the test session. Both owned services were restarted and checked listening; final status was idle with no active/prepared voice. Reload the browser to receive the camera capture changes.

## Kiosk media continuity — 2026-10-30

- Deployed short-gap AudioWorklet recovery, video-only Ditto negotiation, complete timestamped pose trajectories, overlap fusion, packet-gap handling and upstream mutation isolation. The native voice path remains independent; legacy engines retain their media negotiation.
- Persisted a 0.8 GPU-path work-time budget in the avatar manifest/launcher. Avatar-only tests sampled GPU utilization 85.54% → 68.62%; generated frames 10.2 → 8.4/s; changed-expression frames 7.0 → 7.4/s. RTP remains 12 FPS including repeats. These are short synthetic runs, not live Fusion/acoustic acceptance.
- 58 focused Python tests, 37 frontend tests, frontend build/lint and touched-file Python/TypeScript checks passed. Actual GPU/browser speech, wave, interruption and reconnect regression passed. Cold-start capability refresh has its own regression test. Managed visual/avatar/API ports 9877/8010/8080 are ready; final state has no active guest.
- Original lip/tooth appearance is still unaccepted. A controlled 5/10/20/50-step comparison did not restore source anatomy; no higher-step runtime is deployed. Measurements, artifacts, remaining limits and the unrelated existing frontend format failure: [evidence](evals/kiosk-media-continuity-2026-10-30.md).

## Avatar state appearance — 2026-10-30

- Reproduced the state mismatch: sharp poster/idle were from the standing clip; speech used differently lit `123_…`. Selected the existing standing clip as the common non-gesture source, preserving the preferred poster. Poster/source RGB MAE 20.17 → 0.009/255.
- Replaced broad neural face putback with landmark-aligned mouth/lower-jaw composition. Original eyes, hair, skin, clothing and background remain unchanged outside that region. Registration reuses its existing landmark pass. Idle and speech share one source/frame clock.
- 69 focused tests passed, including red/green pixel-preservation and frame-clock regressions; changed Python files pass Ruff. Actual-model comparison across nine cases: measured upper-face RGB difference 4.06 → 0/255 before encoding.
- Managed services are running with the new source/compositor. Browser smoke failed during overlapping runtime use and is not claimed passing; real voice was subsequently confirmed active, so further GPU/peer tests were deferred. Generated lip/tooth anatomy remains a separate limitation. [Evidence and comparisons](evals/avatar-state-appearance.md).

## Continuous avatar presentation — 2026-10-31

- Separated 24 FPS source presentation from the GPU mouth worker, removing the whole-body hold during PCM gaps. Mouth textures follow current source landmarks. Short positive-affine transitions use one texture; an earlier dense-flow crossfade that produced tooth fragments was rejected.
- Actual decoded RTC cadence is 23.995–24.026 FPS across speech, gap, resumed speech and waving. Interval p95 43.74–44.63 ms; maximum 46.60 ms; 305 recorded frames with zero recording drops. Neural rendering remains 8.6 FPS, distinct from source presentation and geometric transitions.
- 79 focused tests and changed-file Ruff checks pass. Final isolated GPU/browser speech, wave, interrupt and reconnect regression passes in 34.66 s. The native audio path is unchanged. Ditto/budget 0.8 are retained; manifest FPS metadata is 24.
- [Measured evidence and actual preview](evals/avatar-smooth-presentation.md). Subjective mouth naturalness, original tooth anatomy and physical acoustic synchronization remain separate acceptance items.
- Final activation: owned ports 9877/8010/8080 listening; Ditto ready, video-only, no engine error, 24 FPS presentation/publishing, budget 0.8 and no active guest. Exclusive test server 8011 stopped.

## Neural throughput and original resting smile — 2026-10-31

- Restore the actual source smile after 280 ms without voiced assistant PCM. Silent packets skip neutral inference; resumed speech cannot flash the old final mouth. The source presenter continues at 24 FPS.
- Prepared `tensorrt-mouth` keeps original weights, full 512px coordinates and full-frame normalization statistics, with a dedicated GPU stream and per-call conditioning reuse. The partial final decoder supplies only pixels actually used by the compositor. Every one of 383 source/gesture regions and source identity is validated before use.
- Actual RTX 3060/decoded RTC: 15.6 generated mouth FPS in speech, 16.0 while waving, received video 23.982–24.027 FPS, p95 intervals at most 44.60 ms; 476 frames recorded without drops. Changed-pose rates differ (8.8 speech, 15.4 wave); these are not 24 neural FPS or guaranteed 15 distinct expressions for every phrase.
- Current-weight displayed-mouth checks pass unchanged RGB255 error limits across five inputs and all 383 source regions. The original unmasked-rectangle comparison remains failed and is not called full-face equivalence. The selected backend has a narrower source-compositor contract and rejects changed/uncovered source clips.
- 110 focused Python tests, 26 frontend tests, touched-file Ruff and actual GPU/browser regression pass (34.76 s). Profile budget changes from 0.8 to 1.0; isolated GPU samples averaged 69.90%, max 91%, peak 4,098 MiB. Live Fusion/acoustic quality is outside this measurement. [Evidence, preview, cache preparation and rollback](evals/avatar-neural-throughput.md).
- Activated the validated profile: managed Visual 9877, avatar 8010 and API 8080 listen; avatar/API ready, video-only, no engine error, source mouth while resting and no active guest. Test port 8011 is closed. Verified the preparation guard rejects running services before GPU imports.

## Bounded mouth opening — 2026-10-31

The user clarified: preserve the standing avatar’s warm face/color; correct excessive opening. Source-switch and original-pixel retrieval prototypes were rejected and never deployed. A smooth vertical lip-displacement limit is now enabled at 0.035, preserving small motion and lateral smile movement. Controlled maximum aperture decreased 24.3%; upper-face pixels unchanged. 72 focused tests and Ruff pass. Actual WebRTC receives ~24 FPS without recorder drops, but two runs generated only 14.2–14.6 neural FPS and failed the 15 FPS gate. Naturalness acceptance is pending; do not call the overall avatar quality/FPS objective complete. Evidence and rollback: [opening-limit evaluation](evals/avatar-opening-limit.md).

## Browser 2D avatar option — 2026-10-31

- Added saved Settings 3D/2D choice with microphone-off switching; 3D remains default.
- Browser rig uses the exact supplied art, output-driven mouth, blinking and small head movement.
  2D skips Ditto transport/inference and preserves native voice/Fusion.
- RTX3060 hardware run: ~60.1 draw FPS, p95 intervals18.4–18.5ms; preview recorded separately.
  Seven GPU browser cases and42 frontend tests pass. Full Python verification has missing
  dependencies and one reproduced audio-gap failure; naturalness/acoustic sync remain unaccepted.
- No managed processes started. [Evidence, preview, commands and limits](evals/browser-2d-avatar.md).

## 2D body and mouth correction — 2026-10-31

- User feedback: V1 mouth too subtle and hands/head lacked reference motion. Updated2D to
  the new screenshot/clip character, silent source body loop and frame-aligned live mouth atlas.
- Body24 FPS, browser drawing ~60 FPS on RTX3060; stronger quiet-speech articulation.
  Source feet are outside the frame; this is a video-body/live-mouth hybrid.
- Fixed a bright mouth-skin halo and invalid-metadata fallback; actual pixel tests check
  arm/head motion and conceal the prerecorded mouth during silence.13 GPU browser cases
  and44 frontend tests pass; build/lint/format pass. No managed processes started.
- [Before/after, final preview, measurements and remaining limits](evals/browser-2d-motion.md).

## 2D lip-sync shape correction — 2026-10-31

- User rejected the mouth. Timing/saturation were measured and excluded; causes were a
  crossfaded three-frame loudness mouth and scale tied to the hidden source mouth.
- Now eight whole source mouth shapes selected by loudness and vowel tone, 90 ms hold,
  eye-based scale and a nose-anchored center, so a closed mouth stops following the
  hidden prerecorded speech. Not phoneme recognition. Human acceptance pending; no managed
  processes started. [Evidence](evals/browser-2d-motion.md).

## Layered 2D rig face trial — 2026-10-31

- User rejected the pasted mouth and approved a one-mesh rig. Design and plan:
  `docs/superpowers/specs/2026-10-31-layered-2d-rig-design.md`,
  `docs/superpowers/plans/2026-10-31-layered-2d-rig.md`.
- Standalone trial in `output/avatar-quality-review/rig-trial/`, built by
  `scripts/prepare_2d_rig.py`: one head mesh with mouth targets measured from clip frames.
- First review rejected the static body, joined hair and blended eyes. Added breathing, hair
  springs, open-hands frames 162–180 and the clip's whole blink drawings (124, 125, 127).
- RTX3060 Chromium, Maple fixture: 60.1 FPS, interval p95 16.7 ms, mouth closed 67 ms after
  interruption. Correction round 1 of 2 awaits review; kiosk code and services are unchanged.
- User rejected the hand-driven rig as robotic and required the sample clip's look. New standalone
  trial `output/avatar-quality-review/clip-trial/`, built by `scripts/prepare_2d_clip.py`: the clip
  plays unchanged except a soft lower-face region from closed-mouth frame 212, carried by each
  frame's head pose and warped from assistant output. Landmarks understate the drawn open mouth, so
  squeezing the source lips shut failed. Source motion is 24 FPS inside a 60 FPS canvas. Awaits review.

## Ready-made VRM staff character trial — 2026-10-31

- User rejected the clip hybrid and declined paid art. Trial in
  `output/avatar-quality-review/vrm-trial/`: CC0-labelled VRoid sample Vivi with three-vrm, outfit
  repainted by `scripts/prepare_vrm_outfit.py`, skeletal clasped/open hands and audio mouth shapes.
- Vivi's file metadata states CC0/commercial Allow, but it came from a GitHub mirror; the official
  VRoid conditions page was unreachable. 60.1 FPS on RTX3060. Awaits review; kiosk is unchanged.


## Kiosk sidebar navigation — 2026-10-31

- Added overlay drawer at every viewport, initially closed, with hamburger/close/Escape/backdrop and Menu, Cart, Payment/QR, Placed orders destinations. Progress moved into the sidebar; touch and existing agent view events share navigation state.
- Current-QR viewing stays read-only. Empty QR leaves checkout disabled; errors remain visible in the drawer; menu restores focus and new guest state clears previous results. Table selector stays above the overlay.
- 53 frontend tests, 39 focused Python/browser tests, production build, frontend lint and touched-file format/Ruff checks pass. Full frontend formatting still flags unrelated VirtualKeyboard.tsx.
- API reloaded only after idle/no-microphone check, with existing environment preserved. Visual/avatar stayed running; API health ok and no guest active. Reload browser tabs. No real orders/payments/printing during tests; live spoken intent selection remains unmeasured.
- [Evidence and screenshots](evals/kiosk-navigation.md).

- Sidebar layout follow-up: moved hamburger into the right header action group after Settings/Order status. Drawer/backdrop and checkout dock now share a safe-area-aware height variable so their bottom boundary meets on desktop and mobile. Frontend rebuilt.

## 2D character work stopped — 2026-10-31

- User rejected the clip hybrid, the Vivi VRM trial and a TalkingHead trial, and work stopped by
  agreement. None is accepted. The TalkingHead trial was deleted at the user's request. Remaining
  trials stay under `output/avatar-quality-review/` (`rig-trial`, `clip-trial`, `vrm-trial`).
- Kiosk 2D still holds the unaccepted eight-shape mouth from earlier today, and the output analyser
  remains 1024 samples for both modes. Default remains 3D. Services were not started.


## Empty-screen guest reset loop — 2026-10-31

- Reproduced repeated POST /api/sessions from an untouched screen every 120 seconds. This is a guest bootstrap/reset loop; no application location.reload call was found.
- Start the touch idle countdown only after user interaction. Reset clears the interaction marker, so an expired guest is replaced once and the untouched screen stays stable. Existing 90-second warning and 120-second expiry remain for an interacted guest.
- Browser regression failed before the fix (two sessions on untouched screen), then passed. Five focused navigation/idle tests pass; production build and frontend lint pass. Actual full-document reload reported by the user remains distinct from this reproduced reset behavior.

## Ditto talking head on the sample clip — 2026-11-01

- User asked for a talking head instead of lip-sync, with hands and body from the sample clip, and
  freed the GPU. Offline Ditto with the clip as source video and Maple audio produced
  `output/avatar-quality-review/ditto-head/first.mp4`: first run on this anime art, 81 frames.
- Face, including mouth, comes from one generated image; hands and body stay the clip's. Awaits
  review. Offline only: streaming speed, silence and interruption are not yet tested.
- Streaming trial with `stream_pipeline_online.py`, PyTorch and 5 steps at full 1080×1920: 180 of
  237 frames in 31.7 s, about 5.7 FPS, so not live-capable. Mouth still open inside the silent gap,
  though the missing frames leave alignment unproven. Next candidate is the existing live path
  with `renderer_backend: tensorrt` and a closed-mouth idle range; not yet tried on this clip.

## 2D cancelled, 3D only — 2026-11-01

- User cancelled the anime 2D character and chose to keep the running 3D avatar at 24 FPS.
- Removed the 2D setting, `Avatar2D`, renderer, assets, browser test and preparation scripts from the
  kiosk; they are preserved in `output/avatar-quality-review/cancelled-2d/`. The shared output
  analyser is back to 256 samples. Frontend 43 tests, lint and build pass; `format:check` was not rerun.
- The 3D profile and Ditto path were not changed. Services are stopped and the rebuilt UI is not
  yet served. Microphone error seen by the user is not diagnosed: the message is a catch-all.

## 3D lip shape versus sample clip — 2026-11-01

- User reported lips too large and long against `Tạo_video_chân_thực_cô_0e3fdbe0_1080p.mp4`. Live 3D
  on isolated port 8011: at small openings its lip width stays near 0.62–0.65 eye widths while the
  sample narrows to 0.47–0.56, and it opens to about 0.15 versus 0.24.
- Tried and reverted: a lateral widening limit and a speech smile relax of 12–25%. Width barely
  moved and the upper lip thickened. No 3D code or profile changed. Captures: `output/avatar-quality-review/lip-width/`.

## 3D source switch trial (sample clip) — 2026-11-01

- User accepted the face and color of `Tạo_video_chân_thực_cô_0e3fdbe0_1080p.mp4` as the 3D source.
  Isolated port 8011, `tensorrt-mouth`, clip as source: ready, no engine error. Mouth cache prepared and
  passed its accuracy checks. At small openings lip width is 0.55 (sample 0.56, old source 0.65).
- The live kiosk was not changed. `.runtime/ditto-trt-roi.json` was restored byte-for-byte from
  `.runtime/backup-source-switch-2026-11-01/`; the new manifest is kept in
  `output/avatar-quality-review/source-switch-sample/`. Switching the real kiosk also needs the 3D
  asset rebuild, a new poster and a decision about the wave clip, which still shows the old person.
  Awaiting user review of `new-source-3d.mp4`.
- User rejected the trial video: lips, chin and mouth look distorted. Landmark jaw and cheek widths
  match the sample, so the fault is local to the generated mouth. Absolute expression mode and no
  opening limit did not help. 20 sampling steps reduced pouting but lips stay softer and heavier
  than the sample. The live kiosk and `.runtime/ditto-trt-roi.json` remain on the old source.
- 20 steps on TensorRT dropped generation from 137 to 79 frames over the same speech. Offline whole-face
  Ditto (`full-face.mp4`, 50 steps) looks sharper with no mouth seam but opens wider than the sample;
  it is not real-time. Awaiting the user's choice; nothing deployed.
- User confirmed whole-face output has no distortion but opens too wide. Closed source lips alone did
  nothing; vertical lip compression 0.6 helped; both with 0.5 gave aperture p95 0.237 and max 0.284
  against 0.279/0.348 before and sample 0.196/0.24. Offline `full-face-both0.5.mp4` awaits review.

## 3D source switched to the sample clip — 2026-11-01

- User approved the whole-face result and asked to apply it. `.runtime/trend-avatar.json` now uses
  `Tạo_video_chân_thực_cô_0e3fdbe0_1080p.mp4`, `renderer_backend: tensorrt`, `composite: lower-face`.
  Previous profile: `.runtime/trend-avatar.before-source-switch.json`; earlier poster and manifests:
  `.runtime/backup-source-switch-2026-11-01/`. Poster replaced and frontend rebuilt.
- `--composite full-face` replaced an earlier lower-face composite that the user rejected as still
  distorted. Each generated face is pasted by Ditto's own putback on the exact source frame it was
  made from, with no interpolation. A closed mouth per source frame is rendered at startup, about 12 s.
- Isolated and launcher runs: 23.9 presented FPS, about 13 generated FPS during speech, render about
  52 ms, 4.1 GB GPU, ready in 47 s, no engine error. RTP epoch check passed. The waving clip stays the
  previous person by user decision. Live Fusion, acoustic sync and Vietnamese accuracy are unmeasured.
- Pursed lips: two causes confirmed by measurement and rendered comparison. Each frame's own lips
  were the anchor, and 12 of 50 "closed" clip frames are pursed, so silent lips moved (width 0.47-0.61,
  now 0.54-0.61); full-face now uses one shared closed shape. Each motion window also restarted from
  clip frame 0; it now continues from the previous window as upstream does, cast to the source dtype so
  compiled sampling does not recompile. Motion 22 ms, render 52 ms, 85 faces over the fixture.
- Not accepted yet: some frames of the first phrase after start-up still purse; the cause is not
  established. Speech shows about 13 new source-paired frames per second.
- Resting mouth: lips moved in silence because each rest face inherited its source frame's mouth
  (width correlation 0.67). Taking the whole face from a calm frame fixed that but put that frame's
  hair and collar on the current frame, which the user caught. Rest now uses the current frame's own
  face with only a feathered mouth area from the nearest calm closed frame (`blend_rest_mouth`).
  Correlation 0.01; collar and hair visually clean across eight checked frames.
- The source clip is someone speaking, so her body kept gesturing through silence. In full-face mode
  the clip clock now runs at 0.3 speed in silence, integrated so it never jumps, and resting resumes
  from the frame on screen. This departs from the clip's own timing; set `SILENT_CLIP_RATE` to 1 to
  undo it. Slow playback steps at about 7 source frames per second. Acceptance pending.
- Stable baseline, chosen after the user asked to stop chasing bugs: `.runtime/trend-avatar.json` now uses
  `.runtime/trend-closed-source.mp4`, a closed-mouth rebuild of the clip, with `tensorrt-mouth`, `composite:
  mouth` and `closed_source: true`. Body stays at the 24 FPS clock during speech; silence shows the
  closed clip at 0.5 speed. The launcher run used speed 0.3; 0.5 passed tests but was not rerun live.
- Launcher: ready in 36 s, no engine error, 141 faces, render 47 ms, motion 22 ms. Opening p95 0.131.
  RTP epoch check passed. Previous profile: `.runtime/trend-avatar.before-closed-source.json`; earlier
  mouth manifest in `.runtime/backup-source-switch-2026-11-01/`. Full kiosk, acoustic sync and Vietnamese
  accuracy are unmeasured. User acceptance is pending; other defects are deferred by the user.

## 3D returned to the original source — 2026-11-02

- User rejected every switched source as distorted and skewed, including the closed-mouth baseline.
  Restored the original profile, poster and cache manifests from `.runtime/backup-source-switch-2026-11-01/`:
  `Female_staff_member_standing_3128c196.mp4`, `tensorrt-mouth`, opening limit 0.035.
- Launcher: ready in 36 s, no engine error, RTP epoch check passed. The large-lip complaint is open again.
  Engine options `full-face` and `closed_source` remain in code but are off in this profile. Trials are kept
  as `.runtime/trend-avatar.closed-source-trial.json`, `.runtime/ditto-trt-roi.closed-source-trial.json`
  and `output/avatar-quality-review/source-switch-sample/`.
- Correction the same day: the user requires the `Tạo_video…` clip and a real Ditto talking head, not the
  standing clip. Profile now: `.runtime/trend-closed-source.mp4` (closed-mouth rebuild of that clip),
  `tensorrt`, `composite: full-face`, `closed_source`, opening limit 0.06. The clip advances at a steady
  0.55 speed in speech and silence so generated faces do not skip frames. Launcher: ready in 47 s, no
  engine error, opening p95 0.187 (sample 0.196), RTP epoch check passed. User acceptance is pending.
- Jerk diagnosis: only 38 of 85 generated faces had a new pose. Poses arrive every 160 ms and carry 80 ms
  of audio context, but were requested only 160 ms behind received audio, so the mouth held and jumped.
  `presentation_lead_ms: 360` in the profile keeps requests inside available poses, at the cost of a
  larger mouth delay behind audio. 80 ms stride reached 100% but dropped output to 64 faces.
- Launcher with lead 360: 81 of 83 faces have a new pose, no engine error, RTP epoch check passed. Earlier
  previews kept every second received frame, so they looked jerkier than the 24 FPS stream; use
  `talking-head-24fps.mp4`. Mouth delay behind audio grew by 200 ms and is unmeasured on real speakers.
  The 24 FPS recording run measured 59 of 85 new poses, against 81 of 83 in the half-frame run. Saving every
  frame may have delayed the test client's audio, but the cause is unverified.



## Catalog-only scrolling — 2026-11-02

- Customer request: scrolling changes the catalog while banner, topbar, assistant and checkout dock keep their positions. The kiosk shell now fits the viewport; menu and category rail have bounded independent scroll regions. Portrait layouts retain the assistant above the menu; short landscape layouts place it beside the menu. Fullscreen idle presentation stays unchanged.
- Scroll-to-top now targets the catalog region and respects reduced motion. Removed the old whole-page checkout scroll.
- Reproduced the missing independent scroll region before the fix. Three new browser regressions pass (1440×900, 375×812, 667×375), including stable shell positions and catalog scroll-to-top. Five navigation/idle-reset tests and five assistant lifecycle tests pass. The lifecycle tests were updated from obsolete always-visible-cart and old add-button expectations.
- Frontend 43 tests, lint, production build and changed-file formatting checks pass. Screenshots: output/kiosk-navigation/fixed-scroll-*.png. No managed services restarted.

## Talking head verdict on `talking-head-24fps.mp4` — 2026-11-02

- User verdict: still jerky; pursed lips; head and body do not match; distorted (méo). Not accepted. The six
  user screenshots were located in the clip (match 0.96-0.997): frames 246, 80, 38, 30, 28, 28. Pursed frame
  246 is at 10.29 s, the end of the clip. No code, profile or service changed; no GPU used.
- Jerk: about 14 new pictures/s in the 24 FPS stream (147 of 247 frame steps changed); the rest repeat. The
  body is tied to the face's source frame, so the whole person steps. GPU limit, as agreed: render alone is
  52 ms (about 19/s) against Ditto's 25. Stop tuning this.
- Head versus body is not a wrong-frame fault: head and body match the same source frame (mean difference
  0.37 frames) and neck geometry is unchanged. Sharpness is what differs. Laplacian variance, face/collar:
  original 0.82, accepted offline 0.57, closed source 0.63, live 0.45; neck/collar 0.74, 0.42, 0.52, 0.37.
  Measured on captured video, so compression contributes. The live face passes through Ditto twice: once in
  the closed rebuild, once live. Whether a single pass fixes the complaint is untested.
- `full-face-steps5.mp4` matches the accepted offline sharpness (face 180 vs 182), so 5 sampling steps are not
  the cause. Accepted offline clip used the 1080p original and one pass; live uses the 720p rebuild.
- Méo frames 28-30 show half-closed eyes that also exist in the original clip, plus a generated open mouth.
  Cause not established.
- One-pass trial, port 8011, profile unchanged. Only the source differs: `Tạo_video…` versus the closed rebuild.
  Same tool, lossless capture, frames held in memory. Both: 24.0 FPS, no engine error, 83 faces, 81 new poses,
  render 52 ms. Face/collar 0.47 closed, 0.62 original; neck/collar 0.50, 0.62; face detail +36%. The bare mouth
  stays closed in the checked silence frames. Pursed shapes remain in both, and the clip's blinks stay visible.
- Three in-memory runs all gave 81/83 new poses, so the earlier 59/85 fits capture I/O. Corrects "about 14 new
  pictures/s" above: that used a threshold on compressed video; source-frame steps and health give about 13/s.
- Awaiting review: `original-one-pass.mp4`, `closed-vs-original.mp4` (left closed, right original). Audio muxed
  afterwards, so do not judge sync. Services stopped.
- User review of `closed-vs-original.mp4`: less méo; head and body still mismatch; new complaint, lips tilted
  unlike the sample. Screenshot pixels match the left (closed) side better (0.97-0.99 vs 0.91-0.97), so these
  complaints may not apply to the right side. Left and right are not on the same source frame at a given time.
- Against the same sample frame, chosen by matching the body: chin lateral shift about 0.005 eye widths in both,
  so no geometric head-body offset was found. Lip width ratio in speech 0.856 closed, 1.029 original. Lip tilt
  +0.83° closed, +0.34° original. Chin-to-neck lightness difference 5.7 closed, 13.9 original, 12.0 sample.
  The head-body complaint is not explained by these measures. Live profile unchanged, still closed source.
- Caveat: the two runs covered different clip ranges (closed 158-238, original 10-140) because the clip clock
  runs from server start. All closed-versus-original figures above, sharpness included, therefore also compare
  different clip segments; a same-range rerun is needed for a clean result. Speech frames with lip width under
  0.85 of the sample: 85/158 closed, 12/158 original; lip tilt over 1.5° off: 51 and 19.
- User rejected the result strongly: neck looks broken, heavy méo, asked whether Ditto is really used. Live is
  Ditto, but not the accepted offline form: exp only, `relative_d=False`, own `calibrate_expression`, shared
  closed anchor and opening limit on top. Suspect, unproven: the shared closed anchor removes the clip's smile.


## Checkout dock cart preview — 2026-11-02

- Reworked the full-width dock using the requested KFC reference: cart icon at left, horizontal cart item preview and subtotal above, rounded cancel and red checkout actions below. The existing cart and checkout flows remain connected.
- Built frontend; 43 frontend tests and lint passed. Eight navigation/menu-scroll tests passed; product name, quantity and subtotal were then checked in the browser at all three navigation widths. Mobile preview: output/kiosk-navigation/dock-cart-375.png. Checks use fixture orders; no live merchant order or payment.

## Plain Ditto trial — 2026-11-02

- Added `plain_ditto` / `--plain-ditto`, default off, trial only: upstream relative drive, source keypoint smoothing
  (13 frames), no `calibrate_expression`, no shared closed anchor, no opening limit. Still 5 steps, clip rate 0.55
  and no driving smoothing. `.runtime/trend-avatar.json` unchanged. Pre-change copies:
  `.runtime/ditto_realtime.before-plain-ditto.py`, `.runtime/ditto_server.before-plain-ditto.py`. 64 focused tests
  pass, Ruff clean; full suite not rerun.
- Port 8011, original clip, aligned start (clip 10-139, same range as the earlier original run). 24 FPS, no engine
  error, 82 faces, 81 new poses. Opening p95 0.346 against sample 0.192 and layered 0.187, so about twice too wide.
  Lip tilt worsened: +1.12°, 73/158 frames over 1.5° (layered +0.34°, 19). Narrow-lip frames 8/158 (layered 12).
  Tilt therefore comes with Ditto's own motion and grows with opening, not from the kiosk layers. Sharpness about
  equal. Visually fewer pursed shapes and a clearer mouth; the two offline complaints about wide opening apply.
- Review: `plain-ditto.mp4`, `sample-original-plain.png` (sample, layered, plain). Candidate next: plain plus only
  the 0.5 lip compression of the accepted offline clip. Not tried. Services stopped.
- User: opening too wide, and a talking head must not be mouth only. Added trial flags, default off, `--lip-factor`
  (accepted offline recipe: `closed_lip_shape` on all source frames, `compress_lips`) and `--drive-head` (audio pose
  added to the clip's). Pre-change copies `.runtime/*.before-drive-head.py`. 76 focused tests pass, Ruff clean.
- Trial A lip 0.5: opening p95 0.255 (sample 0.192, accepted offline 0.237), width ratio 0.994, lip tilt +1.24°, 65/158
  over 1.5°. Trial B adds head: p95 0.274, tilt +0.77°, 39/158, head movement sd about 1.6-2.5 times A. Both 24 FPS, no
  engine error, about 82 faces. Rest mouth stays closed in the checked frames. Neck not assessed. Clips
  `trial-A-mouth.mp4`, `trial-B-head.mp4`, still `sample-A-B.png`. Port 8011 fixture only; profile unchanged.
- User objected to patching without a definition of done. Acceptance criteria proposed; no further tuning until agreed.
- User asked that Ditto keep running through silence. Added `--ditto-silence`, default off: pads the audio clock, keeps
  generating until guest reset, fades lips with upstream `vad_alpha` timed to the displayed pose. 86 focused tests pass.
  Trial D, no packets in silence: 24 FPS, no engine error, 148 faces in 10 s (about 15/s), GPU work fraction near 0.98.
  Voice level reached 0 in silence, but the mouth still moved: open 0.113 against 0.006 for prepared rest faces.
- Root cause, measured: in silence the face reproduces the clip's own mouth pixels (open mean 0.113 vs clip 0.113,
  correlation 0.99). Ditto warps source pixels and the clip's person is speaking; replacing lip keypoints in `x_s` does
  not change pixels. Speech mouth also correlates 0.88 with the clip's own mouth in this trial, so one-pass results
  largely show the clip's speech rather than the audio. Earlier "closer to the sample" readings of original-source
  trials are explained by this and do not show sync. The closed rebuild exists for this reason; its cost is softness.
- Proposed, not tried: rebuild the closed source at higher quality, keeping original pixels outside a feathered mouth
  area, then run Ditto whole-face live on it. Clips `trial-D-silence-fade.mp4`, `silence-vs-clip.png`. Profile unchanged.

## Mouth-only closed source trial — 2026-11-02

- `.runtime/trend-closed-source-v2.mp4`, 1080p: original clip pixels with only a feathered lip-and-chin area from the closed
  rebuild, colour-matched to the surrounding ring. Mask about 0.65% of the frame. Mouth closed on all 239 frames
  (open mean 0.004, original 0.093). Eyes/collar sharpness 0.81, equal to the original (old rebuild 0.54); neck/collar
  0.61 (original 0.78, old rebuild 0.39). No seam seen in four checked frames. Builder is scratch only, not in the repo.
- Live on it, port 8011, `--plain-ditto --drive-head --ditto-silence`, no packets in silence. Lip factor 0.5: opening
  p95 0.121, too small. Lip factor 0.8: p95 0.165, max 0.210 (sample 0.192, 0.238). Both about 15 faces/s, 24 FPS, no engine
  error. Silence open 0.003. Correlation with the clip's mouth 0.20 at 0.8 (0.88 before); with voice energy 0.52 at about
  625 ms lag (0.15 before). The lag is a coarse estimate, and points to a mouth well behind audio; not measured on
  speakers. Output eyes/collar 0.49, neck/collar 0.35, so the live pass still softens head and neck.
- Review: `trial-V2-0.8.mp4`, `trial-V2-0.8.png`. `.runtime/trend-avatar.json` unchanged; services stopped.

## V2 rejected: distortion, neck seam and pursed lips — 2026-11-02

- User rejects V2 throughout the clip: méo, gãy cổ, môi chu, poor quality despite near-full GPU use.
  V2 is not accepted and was never promoted. No further GPU render or runtime code change in this review.
- Located all eight supplied crops in the existing output (NCC 0.966–0.986; localization scores, not
  quality/confidence percentages). Frames 242, 37, 129, 10, 129, 37, 22, 37; clothing-matched source frames
  141, 27, 78, 13, 78, 27, 19, 27. Three-stage images show lower-face changes already in V2 source,
  followed by additional softness and a neck blend discontinuity in the live pass. The closure mask included
  the chin, so claiming untouched original pixels outside the mouth was too broad.
- Code audit: head drive is added to the video's moving pose while putback keeps the original frame's affine
  transform/mask and body. This is a structural mismatch needing isolation; this review does not prove that
  head drive alone causes all distortion. CPU evidence cannot separate pose, neural renderer and compositing.
- Withdraw prior claims of synced/first-correct speech based on audio-energy correlation. Aperture thresholds
  do not establish face quality. GPU throughput does not explain away neck seams or distortion. No accepted
  real-time visual baseline exists. Do not continue V2 by merely changing opening factors.
- Evidence and reproduction: [V2 rejection report](evals/ditto-v2-rejection.md),
  `output/avatar-quality-review/v2-rejection/`. Managed services and port 8011 remain stopped; profile still uses
  `.runtime/trend-closed-source.mp4`. The original chosen identity and accepted offline reference are preserved.

## Original-identity whole-face repair — 2026-11-02

- User requested an actual fix. Replaced the V2 rebuild with one real closed frame (frame 0) of the approved
  original clip as the fixed identity. `avatar_whole_face.py` retargets full expressions to the current head
  pose, aligns the facial contour and blends the whole face inside the original outline. Neck, hair and
  collar remain original pixels before stream encoding. This is full-face synthesis, including eyes and cheeks.
- Added `reference_frame` / `--reference-frame`; the mode keeps source head/body pose rather than adding
  independent head rotation, continues generating during silence and starts each motion window from the
  same identity condition. Same-input diagnostics showed predicted-condition feedback changed the smile
  across repeated utterances. The old chaining path remains unchanged for other profiles.
- Corrected a performance regression in the initial implementation: alignment now runs on the presenter,
  once per new face, in parallel with GPU rendering. Sparse remapping/ROI blending replace repeated full-frame
  warps. The final fixture captures 238 frames at about 24 encoded FPS, ~146 generated faces in 9.9 s, no engine
  error. This still means about 15 actual neural faces/s, not 24. Physical speaker sync remains unverified.
- Selected profile now uses the original clip, `reference_frame: 0`, `lip_factor: 0.5`, `closed_source: false`;
  original-frame posters updated in public and served static directories. Prior profile/posters/existing code
  backed up in `.runtime/backup-face-neck-fix/`. Services and trial server stopped after recording.
- Focused regression suite passes; full mixed-environment run: 567 passed, 29 failed, 4 skipped. Two MCP failures
  pass under the backend interpreter. Remaining UI/paused-avatar-audio browser failures are recorded, not
  claimed fixed or proven pre-existing. See [repair report](evals/ditto-face-neck-fix.md) and evidence in
  `output/avatar-quality-review/face-neck-fix/`. Human visual acceptance is still pending; no claim that all
  distorted/pursed shapes have been eliminated.
- Final focused count: 126 passing tests. Selected preset verified through the real launcher; both posters
  match original frame 0. Final live: 238 frames at 24 FPS encoded, 146 generated faces (~14.8/s), no engine
  error. Neck RGB difference against matched original drops 8.20→1.95 (includes encoding). Speech opening
  p95/max 0.139/0.161, quiet mean 0.006. Mouth tilt remains unresolved (absolute p95 4.38°, rejected V2 2.46°);
  pursed frames remain. This is a face/neck repair baseline, not a claim all visual defects are fixed.

## Fixed-frame appearance rejected; restore per-frame source identity — 2026-11-02

- User rejects the fixed-frame repair throughout the clip: changed face shape and viewing angle, asks whether
  output was reviewed. Contact sheets had been viewed, but the assessment was wrong; tests/neck metrics were
  allowed to substitute for appearance acceptance. That result is rejected, not a stable accepted base.
- Same-frame/same-drive controls showed filtering full-expression displacement alone did not correct the
  fixed appearance/pose transfer. Removed frame-zero appearance-feature reuse, the all-expression bypass,
  and custom face-outline/lip warping. The rejected implementation/tests/profile are preserved under
  `.runtime/backup-rejected-reference/`.
- Prepare only source lip pixels using a real closed mouth at source frame 0; leave eyes/nose/chin/neck
  untouched at source preparation. Extract both geometry and features from that same prepared crop.
  Render the current frame's own pair through Ditto's normal stitch, with protected non-lip anatomy.
  The decoder still produces the complete face. No source mouth pixels are overlaid in live output.
- Source video assets were concurrently moved into `output/`. Updated the selected source path to the
  relocated approved original (1080p, 239 frames, 24 FPS), and added the relocated wave lookup; no identity
  change. Profile's `reference_frame: 0` now denotes only the mouth donor during source registration.
- Actual server trial: 238 received/encoded frames, ~24 FPS, 148 generated faces (~15/s), no engine error.
  Viewed all 238 decoded frames in six numbered sheets, plus matched original/rejected/current comparisons.
  The conspicuously different fixed-frame viewing angle is absent in that inspection. Some pursed shapes
  remain (e.g. 52–55, 176–179); visual acceptance remains the user's. No acoustic sync claim.
- 129 focused tests pass, including source-pixel scope, encoder restoration and current-frame feature/geometry
  pairing. Ruff passes. Prior full-suite browser/audio failures remain unclaimed. Evidence and rollback:
  [per-frame source report](evals/ditto-own-frame-repair.md), `output/avatar-quality-review/own-frame-repair/`.
  Services and GPU trial server are stopped.

## No GPU inference in silence — 2026-11-02

- User: silence must stay off the GPU (prepared rest faces, no Ditto inference); Ditto-in-silence is not wanted.
  `reference_frame` had forced `ditto_silence` on, so the live profile generated through silence. It now sets only
  `plain_ditto`; `--ditto-silence` remains an explicit option. Tests first: 2 red, then 132 passing across the avatar set,
  Ruff clean. Pre-change copies: `.runtime/ditto_realtime.before-no-silence-gpu.py`, `.runtime/test_ditto_realtime.before-no-silence-gpu.py`.
- Isolated run on 8011 with the profile's flags: 250 frames, 24.0 FPS, no engine error. Generated-face counter stayed at 41
  through the 2.5 s no-packet gap and after the last utterance; whole run 81 generated faces (148 before). Mouth mode
  `source`, rest opening mean 0.006, speech p95 0.139. The 5 s window metrics (`rendered_fps`, `gpu_work_wall_fraction`)
  decay slowly and are not evidence of idle GPU. Startup still renders the rest faces once. Services stopped.
- Visual state is not accepted. User reports every reviewed frame wrong, mismatch between body and head, and asks whether
  Ditto can handle the body. Source: `_paste_face` calls Ditto's `putback`, which warps one 512px face onto the original
  frame; the driven keys are only exp, pitch, yaw, roll, t, scale. Body and hands therefore always come from the clip.
  Three reported frames were located (rest-no-gpu 134 and 178, own-frame 106); against matched source frames the
  difference is confined to lips and jaw edge, none in the body (`rest-no-gpu/user-frames/compare.png`).
- The `/trend/close` 404 after a capture is the known pre-existing exit error. Tools kept in
  `output/avatar-quality-review/rest-no-gpu/` (`run.sh`, `capture.py`, `review_transition.py`, `compare_user_frames.py`).

## Standing rest clip and audio-driven head — 2026-11-02

- User confirmed: silence plays `output/Female_staff_member_standing_3128c196.mp4` (no GPU); speech is whole-face Ditto on
  the `Tạo_video…` clip. The standing clip is therefore allowed as the rest clip only, never as a Ditto source.
  Profile gained `rest_source`, `drive_head: true`, `head_gain: 0.4` (before: `.runtime/backup-rest-clip-head-drive/`).
  New code: `trendcoffee/avatar_rest.py` (ping-pong clip clock, loader, `CrossFade`), `pose_degrees` and `head_drive` in
  `avatar_whole_face.py`, engine/server/launcher options `rest_source`, `drive_head` (now valid with `reference_frame`),
  `head_gain`. 165 focused tests pass (tests written first and seen red). Startup no longer renders rest faces.
  One old test set `_rest_frames` from a removed mechanism; those two lines were dropped, its assertion is unchanged.
- Isolated runs on 8011, 310 frames at 24.0 FPS, no engine error: generated-face counter stays flat in every rest period
  (+0), rest frames equal the standing clip (correlation 1.000), 82 faces over two utterances (148 before).
- Dissolve between the two clips (0.25 s) was rejected after viewing: it shows two heads and two mouths at once
  (frames 46-50, 111-113). Transitions are now a clean cut (`FADE_SECONDS = 0.0`); the dissolve class remains.
- What Ditto's audio model drives (measured on the greeting): head pitch/yaw/roll std 1.7/1.6/0.8 degrees (about ±5),
  small translation and scale; expression mostly lips, with eyes at about a third of the lip amplitude. Blinks,
  winks and smile therefore stay the clip's. Hands and body are the clip's and cannot be driven by Ditto.
- Head drive on the clip's own pose, same source frames, drive off versus on: at gain 1.0 a dark hair wedge at the left
  forehead and face seams appear in every compared frame; at gain 0.4 none in the compared frames or in both full speech
  sheets. At 0.4 the head differs from the clip-only head by only about 0.35 degrees roll and 2-3 px yaw (p95 about 6 px):
  real but faint. A vertical seam across the upper lip is present with drive off too.
- Not done: real guest, microphone, speakers, Fusion; the launcher itself was not started (its command for the profile was
  generated and read). Poster is still the `Tạo_video…` frame, while idle now shows the standing clip.
  Review: `output/avatar-quality-review/rest-no-gpu/review-rest-clip-head04.mp4` (audio muxed afterwards), sheets in
  `head-gain04/`, `forehead-aligned-gain04*.png`. Tools in the same folder. Services stopped.

## Seam and doubled lips: cause found, source changed — 2026-11-02

- User: all ~100 speaking frames show distortion, a double image and no real talking head. Screenshots enlarged: a vertical
  seam from nose to lips and a doubled upper-lip outline. My earlier review missed them (small sheets, and I had called the
  frames clean). The user's earlier guess, "caused by lip/chin", was right.
- Stage dump (source crop, crop after donor lips, Ditto face, composite): the seam is already in the crop after
  `prepare_closed_mouth` pastes frame zero's lips; the original crop has none; the decoder copies it. Same source frames,
  donor-lip preparation versus the pre-closed source: seam and doubled lip contour in the first, absent in the second.
- Change: `closed_source` now skips the donor-lip preparation (`_prepares_source_mouth`); the profile uses
  `.runtime/trend-closed-source-v2.mp4` (original pixels, closed mouth from a feathered lip-and-chin area of the Ditto
  closed rebuild) with `closed_source: true`. Builder kept as `output/avatar-quality-review/rest-no-gpu/build_closed_source_v2.py`;
  a rebuild matches the existing asset pixel for pixel. Previous profile: `.runtime/trend-avatar.before-closed-source-v2.json`.
- Viewed all speaking frames of the final configuration (two sheets) and eight same-frame A/B pairs: no seam, no wedge,
  single lip contour. Rounded "o" lips are frequent (frames 86-90, 215-231); the pursed-lip defect is not fixed.
- Head: 0.7 and 1.0 gain bring back a dark hair wedge at the left brow in the second utterance (source frames about
  130-154, where a bang strand crosses the face oval). Tested and refuted: keeping the clip's forehead and pasting only from
  the brows down did not remove it; that code was reverted. Gain 0.4 is clean, with head motion of only about 2-3 px, so
  this is not yet a visibly moving head. Larger motion needs a paste that follows hair; not built.
- 195 avatar-group tests pass (run under bash; zsh does not word-split a variable of paths). Isolated runs on 8011:
  310 frames, 24 FPS, no engine error, no generation in rest. Launcher not started. Services stopped.
  Review: `output/avatar-quality-review/rest-no-gpu/review-v2-candidate-NOT-selected.mp4` (V2 candidate, not the selected profile), `lower-v2-closed-*.png`, `pair-v2head04-*.png`.
- Correction, same day: I put the V2 source into the profile before reading `docs/evals/ditto-v2-rejection.md`, where the user had
  rejected V2 for a neck/tonal discontinuity and distortion. Checked at the same source frames: with V2 the chin is lighter
  and the neck darker than the original, and the neck band differs from the original by 3.3-3.9 grey levels against 2.1-2.9
  with donor lips (`neck-check.png`). V2 removes the lip seam but brings back the rejected neck defect. The profile is back to
  the donor-lip version (with rest clip and head gain 0.4); V2 is kept as `.runtime/trend-avatar.v2-candidate.json`, not selected.
  No accepted visual baseline exists. The `closed_source` skip in the engine stays (tested); the V2 profile is not in use.
- Fixes tried on the seam, on saved inputs of `prepare_closed_mouth` (CPU, 9 frames, `talking-head-drive/prep_variants.py`):
  Poisson clone with the union mask keeps the seam and reddens the lips; mixed clone keeps the open mouth; Poisson on a
  donor-lips-only mask removes the seam but makes the lips dark red (a new look defect), and a hybrid is still dark; a union of
  two hulls instead of one hull keeps the seam. A V3 source (V2 with a Poisson-joined patch) matched V2 and was deleted.
  Conclusion: the seam is the donor's skin around the lips pasted with one global tone shift (left half lighter than right).
  Not built: remove the old mouth by inpainting skin, then paste only the donor lips. The selected profile is still the
  donor-lip version (rest clip, head gain 0.4) and still shows the seam; the open default stays `closed_source: false`.
- Final state of the work tree: rest clip, head gain, `closed_source` skip, trial tools; 195 avatar-group tests pass; services stopped.

## Seam and doubled lips fixed in the selected profile: inpaint the old mouth, paste only the donor lips (2026-11-02)

- `prepare_closed_mouth` no longer pastes the donor's skin. It fills the old mouth and the new lip area from the frame's own
  surrounding skin (Telea inpaint, edge-feathered), then pastes only the donor lips (tight lip hull, a skin-tone shift measured
  on the repaired skin). Backup of the previous version: `.runtime/backup-rest-clip-head-drive/avatar_whole_face.before-inpaint.py`.
- Test first: `test_donor_skin_around_the_lips_is_not_pasted_only_the_lips_are` failed on the old code (pale donor halo 130
  pasted over skin 80), passes now; the "source unchanged outside the mouth" and lip-width tests still pass.
- Nine saved crops, old vs new (`talking-head-drive/prep-new-a.png`, `prep-new-b.png`): vertical nose-to-lip seam and pale halo
  gone, no new tone patch. Neck and chin stay original (no V2 asset).
- Two isolated GPU runs on 8011 with the selected profile (rest clip, head gain 0.4; `rest-no-gpu/inpaint-prep`, `inpaint-prep2`),
  each 310 frames at 24 FPS, 81 generated faces in two utterances (none in rest). Viewed every speaking frame of both runs in
  close-up sheets (`close-all-*.png`, 155 and 156 frames): single mouth, no seam, no halo, no doubled lip contour.
- Run 1 had one glitch: capture frames 237-238 (source frames about 152-155) show blocky red squares at the lips. The prepared
  crops of those source frames are clean and run 2 did not repeat it, so it is a one-off in generation, cause not found.
- Still open: rounded "o" lips (run 1 frames 88-90, 100-103, 224-226), head motion faint at gain 0.4, blinks/winks are the clip's,
  mouth/audio delay unmeasured on real speakers, no real guest test. No visual acceptance by the user yet.

## Pursed lips: `lip_width`, head gain re-checked (2026-11-02)

- Ditto's audio lip motion is almost all vertical on points 19/20 (std 0.018/0.009); sideways (x) and forward (z) motion on
  points 17/19/20 is what rounded the mouth into "o" shapes (`talking-head-drive/lip_axes.py`, `lip_delta_series.npy`).
- New `lip_width` (engine arg, `--lip-width`, profile key): share of sideways/forward lip motion kept; opening untouched.
  Test first (`test_lip_width_factor_tames_sideways_and_forward_lip_motion_not_opening`, kiosk flag test). 169 avatar-group tests pass.
- Same-frame comparison of 1.0 / 0.5 / 0.0 (`rest-no-gpu/lipw-compare.png`): 0.0 gives wider, flatter lips, still opens fully.
  Profile now has `lip_width: 0.0` (backup `.runtime/backup-rest-clip-head-drive/trend-avatar.before-lip-width.json`).
- Viewed every speaking frame of the selected configuration (`rest-no-gpu/lipw00/close-all-1..4.png`, 156 frames): single
  mouth, no seam, no halo, no doubled contour, no rounded "o". The block glitch of one earlier run did not occur.
- Head gain 0.6 tried with the new source preparation: a hair step shows at the left forehead (capture frames ~195, 205, 225);
  0.4 stays (`head04-vs-06.png`). Head motion remains faint; a hair-aware paste is not built.
- Review video with audio: `rest-no-gpu/review-final-lipw00.mp4` (H.264; the first export used MPEG-4 and would not play in a browser).
- Still open: faint head motion, blinks/winks are the clip's, mouth/audio delay unmeasured on real speakers, no real guest test,
  one unexplained single-frame block glitch in one run. No visual acceptance by the user yet.

## Sleepy eyes: blinks were stretched by the slow clip rate (2026-11-02)

- User saw eyes closed for a long time while speaking ("mắt ngủ"). Cause: the clip is played at `STEADY_CLIP_RATE` 0.55, so a
  blink of 6-7 source frames lasted about half a second. Source blinks (`talking-head-drive/source-eyes.png`): frames 12-26, 59-65,
  90-93, 110-113, 132-137, 178-182.
- `trendcoffee/avatar_blink.py` flags closed-eye frames from the registration landmarks (`blink_flags`); the engine plays flagged
  frames at `BLINK_CLIP_RATE` 2.2. Tests: `tests/test_avatar_blink.py`, engine blink-rate test. 172 avatar-group tests pass.
- Trial `rest-no-gpu/final-blink` (selected profile): the closed phase is about 3-4 frames instead of 8; the clip's own wink at
  the start of speech and the asymmetric closing of one eye stay (they are the source's, not generated).
- Head gain 1.0 (Ditto's full predicted displacement, `blink-head10`, `face-big.png`) shows a dark hair spike on the forehead in
  the second utterance; 0.6 already shows a step. Profile stays at 0.4. Hair-aware paste is still not built.
- Review video with audio: `rest-no-gpu/review-final-blink.mp4`. Not accepted by the user; mouth complaint ("miệng lỗi") received
  without a frame number, not yet located.

## Ditto source switched to the standing clip (2026-11-02)

- User: "bỏ cái nguồn này" after frame 86 (left eye drooping, torn lips) and asked whether the idea was understood; chose the
  standing clip as Ditto source. Root problem found on the way: rest played the standing clip (full body) while speech used the
  `Tạo_video…` bust crop, so every rest/speech change also changed the framing. Source and rest are now the same clip.
- Profile (`.runtime/trend-avatar.json`, backup `.runtime/backup-rest-clip-head-drive/trend-avatar.before-standing-source.json`):
  `source` and `rest_source` = standing clip, `reference_frame 0`, `lip_factor 0.5`, `lip_width 0.0`, `drive_head true`,
  `head_gain 1.0` (Ditto's own predicted head motion, as asked), `talking_frames 240`. Poster `frontend/public/avatars/trend-live.png`
  and its static copy are now standing-clip frame 0 (old poster: `.runtime/backup-rest-clip-head-drive/trend-live.before-standing.png`).
  `CLAUDE.md` binding line updated.
- Code: `composite_whole_face` keeps the clip's forehead above the brows (`BROWS`, test first) because a turned head made the
  decoder draw a dark hair wedge on the forehead (frames 190-204 of `stand-g10`, absent in the source). Also this session:
  `lip_width`, blink fast-pass (`avatar_blink.py`), inpaint lip preparation. 173 avatar-group tests pass, Ruff clean.
- Trials on 8011 (`rest-no-gpu/stand-g10`, `stand-brow`): 310 frames, 24 FPS, rest/speech cuts are continuous
  (`stand-brow/transitions.png`). Viewed all 156 speaking frames of `stand-brow` in close-up: no wedge, no seam, symmetric eyes,
  one lip contour, natural head tilt (the clip's own tilt at source frames ~84-107 plus Ditto's). Blinks last 2-3 frames.
- Review video with audio: `rest-no-gpu/review-standing-source.mp4`. Not accepted by the user yet. Launcher not started;
  no guest/microphone/speaker test; mouth/audio delay unmeasured; the face is smaller in a full-body frame than in the old bust crop.

## Whole head generated, not a face pasted into the clip's head (2026-11-02)

- User: "sao cứ cắt cắt dán dán ... làm cả cái đầu luôn, chứ đắp mặt này vào mặt khác làm gì". Cause: with head motion on
  (`head_gain` 1.0) only the face oval was pasted back, so the generated face turned while hair, ears and neck stayed the clip's.
- New `whole_head` (engine arg, `--whole-head`, profile key, now true): paste the whole generated 512 crop with upstream's own head
  mask (`PutBack`, 90% soft mask) instead of `composite_whole_face`. Test first (paste goes through `putback` only when set);
  174 avatar-group tests pass. The forehead keep from the previous entry is not used with this paste (hair now moves with the head).
- Trial `rest-no-gpu/whole-head` (standing source, gain 1.0, lip_width 0): viewed all 156 speaking frames in five sheets: head,
  hair and ears turn together, no wedge, no seam, one mouth, symmetric eyes. Contrast-stretched background
  (`whole-head/neck-bg.png`): no pasted rectangle or halo; neck/collar continuous at the large tilt (frames ~84-107).
- Video with audio: `rest-no-gpu/review-whole-head.mp4`. Not accepted by the user yet. Same open items: no guest/speaker test,
  mouth/audio delay unmeasured, launcher not started; the earlier neck-tone complaint was about the V2 source, not rechecked live.

## New near-still source clip (2026-11-02)

- The user generated a new clip from the prompt I wrote (`Female_staff_member_standing_smi…_f1513f72.mp4`, repo root; copy
  `output/avatar-quality-review/new-source/candidate.mp4`). Ditto-registration measurements, old standing clip vs new
  (`new-source/check_source.py`): face width 156 -> 200 px; yaw range 6.5 -> 2.9 deg, pitch 5.5 -> 5.5, roll 0.8 -> 0.6; frame-to-frame
  pose p95 0.63 -> 0.42 deg; mouth closed all clip (max aperture 0.009); blinks 6 -> 4 (user asked for 2); no hands or gestures.
  Not met: face 300 px (only 200), exactly two blinks, loop end matches start (pose differs by 1.5 deg yaw).
- Defects of the file itself: the first 8 frames are a zoom-out settle (black border, rounded corners, exposure drifting); a
  generator star mark sits on the right forearm for the whole clip (x 572-617, y 1133-1178). Built
  `output/Female_staff_member_clean_v2.mp4` (232 frames, 720x1280, 24 fps) by dropping the first 8 frames
  (`new-source/build_clean_source.py`). Star removal was tried five ways (inpaint, row and column blends, overlay inversion with
  fitted shape); every one left a visible patch that looked worse than the faint mark, so the mark is kept; it is on the arm, not the head.
- Profile (`.runtime/trend-avatar.json`, backup `.runtime/backup-rest-clip-head-drive/trend-avatar.before-clean-v2.json`):
  `source` and `rest_source` = clean_v2, whole_head, head_gain 1.0, lip_width 0.0; poster = clip frame 0 (old poster backed up).
  `CLAUDE.md` binding line points at the new file.
- Trial `rest-no-gpu/new-source`: 310 frames, 24 FPS; viewed face sheets of the 155 speaking frames (`face-all-*.png`): face large,
  eyes symmetric, one mouth, natural opening, hardly any pursing, no seam. The head barely moves because the source is nearly still,
  so visible talking-head motion now comes only from Ditto's predicted pose. Not accepted by the user.
- Video with audio: `rest-no-gpu/review-new-source.mp4`. Still open: no guest/speaker test, mouth/audio delay unmeasured,
  launcher not started.

## "Looks in another direction" check (2026-11-02)

- User sent a crop of the new-source output saying the gaze goes elsewhere. Measured with Ditto's iris landmarks
  (`new-source/gaze.py`, `yawproxy.py`; `gaze-view.png`): iris position inside the eye is centred in every frame of the source
  (right eye 0.494 +- 0.013, left eye 0.537 +- 0.019, 0.5 = centred) and the generated frames differ from their source frame by
  0.003 mean (p95 0.024). Worst frame 0.074 of eye width, about 1 degree. Head yaw proxy (nose vs eye midline) is within +-0.03 of
  the eye distance. So no generated gaze error was found; any offset is already in the source clip's eyes (left eye slightly outward).
- Added an optional `turn_gain` (engine, `--turn-gain`, profile key; test first, 175 avatar-group tests pass) that scales yaw/pitch
  separately from roll, in case head turning is ever shown to pull the gaze off the camera. Not enabled: `turn03` trial
  (`rest-no-gpu/turn03`) shows the yaw spread falls from 0.013 to 0.005 but no gaze problem existed to fix. Profile unchanged.
- The frame the user pictured was matched only loosely (capture frames ~214-217, correlation 0.86, flat across similar frames).

## Launcher run and speaker-path check (2026-11-02 14:53-15:16)

- Started api/visual/avatar with `TREND_MERCHANT_ENABLED=0 scripts/kiosk.py start`: all three ready (avatar ~45 s), clip_v2 profile
  active (`whole_head`, rest clip). About 19 minutes up with a user session: avatar 24 FPS, no engine error, 3 stale-frame drops,
  3 audio-clock re-anchors over 51 sessions; RAM steady (avatar 8.2 GB, visual 3.0 GB). At 15:12:47-49 all three stopped; no stop
  command came from this session (the tests I ran use their own ports); cause unknown. Not restarted.
- Live audio metrics before the stop: microphone max gap 210.8 ms, native input 347.8 ms, Fusion output 367.2 ms; native input
  transport underflow frames 0; Fusion silenced 105 of 878 packets as `visual_stale` (no fresh face in the last 1.0 s, by design).
  Visual log: 4 websocket `1011` handler errors since this start, and "Local camera stopped; retrying with browser fallback"
  (the same 1011 message appears 295 times in the older log, so it predates this work; client not identified).
- Speaker tests (browser, built UI): 36 passed, 1 failed, 1 skipped. Failing:
  `test_avatar_audio_browser.py::test_native_sized_packets_render_continuously_and_status_does_not_flicker[paused]` (3/3 runs):
  16 silent 20 ms frames where 25 +-2 are expected, output span 10.4 s versus 10.5. A 500 ms packet pause minus the player's 160-200 ms
  prefilled buffer is about 16 frames, so the test most likely predates the buffer change (voice-playback.js, 2026-10-30) rather than
  showing a new defect; not verified. No frontend or audio file was changed in this work.
- Not established: that playback has no audible glitch. Needs a real listening test on the physical speaker with a guest.

## Head turned left at second 7: `turn_gain` 0.0 (2026-11-02)

- User: at 7 s the head turns left, while 2-5 s looks straight; wants it straight throughout. Source clip pose is steady
  (yaw 2.0-2.5 deg over the whole clip, `new-source/pose.npy`), so the turn is Ditto's predicted yaw added at head_gain 1.0.
  Nose-vs-eye-midline proxy, mean 2-5 s / 7-10 s: gain 1.0: -0.022 / +0.001 (a +0.023 shift); `turn_gain` 0.3: -0.019 / -0.019;
  0.0: -0.018 / -0.029 (landmark noise about 0.01). Same-time crops: `rest-no-gpu/turn-compare.png` (top row turns at 7.9-9.2 s,
  the other two do not).
- Profile now `turn_gain: 0.0` (yaw and pitch stay the clip's; roll, position and scale still follow the voice at head_gain 1.0).
  Backup `.runtime/backup-rest-clip-head-drive/trend-avatar.before-turn-gain.json`. Test added for the zero case (176 avatar-group
  tests pass). Tested only on the Maple greeting; other utterances may pull the head differently but yaw/pitch are no longer applied.
- The previous entry's conclusion ("no gaze problem, turn_gain not needed") was too early: the user's frames showed the turn.

## "Customer audio not received": microphone level measured (2026-11-02)

- Symptom: UI shows no accepted audio. `/api/kiosk/status` during live use: 2261 of 2276 Fusion packets silenced as
  `speaker_unlocked`, 15 as `visual_stale`, `accepted_audio_receiving` false, gate never locked. Native underflow 0.
- The browser is not on the kiosk machine: client sockets arrive through the Tailscale SSH forward, no process on this host holds a
  capture stream, all PipeWire sources are SUSPENDED, and Visual switched camera `local -> remote`. So the microphone in use is the
  remote device's, not the USB mic of the kiosk.
- Added `microphone_level` to the status metrics (`InteractionHost.audio_level`, `SPEECH_RMS` 300, numbers only, no audio stored; test
  first; `tests/test_kiosk_runtime.py` 28 pass). API restarted alone with `TREND_MERCHANT_ENABLED=0`.
- Measured over 2.5 minutes and four sessions: peak RMS 1033 / 375 / 46 on a 32768 scale, last RMS mostly exactly 0, speech-level
  packets (RMS >= 300) 3 of 398, 0 of 41x, 2 of 492, 0 of 132. Fusion still produced ACCEPT verdicts (8, 4) and REJECT, yet never
  locked: `TargetLock` needs Light-ASD to confirm a face and a diarizer slot together. Monitor ASD probability stayed mostly below
  0.05 (best 0.95 once) while the camera saw mouth activity up to 1.0.
- Conclusion: the input level is far too low. Cause on the remote device not determined (wrong input, input gain, or a gate: exact
  zeros suggest a gate or AEC). Link from quiet audio to weak ASD/no lock is a hypothesis. Browser AGC is off by the 2026-10-29
  decision (measured on the kiosk USB mic); not changed. Services left running.


## Balanced assistant and shared catalog scroll — 2026-11-02

- Moved conversation out of the avatar scene into its own bounded area, so long replies cannot cover the face. Portrait/mobile layout puts transcript beside the image and reserves more assistant height; short landscapes use compact controls. Audio/native/Fusion behavior was not edited.
- Category rail and menu now share the workspace scroll container; removed the category scrollbar and moved scroll-top/reset handling to that container. Header/banner/assistant/dock stay fixed. Product cards are capped at 240px, with denser responsive columns.
- Browser coverage includes long transcript/image non-overlap, category/menu moving together, scroll-to-top, idle transitions and sidebar ordering. Thirteen focused tests passed; after the final mobile height adjustment, eight scroll/assistant tests passed again. Frontend 43 tests, lint, build and touched formatting passed. No managed service restart. Fixture screenshot: output/kiosk-navigation/avatar-clear-1440x1000.png.

- Avatar fit correction: browser measurement found the poster's intrinsic grid height was 444px inside a 284px stage, clipping the source despite object-fit contain. Poster/video now use a bounded absolute element with zero intrinsic minimums and contain sizing; removed edge masking. Regression failed before the correction and passed after it. Eight scroll/assistant browser tests pass, including full poster bounds and long-reply non-overlap. Build passed; no runtime model/profile change.

- Unified white avatar background: the outside was white but the source poster/video retained a pale-green background. Added a source-color matte filter in the browser for both poster and video, composited on white. Poster pixel probe: 18,061 near-background pixels whitened (100%); mean RGB change for pixels with a channel below 140 was 0. Canvas-stream video fixture confirmed white background and visible character. Eight focused layout/lifecycle browser tests, lint, build and formatting passed. A physical live voice/video run was not performed. Evidence: output/kiosk-navigation/avatar-filtered.png and avatar-video-white.png.

## Waving clip removed from the kiosk (2026-11-02)

- User: remove the hands-together/waving segment and keep the new model only. It is `Café_assistant_waving_hand_a1410f2d_1080p.mp4`,
  the only clip the engine loaded besides the source; the browser fires it at every session start (`useKioskVoice.ts`, on `session`).
- New `wave` engine arg (`--no-wave`, profile `"wave": false`, now set): the clip is not loaded, `action("wave")` is refused, `actions`
  no longer lists it, so the browser and Settings do not offer it. This replaces the earlier binding "keep the accepted wave".
  Test first; 177 avatar-group tests pass. Video file left on disk. Backup: `.runtime/backup-rest-clip-head-drive/trend-avatar.before-no-wave.json`.
- Avatar service restarted alone; screenshots were not matched to exact clip frames (correlation 0.78 at best, crops differ).

- Dine-in selector correction: local_queue_only previously rendered an autofocus table text input, triggering the virtual keyboard. Dine in now always uses the same Radix table selector. Local mode shows an honest disconnected-table-list message; it neither invents tables nor enables merchant checkout. Connected mode retains live table selection. Eight navigation tests (both connection states, three widths, tool/idle checks), 43 frontend tests, lint and build passed.


## Merchant connection restored — 2026-11-02

- User reported local-only confirmation without QR and no live tables. Health confirmed local_queue_only; active API inherited TREND_MERCHANT_ENABLED=0 from audio debugging. Merchant GET tables succeeded: 100 tables, 93 available at 09:19 UTC; menu was a fresh 51-item snapshot from today.
- After a fresh idle/no-microphone check, restarted API only with existing process environment preserved and TREND_MERCHANT_ENABLED=1. Health now merchant_api/live_pos_connected, menu merchant_connected=true, /api/tables live=true. Visual/avatar left running.
- Browser opened Dine in and showed merchant table options. No live checkout, payment initiation or printing was tested. Existing local-only orders were not submitted or migrated; QR for a new real order still requires the normal verified merchant checkout. Screenshot: output/kiosk-navigation/live-merchant-tables.png.

- Fixed chat anchor: reserved a constant 80px transcript slot on desktop (bounded fixed grid slot on compact layouts), including when empty. Status heading and control row now keep constant heights; Stop playback shares the microphone row. Avatar area no longer changes height when a long reply arrives. Regression reproduced a 132px shrink before the fix and verifies stable image position/height afterward.

- Chat anchor strengthened after further user feedback: assistant uses explicit grid tracks, with avatar and transcript assigned independent cells and size containment on the avatar scene. Latest two messages scroll inside the fixed transcript cell. Browser regression now delivers four successive short/long customer/assistant turns and asserts identical avatar stage position/height after each update.


## OpenJarvis Pet as a selectable kiosk character — 2026-11-03

- User requested the white/blue OpenJarvis Pet alongside the current Avatar 3D. Settings → Nhân vật now selects Pet / Avatar 3D and persists `trendcoffee.character`; default remains Avatar 3D. Selection is disabled while the microphone is armed/connecting, with an explanation to turn it off first.
- Adapted the source procedural Three.js robot, with Apache-2.0 attribution under `frontend/public/licenses/`. Pet is lazy loaded, fits the existing avatar stage and preserves the fixed transcript/control slots. Expressions use existing assistant phases: waiting/off → idle, connecting → thinking, listening, actual PCM playback → speaking, unavailable → error. Thinking does not claim a new backend tool-processing signal.
- Pet creates `VoicePlayer` directly and never calls `/api/avatar`; native voice, microphone capture, camera/Fusion and guest generations remain shared. Avatar 3D keeps the existing transport. Renderer failure/context loss shows an SVG robot. Resize, reduced motion and resource cleanup are handled.
- Verification: 43 frontend tests; typecheck and lint; formatting for all touched frontend files; Ruff check/format for the new browser test; 19 browser tests (3 Pet + 16 existing assistant/menu/navigation regressions) passed. New coverage includes persistence, actual PCM speaking/interruption, zero talking-head requests in Pet, WebGL unavailable/context loss, and switching back to Avatar 3D. Independent review found one minor blink/reduced-motion issue, now fixed.
- Built with `npm run typecheck` and `npm exec -- vite build`, preserving existing hashed assets by bypassing the known destructive prebuild cleanup. Vite warns that the lazy Pet chunk is 554 kB (141 kB gzip). This does not load for the default Avatar 3D. No managed services were started/restarted; port 8080 refused the pre-build status request. No physical microphone/speaker session or user visual acceptance was performed. Screenshots and review notes: `output/pet/`.

## Short customer speech diagnosis and native response policy — 2026-11-03

- User clarified that “yes/chào/hello/open menu” under two seconds must receive a response. Two seconds is voiceprint enrollment, not a minimum turn length; after identity lock, real Fusion gate/preroll checks preserve 160–320 ms owner PCM without a ready voiceprint. Cold two/four-row words still cannot establish the unchanged six-row owner lock, and speech during startup before greeting is not sent to native.
- Reproduced native ASR accepting a 0.737-second synthesized “Xin chào bạn” with no reply. Prompt-only change failed; aligning the stale role-bearing startup item with the short-turn voice policy produced a reply. Both PCM/WebRTC now receive the same developer policy. Customer greetings get a brief answer, yes/no uses context or clarification, and short display requests explicitly require actual Codex delegation rather than an acknowledgement alone. No invented checkout/order authority.
- Synthetic native checks: greeting 0.737 s and Yes 0.321 s transcribed/replied; Open menu 0.716 s invoked kiosk_menu using a read-only fixture. First output audio was 1.88–2.19 s after speech ended; the menu tool came at 7.81 s. These are individual synthetic observations, not physical A/V acceptance or an immediate-action SLA.
- 55 focused tests and changed-file Ruff lint/format pass; independent review found no important issue. No Audio thresholds, models, capture settings or owner gate changed. After an idle/no-mic check, restarted API only (449722 → 471893), preserving environment/merchant_api. Visual/avatar unchanged; health ok/live_pos_connected. Evidence and remaining startup/initial-lock/camera limitations: docs/evals/customer-short-speech.md and output/audio-diagnosis/.


## Fast disabled; Luna medium retained — 2026-11-03

- User explicitly disabled Fast. Removed `serviceTier: priority` from kiosk `thread/start`; model remains `gpt-6-luna`, reasoning effort `medium`, model fallback disabled. User/project configuration was read for inheritance: neither sets service_tier or fast_mode. No global configuration was changed.
- New regression failed while priority was present, then passed. An actual isolated app-server thread/start resolved model=gpt-6-luna, reasoningEffort=medium, serviceTier=null; no audio session or business action was started. 55 focused tests plus changed-file Ruff checks pass.
- After an idle/no-microphone check, restarted API 471893 → 477443 with the existing environment preserved. Visual/avatar unchanged. Previous short-speech timing probes ran with the earlier Fast setting and are historical; no normal-tier latency measurement is claimed.

## Direct order/payment QR flow — 2026-11-03

- User rejected long sales dialogue and repeated confirmations. Explicit delegated choice plus known fulfillment now means choose an actual catalog item, add/update the real cart and checkout in one turn. Advice and view-only QR remain read-only; missing genuine details still require a brief question. Exact catalog products need not be searched again. Lookup alone never adds the newly requested Latte.
- Fixed `kiosk_payment` no-order contract: configured merchant no longer incorrectly reports disconnected just because no payment record exists, and the scoped pending cart is returned so the agent can place it instead of requesting the same drinks again. Reading payment still never submits an order.
- QR-ready final speech is exactly “Bạn quét QR trên màn hình để thanh toán nhé.” Merchant-verified paid gets the concise paid answer instead. Payment-status questions refresh merchant evidence rather than relying on cached progress. Native voice stays within coffee service and delegates original uncertain drink wording instead of unrelated property advice.
- Actual Luna medium/non-Fast evaluations with disposable merchant fixtures: delegated choice/order, existing-cart payment, Latte addition/dine-in auto-table, advice-only, view-only and verified-paid all passed. 93 focused backend tests and 2 desktop/mobile QR browser tests pass, plus changed-file Ruff checks. Browser tests needed existing-sidebar/dock selector updates; frontend product source unchanged. No real merchant order/payment/printing was performed.
- Current merchant read confirmed 100 tables/92 available at 07:31 UTC. After a fresh idle/no-mic check, API 477443 → 496852 restarted with environment preserved; merchant health ok. Visual/avatar unchanged. Evidence, historical local-queue explanation and limitations: docs/evals/qr-checkout-flow.md, output/checkout-flow/.

## Native output packet loss: arrival audio buffer — 2026-11-03

- User reported crackly, noisy and stuttering assistant speech in Pet mode; recorded greeting/farewell clips sounded clean (user not certain). User chose to replace the audio jitter buffer; WebSocket microphone transport is unchanged.
- Root cause in aiortc 1.15.0: the audio `JitterBuffer(capacity=16, prefetch=4)` holds every packet behind one lost RTP packet until 16 later packets arrive, then discards good packets. Real in-process aiortc loopback (Opus, 2% induced loss) logged a 321 ms decode stall at the first loss, ~100 ms stalls afterwards, and 1.18 s of 9.88 s audio removed. Earlier native fixture probes recorded 7/493 lost packets and a 333 ms gap. Live kiosk loss rate is still unmeasured.
- `native_peer.ArrivalAudioBuffer` replaces the receiver's audio buffer: each packet decodes on arrival in sequence order; late/duplicate packets are dropped; no reordering hold. `receive_audio` replaces a lost span of up to 120 ms with silence of equal length (5 ms ramp out, 5 ms fade-in of the next packet), so the browser playback buffer does not drain per loss; longer jumps are treated as pauses.
- Same loopback after the change: 9.98 s audio over 9.96 s, maximum delivery gap 41 ms, no gap >100 ms, 10 losses → 200 ms filled, no waveform jumps. Name-mangled aiortc attribute is covered by a test (upgrade guard).
- New status telemetry `audio_metrics.native_output_transport` (packets, lost, late, concealed_ms).
- Tests: 3 new red→green tests in `tests/test_native_peer.py`; 82 focused voice tests pass; Ruff check passes. Full suite: 25 browser-test failures and 13 avatar collection errors (`cv2` missing in root venv) are pre-existing — the voice-related browser failures reproduce identically with the change reverted. Pre-existing Ruff format drift in `test_live_tables_browser.py` and `test_reference_cart_browser.py` was not touched.
- After an idle/no-microphone check (`session_active=false`), restarted API only (512035 → 574720) with the launcher's environment preserved (merchant mode); `/health` reports merchant_api/live_pos_connected and `/api/tables` is live (100 tables). Visual (511975) and avatar (512014) were untouched. No live Pet session or telemetry sample has been taken yet; physical speaker listening is not verified.
- Live Pet session after the restart (user: still crackly/stuttering, "worse"): `native_output_transport` showed 7977 RTP packets, 60 lost (0.75%), 0 late, 1200 ms filled. Packet loss is therefore not the main cause of the reported sound. The new buffer releases each frame at its arrival, never later than the old buffer did; the "worse" report is not explained by measured data yet.
- Offline probe of the real `voice-playback.js` (Node): 160 ms start buffer absorbs 0–100 ms jitter with no underrun; after a >160 ms stall, the 40 ms post-underrun refill causes cascaded underruns under 0–60 ms jitter (250 ms stall every 2 s + jitter: 17 underruns, 11% of speech silent). A full 160 ms refill copy reduced interruptions (17 → 8) but not silent time (11.5%). Not deployed.
- Added numbers-only diagnostics (test-first, 84 focused tests pass): `native_output_transport.arrival_gaps_over_100ms`, `max_arrival_gap_ms` (frames from native while Trend speaks), `max_send_ms` (time to hand a frame to the kiosk socket), and `browser_playback` (starts, stops, restarts_within_500ms = browser buffer underruns, from existing playback messages). Requires an API restart to take effect.
- After a fresh idle/no-microphone check, restarted API only (574720 → 580912) so the new diagnostics run; environment unchanged (`/health` merchant_api/live_pos_connected), Visual 511975 and avatar 512014 untouched. Awaiting a live Pet session to read `native_output_transport` and `browser_playback`.

## Trend's speech over WebRTC to the browser (Pet) — 2026-11-03

- User asked why the speech path is complex and chose option B: send Trend's speech to the browser over WebRTC instead of PCM16 JSON/base64 on the kiosk WebSocket plus a hand-written AudioWorklet buffer. User said "làm luôn" (skip design questions). Microphone transport stays WebSocket (user decision).
- My calls: applies to the Pet character only; Avatar 3D keeps its existing path (talking-head sync depends on the browser PCM clock and GPU trials are out of scope). Fallback: while the speaker connection is not established or drops, the backend sends PCM on the socket as before, and `RtcSpeaker` plays it through its internal `VoicePlayer`.
- Backend `trendcoffee/speaker.py`: `SpeakerTrack` sends 48 kHz mono on a steady 20 ms clock with a 100 ms start buffer that grows 40 ms after each underrun inside a reply (max 300 ms), 5 ms fade in/out, interrupt/resume/clear; `SpeakerPeer` answers a browser recvonly offer. `InteractionHost` adds the connection-level `speaker_offer` command; routes native audio, greeting and goodbye clips to the speaker; interrupts on the guest's turn and resumes on Trend's turn; clears on guest change; reports playback to Fusion and to the screen (`speaking` event) with a 150 ms stop delay for the browser buffer and echo tail; closes the speaker on detach. Metrics: `audio_metrics.speaker_transport` (underruns, target_ms, max_buffer_ms, overflow).
- Frontend `frontend/src/speakerRtc.ts` (`RtcSpeaker`): recvonly RTCPeerConnection negotiated over the kiosk socket after auth, plays through an `<audio>` element (browser NetEQ, outside the page's JS thread), level meter tap for the wave; autoplay retried on pointer/key. `useKioskVoice.ts` uses it for Pet, handles `speaking` events, keeps socket PCM playback reporting for the fallback.
- Verification: 12 backend speaker tests (incl. real aiortc loopback), 5 frontend unit tests, new real-Chromium Pet test (WebRTC connected, received level > 10 px on the wave, no socket PCM, 0 underruns, speaking → listening, speaker closed when the mic turns off); 4/4 Pet browser tests pass. Full suite: 375 passed, 22 failed and 13 collection errors, all in the pre-existing set (no new failures). Frontend: 48 tests, typecheck, oxlint, Prettier. Built with `npm run typecheck` + `vite build` (served hashed assets kept).
- Not yet deployed: the running API (580912) has the old code; the kiosk page needs a reload after an API restart. No physical speaker listening or live latency measurement yet.
- Last session on the old socket-PCM path (read just before this restart, Pet): native delivery was healthy — 3026 packets, 15 lost (0.5%), 0 arrival gaps >100 ms (max 98 ms), max socket send 16 ms — but the browser worklet restarted 30 of 35 stops within 500 ms (`browser_playback`). The stutter was in browser playback, not network/native; this confirms the WebRTC change targets the right stage.
- After an idle/no-microphone check, restarted API only (580912 → 614024) with the WebRTC speaker code; `/health` merchant_api/live_pos_connected; Visual and avatar untouched. Browser page needs a reload.
- Live Pet session on WebRTC (user: still crackly/stuttering): `speaker_transport` 12–16 underruns with the start buffer pushed to 300 ms; native 0.35–0.65% loss, ≤3 arrival gaps >100 ms. Simulation showed my underrun rule treated natural ~250 ms pauses between phrases as underruns (stop, fade, rebuffer, grow the buffer).
- Fix (test-first): silence inside a reply is now sent as silence (pause keeps its length); after running dry the track fades out, then resumes with a fade-in once 60 ms is buffered or 60 ms has passed; the reply ends for Fusion/screen only after 400 ms of silence; no growing start buffer. Metric renamed to `speaker_transport.starvations`.
- Diagnostics: opt-in `TREND_SPEECH_CAPTURE_DIR` writes WAVs of Trend's own speech only (never guest audio): `native-*.wav` right after decoding native RTP, `speaker-*.wav` exactly as sent to the browser (300 s cap each). Browser posts NetEQ inbound-rtp numbers every 2 s (`speaker_stats` → `audio_metrics.browser_speaker`, numbers only).
- Verification: 17 speaker tests, 121 focused backend tests, 49 frontend tests, typecheck/oxlint, 4/4 Pet browser tests; Ruff clean. Rebuilt with `vite build` (assets kept).
- After an idle/no-microphone check, restarted API only (614024 → 621199) with `TREND_SPEECH_CAPTURE_DIR=.runtime/speech-capture` added; `/health` merchant_api/live_pos_connected; Visual/avatar untouched. Captures are diagnostic and should be deleted after analysis; restart without the variable to stop capturing.
- Live Pet session with captures: browser leg clean (`browser_speaker`: 1 packet lost, ~63 ms concealed in total, jitter 1 ms, NetEQ delay ≈44 ms). Capture analysis (frames RMS > 300, short gaps ≤300 ms inside speech): `native-*.wav` 14.4 s speech, 28 gaps, no clipping or steps >6000; `speaker-*.wav` 14.3 s speech, 49 gaps. The API's speaker stage added ~21 cuts (17 starvations): `receive_audio` dropped native's quiet frames outside its own turn heuristic, so the speaker buffer emptied in pauses.
- Fix (test-first): in speaker mode the native peer forwards every frame (`NativePeer.continuous`, set per audio event via `CodexVoice.set_output_continuous` while the speaker is connected); native's steady 20 ms delivery is the playout clock. `SpeakerTrack` reports playback from audible frames (>64) with a 400 ms hangover, so idle comfort noise does not duck the guest's microphone; start buffer 160 ms, rebuffer 100 ms. Replay of the captured native speech through the new track: 28 gaps (same as native) with in-order arrival jitter up to 150 ms and a 300 ms stall; previous logic produced 49 live. 123 focused tests pass; Ruff clean. No frontend change. Needs API restart.
- After an idle/no-microphone check, restarted API only (621199 → 627339) with the continuous native feed; capture still enabled (earlier WAVs moved to `.runtime/speech-capture/before-fix/`). `/health` merchant_api/live_pos_connected; Visual/avatar untouched.
- Live Pet session after the continuous-feed fix (user: still stops, still bad): native nearly perfect (1 lost, max arrival gap 101 ms), browser clean (0 lost), but `speaker_transport` 35 starvations and 16 exact-zero runs inside speech in `speaker-*.wav`. Totals disagree with a steady native clock: about 99 s of native frames over about 116 s of native lifetime, with about 27 s of exact zeros sent. So native does not send continuously (possibly Opus DTX in silence or variable delivery); my "steady native clock" assumption was wrong.
- Added per-frame timing logs next to the opt-in captures (test-first; 125 focused tests pass): `native-*.csv` = arrival time, pts, RMS; `speaker-*.csv` = time, buffered ms, speaking. Needs an API restart and one more Pet session to locate the cuts exactly. Not deployed yet.
- User asked why the API inserts, cuts or filters at all. Answer: the old-path filter only served socket PCM (idle noise would duck the microphone); the inserted zeros came from my own 20 ms send clock in `SpeakerTrack`, a design error (two clocks). User approved "chuyển thẳng" (pass-through).
- Pass-through `SpeakerTrack` (test-first): forwards native's decoded frames as they arrive and never invents silence; a late frame keeps its timeline position (browser NetEQ stretches it); after >300 ms with no frames the timeline jumps to the wall clock (as a WebRTC sender after a pause); queued clips leave at most 100 ms ahead of play time; a clip's short last frame is padded. Playback for Fusion/screen: audible frames (>64) with a 400 ms quiet timer. Metrics: `speaker_transport.frames/resyncs/max_queue_ms/overflow`; capture CSV = time, queued ms, pts. 18 speaker tests, 127 focused + Pet browser tests pass; Ruff clean. Not deployed yet.
- After an idle/no-microphone check, restarted API only (627339 → 636793) with the pass-through speaker; capture + timing CSV enabled; earlier captures moved to `.runtime/speech-capture/before-passthrough/`. Visual/avatar untouched.

## Warmer, slightly longer spoken replies — 2026-11-03

- User asked why Trend answers so briefly and wanted longer, natural replies with some emotion; chose to proceed ("làm ngay") after a proposed scope. This relaxes the 2026-11-03 "short replies" direction for conversation only.
- Cause: prompt limits in `trendcoffee/codex_voice.py` — `INSTRUCTIONS` (≤20 words, ≤2 sentences) and `VOICE_INSTRUCTIONS` (4–8-word acknowledgement, combined 30 words, one short result sentence).
- Change (test-first, `tests/test_voice_tone.py`, 6 tests): warm friendly-barista tone with light emotion and varied wording in both prompts; conversation/greeting/suggestions 2–3 short sentences (~40 words max); result after a tool 1–2 friendly sentences (~25 words); acknowledgement still 4–8 words but friendly; greeting example warmer. Unchanged and test-locked: exact QR sentence, exact paid sentence, no order confirmation questions, no claim of success before the tool result, at most two drink names, never read the whole menu.
- Not measured: the model's real wording and the added speech time (about 1.5–2 s per extra 10 words). Needs an API restart to take effect; `CLAUDE.md` still says "Keep speech concise" and should be updated to match if the user keeps this.
- User still hears crackle/distortion ("rè, nhiễu, méo") on the pass-through speaker. Evidence from the 17:04 session captures: native audio has no clipping or large steps; `speaker-*.wav` matches native's spectrum (the API does not alter content); live native speech has almost no energy above 6 kHz versus the stored greeting clips (source bandwidth, not our processing). Native delivery runs at ≈96.5% of real time with sender stalls that never catch up (no bursts after stalls, pts advance 20 ms across them), including while Trend is silent — a sender-side pacing property of codex app-server/native, not the API or network.
- Chromium replay (real aiortc → Chromium NetEQ, recorded arrival times): `jitterBufferTarget` 300/400 ms made no difference; a native-pts timeline prototype was mixed versus the current numbering (in speech: 0.00–0.14 s concealed and 0.29–0.92 s stretched versus 0.00–0.18 s and 0.15–0.27 s). Both leave only ≈0.2–1 s of concealed/stretched audio per ~20 s of speech, too little to explain the reported severe distortion. The native-pts change was reverted (never deployed).
- After five transport fixes without a resolved symptom, transport changes are paused. Next: listening A/B on the kiosk speaker of an excerpt of native's raw output versus a stored greeting clip, to separate source voice quality, speaker/OS volume and Chrome output.
- User asked to run the full stack (services were all stopped). Started visual 679024, avatar 679063, API 679083 via `scripts/kiosk.py start` (merchant mode default; speech capture off). `/health` merchant_api/live_pos_connected. Contains the pass-through speaker and the warmer voice prompts.
- Correction of the listening test: the user's browser runs on a remote Linux laptop (`fedora-2`) through SSH forwarding over Tailscale ("This device's camera" mode); Trend's voice plays on the laptop, while the `pw-play` A/B played on the kiosk PC's speaker (both clips reported fine there), so it does not test the user's listening path. Tailscale path to the laptop is direct (not DERP), ping median 8 ms, max 101 ms over 20 pings. A local Chromium replay reproduced most of the session's NetEQ concealment, so the network leg is not the main cause. Remaining suspects are on the laptop: audio output underruns under load (mic + camera JPEG upload + Pet WebGL in Chrome) or the laptop's own output path. Next: play the clips on the laptop outside Chrome, and watch the laptop's PipeWire xrun counter (`pw-top`) while Trend speaks.
- User A/B on the laptop: both clips clean via `pw-play`, and clean when played in another Chrome tab during an active kiosk session; only Trend's WebRTC voice is bad. So the fault is in the WebRTC speaker playout, not the laptop, its speaker or Chrome's output.
- Chromium replay with the decoded playout recorded and aligned sample-accurately to the source (30 s from the 17:04 session): codec opus/48000/2; steady windows SNR 12–15 dB; 9 of 35 speech windows (≈25%) at 1–5 dB, each coinciding with NetEQ delay changes (756→878→782 ms drift = time-stretching; +514 ms step at 16.5 s = my timeline resync concealed by NetEQ). Root cause: native delivers at ≈96.5% of real time with stalls; both the current numbering and native-pts pass the lateness to NetEQ, which, tuned for low-latency calls, stretches and conceals inside speech.
- Proposed (awaiting user approval because of latency): server playout buffer for each reply (~500 ms), sent to Chrome on a steady real-time clock with contiguous timestamps (NetEQ sees no jitter); the buffer is corrected only inside native's silence (drop or add quiet frames), never inside speech. Success measure: same replay, all speech windows near the steady SNR, constant NetEQ delay, ~0 concealment/stretch.
- User approved ~0.5 s added wait at the start of each reply for smooth sound. Implemented (test-first, 20 speaker tests) a steady-clock playout buffer in `SpeakerTrack`: contiguous 20 ms timestamps to Chrome; a reply starts after >500 ms is buffered (or 500 ms after its first word); idle native silence is trimmed to a 100 ms preroll; the buffer is corrected only inside pauses of ≥60 ms by dropping or adding quiet frames (±100 ms band); speech frames are never changed, skipped or split; a native stall inside speech gives silence and a 200 ms rebuffer (counted as an underrun only if speech returns). Metrics: `speaker_transport.underruns/dropped_quiet/added_quiet/max_queue_ms/overflow`.
- Chromium replay of the real 17:04 native timing, Chrome's decoded playout recorded: NetEQ concealment and stretching inside speech 0.00 s in all three windows (previously 0.29–0.69 s concealed, up to 10 events); NetEQ average delay 30 ms (was ≈245 ms). Alignment-based SNR, same 30 s window: windows <8 dB 9/35 → 0/35 (0.5 s windows), 17/81 → 5/81 (0.2 s windows; short windows misalign and are noisy). Focused suites incl. Pet browser tests pass (one earlier Pet failure was a page-load timeout; 2/2 reruns passed). Needs API restart; not yet heard by the user.
- User tested the steady-clock playout buffer and the warmer voice after restarting the stack (all three services restarted 20:28, newer than the code): reported okay, voice warmer. No numeric telemetry was read from that session; the 0.5 s wait at the start of each reply was accepted in advance.


## Wobnimo Volt replaces the previous Pet renderer — 2026-11-03

- User selected Wobnimo Volt after comparing ready-made robot designs and state/audio animation options. Pinned npm dependency `wobnimo@0.2.0`; only the Volt character is imported. Pet now uses Wobnimo's WebGL2 renderer and original LED expressions/acting; white/cyan palette uses the package's supported colour overrides.
- `PetAssistant.tsx` forwards idle/listening/thinking/speaking/error through the public `Mascot.setState` API. Speaking still comes from the kiosk's real playback state. Volt's individual mouth movements are synthetic state animation, not audio/phoneme lip sync. No voice transport, Fusion, merchant or Avatar 3D changes.
- Generated five matching static WebP fallbacks using the upstream snapshot API; unsupported WebGL/startup timeout shows the appropriate Volt state. Upstream MIT licence retained at `frontend/public/licenses/wobnimo-MIT.txt`. Previous Three.js renderer and Fluent SVG source archived under `output/pet/previous-pet-source/`.
- Verified 49 frontend tests, TypeScript, oxlint, touched-file Prettier/Ruff and 4 Chromium Pet tests. Browser checks include public Volt state labels, desktop/mobile persistence, real shared-context loss/restoration, loaded no-WebGL fallback, Avatar 3D switch-back and WebRTC speaker continuity. Browser test was first seen failing against the previous renderer. No physical-device audio/performance claim.
- Built with `vite build`, retaining old hashed assets for active pages. New Pet chunk: 80.56 kB / 28.16 kB gzip (previous 564.41 kB / 144.37 kB gzip). API/Visual/avatar services were not restarted. Preview: `output/pet/volt/states.png`, kiosk screenshots `output/pet-soft-green-{1440,375}.png`. Reload kiosk to select/use Volt via the existing Pet option.

## Volt interaction boundary — 2026-11-03

- User reported Volt looking toward the cursor even over distant menu items. Wobnimo 0.2.0 listens for `pointermove` on the window and accepts a radius of 3.3 times canvas width; no public radius option exists in this installed version.
- Added `components/pet/pointerBoundary.ts` after Mascot construction: tracking stays within the Pet canvas plus 24 CSS px on each edge. Far movement or window blur sends the existing document `pointerleave` signal so the original engine resumes autonomous animation. Page pointer events keep propagating; cleanup removes the adapter. Upstream package, character geometry, expressions and animation are unchanged.
- Existing interactions: native single click uses Wobnimo's happy `poke`; double click sets built-in `celebrating` for four seconds, then returns to the current assistant state. A new assistant state cancels celebration immediately.
- Verification: new Chromium boundary test failed against the prior build and passed after the change; unit checks cover all four edges, the margin, reentry, blur, cleanup and unaffected menu listeners. 50 frontend tests, TypeScript, oxlint, touched-file Prettier/Ruff and Vite build pass. Pet browser run: 4 passed, 1 desktop voice/menu-start failure; that failed test passed alone on rerun (19.21 s). Desktop/mobile celebration, voice states, WebRTC, fallback and context restore remain covered. Boundary browser test observes the engine's leave-event contract; it does not measure head rotation angles.
- Built assets are served after reloading the kiosk; old hashes retained. No service restart. Pet chunk 81.22 kB / 28.35 kB gzip.

## Short first answer released with 3 confirmed rows — 2026-11-03

- User: after the greeting, a very short first answer ("dạ", "có", "chào") got no reply and the guest had to repeat a longer sentence. Usually only the guest stands at the kiosk, sometimes a companion; Trend must listen only to the person in front of the kiosk.
- Cause: before the initial lock (6 ASD-confirmed rows, ~480 ms) `FusionPreroll` holds confirmed rows up to 2 s and drops them when no lock arrives.
- User decision (explicitly relaxing the earlier review that required the full lock): for the FIRST answer only, release it when it ends (320 ms without confirmed speech) if it has ≥3 rows (240 ms) with verdict ACCEPT from the guest's face (presence owner track; with no owner, a single face) and no other face had confirmed speech in that utterance. No lock is created; later turns still need the normal 6-row lock; the allowance resets for the next guest. Change is host-side in `trendcoffee/av_transport.py` (`SHORT_FIRST_ROWS = 3`); `Audio/` is untouched (OpenJarvis parity preserved).
- Tests (test-first): 8 new in `tests/test_fusion_preroll.py` (release at 3 rows, 2 rows blocked, waits for the end, companion blocks, companion alone blocked, first-only + reset per guest, single face without owner, stale camera does not spend the allowance); 112 focused voice/Fusion tests pass; Ruff clean. Real `FusionGate` probe with synthetic ASD rows: 160 ms blocked, 240/320 ms released as `kept_short_first`, 480 ms locks normally, other face 320 ms blocked. Synthetic rows do not prove physical camera/mic recognition. Needs API restart (Fusion worker is its child).
- After an idle/no-microphone check, restarted API only (881252 → 884871) so the short-first-answer release is active (Fusion worker is the API's child). `/health` merchant_api/live_pos_connected; Visual/avatar untouched.
- Live test of the short first answer (user: "dạ" still gets no reply): `kept_short_first` never appeared in `fusion_reasons`, so the new path did not fire. API log had no Fusion errors since the 22:39 restart; the session eventually locked (`locked: true`, source asd, native received audio). Cumulative counters cannot show the rows of one utterance, so the cause is not yet known; leading hypothesis: a one-syllable word does not reach ASD ACCEPT (≥0.7 probability) on 3 rows, which the release still requires. Not verified.
- Added a 60-row diagnostic ring `audio_metrics.fusion_recent` (test-first): per decision `{t, v (verdict), lock, p (ASD probability), mouth}` and per output row `{t, out (reason), heard}`; numbers and categories only. Needs an API restart and one repeated test ("dạ" once, right after the greeting, then stop) to read the exact rows.
- Test with the user's laptop (low-resolution laptop camera): the API had NOT been restarted, so `fusion_recent` was absent (old code). Cumulative numbers of that session: 1346 output rows all `speaker_unlocked`, only 8 ACCEPT verdicts, gate `locked: false` with source `mar`, last accept `asd_probability: None`, `asd_late: 4`, `asd_wait_timed_out: true`. So ASD scores did not arrive in time, Fusion fell back to mouth activity and could not form the lock (the lock needs ASD accept) — the whole session was unresponsive, not only the one-syllable answer. Visual was using ≈4 CPU cores; its log shows camera route flapping (16 local→remote, 14 remote→local) and 30 client closes with 1011 over the last 6000 lines (normal page reloads and camera restarts are possible causes; not established). Cause of the missing ASD scores is not yet known (candidates: Visual/diarizer overload, ASD stream-id mismatch after a camera stream change, low camera frame rate/resolution). No code changed in this step.
- After an idle/no-microphone check, restarted API only (884871 → 899857) so `audio_metrics.fusion_recent` is live; Visual/avatar untouched. Awaiting one repeated test ('dạ' once after the greeting, then silence).
- First "dạ" test with the live ring: the 60-entry ring was entirely plain silence rows by the time it was read (the session kept running), so the word's rows were gone. Session totals: gate `locked: true`, source `asd`; reasons `speaker_unlocked` 216, `kept` 15, `kept_onset` 4, `kept_tail` 6; verdicts ACCEPT 38, REJECT 10; no `kept_short_first`. Not enough to say where the one-word answer was lost.
- Fixed the diagnostic (test-first, 86 focused tests pass): `audio_metrics.fusion_recent` now skips plain `silenced_no_voice` rows and keeps 200 entries, so a word stays visible for the rest of a session. Needs one more API restart and one more test.
- After an idle/no-microphone check (the user's mic-off reached the API about a minute late over the SSH tunnel), restarted API only (899857 → 904090) with the filtered 200-entry `fusion_recent`. Visual/avatar untouched.
- Live "dạ" test with `fusion_recent` (laptop camera, Pet): the word lasted ≈0.56 s and produced 7 consecutive ACCEPT verdicts with ASD probabilities 0.40, 0.44, 0.60, 0.63, 0.67, 0.72, 0.96 (mouth ≈1.0); every output row was `speaker_unlocked`, `heard: false`. Root cause of the miss: `FusionGate._pre_lock_frame` sets `row_asd_track` only when the ASD probability ≥ 0.7 (`confirmed`), so only the last 2 of the 7 rows carry the guest's face id; the others are ACCEPT through the mouth-activity fallback (`asd_middle`) with `track_id=None`, whose audio `FusionPreroll` zeroes. The 3-row release therefore never sees 3 confirmed rows in one short word, because ASD confidence ramps up over the word. The 6-row lock fails for the same reason. The change needs a decision on how to count rows (asked of the user).
- User: "speaking longer is still not accepted". Next session's ring (laptop device camera): a ~0.7 s utterance had 4 onset rows REJECT (ASD 0.06–0.29, mouth 1.0), then 6 rows ACCEPT (ASD 0.95–0.97) which formed the lock; 6 `kept` + 3 `kept_tail` rows reached native, the first ≈0.3 s was dropped. Same ramp as the one-word test (0.40 → 0.96). Hypothesis (not measured): video arrives later than audio in device-camera mode (laptop JPEG frames over the SSH/Tailscale tunnel), and Fusion waits at most `asd_wait_secs` 0.12 s (Audio library limit), so the first rows of each utterance are judged on stale, mouth-closed frames; earlier sessions also showed `asd_late` and `asd_wait_timed_out`. The kiosk's local C920 should have far less video delay. Neither the short-answer relaxation nor the lock helps while onsets are rejected; awaiting the user's choice of target camera before changing Fusion timing.
- User chose the counting rule: a short first answer is released when it has ≥3 ACCEPT rows of which ≥2 are ASD-confirmed (≥0.7) on the guest's own face; still blocked if another face has confirmed speech or voices overlap. Their earlier remark "speaking longer is still not accepted" was traced to the same ASD ramp; my video-delay hypothesis was withdrawn because the rejected onset rows had mouth activity 1.0 from the same frames (video was current), so this also happens on the C920.
- Implemented test-first in `FusionPreroll` (`SHORT_FIRST_ROWS = 3`, `SHORT_FIRST_ASD_ROWS = 2`): ACCEPT rows without a face id keep their audio aside ("loose") and are used only by the short first answer; the normal lock replay still uses only face-id rows. 15 preroll tests; focused voice/Fusion suites pass; Ruff clean. Real `FusionGate` probe with the measured "dạ" ramp (25-frame ASD window): 7/7 rows released as `kept_short_first` (5 without face id + 2 with), a single confident row blocked, the same word from another face blocked. Not yet deployed (needs API restart). Known remaining limit: on a longer first sentence, onset rows the gate REJECTs (ASD < 0.3 at speech start) are already silenced inside `Audio/` and cannot be recovered host-side.
- After an idle/no-microphone check, restarted API only (904090 → 918049) with the ramp-aware short first answer (≥3 ACCEPT rows, ≥2 ASD-confirmed). Visual/avatar untouched.
- User: the guest's own transcript bubble ("Bạn: …") appears slower than usual. Not yet measured. Candidate seen in counters: the native input queue (`FilteredTrack`) has reached 480/960/2180 ms backlog, which happens when Fusion releases held rows in one burst (lock replay, short-first release) and the track drains them at real-time pace. Added (test-first, 99 focused tests pass) to `fusion_recent`: `q` = current native-input backlog in ms on each heard row (`FilteredTrack.metrics.buffer_ms`), and `{tr: user|assistant, final}` when the first and final transcript of a turn arrive (time only, never text). Needs an API restart and one test to measure speech-end → transcript.
- User: the first sentence of Trend's reply is cut. Hypothesis (not measured): Trend's own voice from the laptop speaker re-enters the laptop microphone and passes Fusion after the lock (the previous session forwarded 18 rows while the user says they were silent); native treats it as the guest talking over Trend, `userTurn/started` interrupts the speaker, and `SpeakerTrack.interrupt()` discards the queued reply — with the 0.5 s playout buffer, that is the opening sentence. This may also explain "no reply to 'dạ'". Added (test-first, 107 tests incl. Pet browser) `fusion_recent` entries `{turn: user, dropped_ms}` / `{turn: assistant}` so a session shows whether interruptions happen while Trend speaks and how much reply audio each one discards. Needs an API restart and one session; no behavior change yet.
- After an idle/no-microphone check, restarted API only (918049 → 932164) with turn/interruption and transcript timing in `fusion_recent`. Visual/avatar untouched.

## Stack restart observed at 23:58 and `av_fusion` failures stop — 2026-11-03/04

- Found while onboarding from `/tmp/openaimk-audio-handoff-2.md`: all four processes were restarted at 23:58:15–16 by someone other than this agent (not recorded before). Old → new: visual 881192 → 939008, avatar 881232 → 939054, API 932164 → 939074, `av_worker` → 939126. The agent did not restart anything.
- Before the restart `kiosk-api.log` had 647 `Voice connection failed at av_fusion` lines (last at line 110806; the new API starts at line 110902) and the UI waited for A‑V. After the restart: no new failures, `voice_ready: true`, gate `locked: true`, source `asd`, with a live session at 00:01.
- Root cause of the failures and of Visual's `1011 (internal error)` handler errors is still unknown. The last `1011` line (137096) sits just before the new Visual's startup, so it most likely comes from the old process (not proven). Visual (pid 939008) used ≈713% CPU at 3.5 min with an active session; the handoff recorded ≈4.4 cores after 77 min. Not interpreted. Watch Visual CPU and `1011` after 30–60 min; the earlier failure appeared after ≈77 min.

## Voice stuck at "Đang kết nối giọng nói… AV": no face reaches Fusion — 2026-11-04

- Stack restarted at 08:03 by someone else (visual 174879, avatar 174899, API 174939, `av_worker` 174989). The kiosk showed "Đang kết nối giọng nói… AV" again: 9 `Voice connection failed at av_fusion` since that start. Each one is `asyncio.wait_for(ready, 12)` in `av_transport._session_command`: the worker's `begin` waits up to 10 s for `media_ready()` and never replied in time. `av-worker.log` had no line after 08:03 (no worker exception, no ASD disconnect).
- Read-only Visual probe at 09:10: ping 0 ms, faces stream fresh (age 0.01–0.10 s), but 60/60 face events had no track and 31 `no_person` events; monitor frames 29.6 fps (C920 rate; the device path sends at most 15). The Visual log shows, at each attempt, `source local -> remote (stream …)` immediately followed by `remote -> local (… released)`. The `1011` handler errors line up with those teardowns (cancelled clients); they look like a consequence, not the cause. Cause of the release is still unmeasured: a probe waiting for a live session timed out because no session started.
- Found `.venv/bin/python` re-pointed at 08:13 (not by this agent) to system Python 3.15 (`/usr/bin/python3`), where `aiortc` cannot import (`_cffi_backend` only built for 3.12); tests and the next API start would fail. With user approval, restored the symlink to `~/.local/share/uv/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12` (matches `pyvenv.cfg` and `Visual/.venv`). `.venv/lib/python3.15/` left untouched. Running processes were unaffected (they started on 3.12.14).

## Device camera over WebRTC — 2026-11-04

- User chose to send "Camera thiết bị này" over WebRTC instead of JPEG packets on the kiosk socket ("làm luôn", design questions skipped). My calls: Visual's interface is unchanged; the API decodes the video and hands Visual the same 640x480 JPEG + wall-clock header as before. Socket JPEGs remain the fallback while WebRTC is not delivering. Microphone transport unchanged.
- Backend `trendcoffee/camera_rtc.py` (`CameraPeer`): answers a browser send-only video offer (aiortc), keeps at most 15 fps, encodes 640x480 JPEG with PyAV mjpeg (fixed qscale 5, ~0.7–1.4 ms/frame, in a worker thread; root venv has no numpy/cv2), skips frames >256 kB, a failing Visual send does not stop the reader. Metrics `audio_metrics.camera_transport` = frames, forwarded, send_errors, oversize, max_gap_ms (kept across guests). `InteractionHost`: `camera_offer` command (device mode only, else `invalid_camera_offer`), closed on renegotiation and disconnect; `camera()` (socket JPEG) is ignored while WebRTC frames arrived within 1 s; both paths go through `camera_frame()` to Visual.
- Frontend `frontend/src/cameraRtc.ts` (`RtcCamera`): send-only video transceiver, `maxFramerate` 15, `maxBitrate` 1.5 Mbps, negotiated over the kiosk socket after auth (and after a late camera start); `useKioskVoice.ts` stops socket JPEGs while it is connected; closed on shutdown / camera source change.
- Tests (backend first seen failing with the module missing): 7 in `tests/test_camera_rtc.py` (real aiortc loopback → decodable 640x480 JPEG, offer without video refused, 15 fps cap on a 30 fps fake-clock camera, send errors survive, host offer/refusal/close, socket fallback gating); 4 in `cameraRtc.test.ts`. `tests/test_device_camera_browser.py` now runs real Chromium twice: WebRTC (peer connected, ≥10 frames forwarded, 0 socket JPEGs in the following second; 2 socket JPEGs before it connected; 25 frames/2.5 s, 9.9 fps with connection setup included) and socket fallback with WebRTC refused (29 frames, 11.2 fps). The mic-off stop check now waits 300 ms instead of 200 ms before counting. I did not see the browser test fail against the old build.
- Verification: 110 focused backend tests (camera, speaker, kiosk runtime/socket, local camera, worker queue, preroll, tone, native peer), 54 frontend tests, typecheck, oxlint, Prettier, Ruff check, Ruff format on touched files. Built with `npm run build` (`emptyOutDir: false`, old hashed assets kept). Not deployed: needs an API restart and a kiosk page reload. Not measured on the laptop/Tailscale path; this does not by itself explain or fix the `av_fusion` timeout above.
- Toward the `av_fusion` timeout: API log since 08:03 shows many `/api/kiosk` socket accepts without page loads between them (e.g. three within a few lines), i.e. the kiosk socket reconnects; each reconnect detaches the controller, cancels the API→Visual camera link and releases the device camera in Visual (matching `local -> remote` then `released` per stream). Uvicorn does not log socket closes and `_vision_loop` swallowed its exceptions, so the trigger was invisible. Added (test-first, `tests/test_vision_link.py` red then green) WARNING lines with wall time: `Visual camera link open/lost` (exception type, and `video_status` value when Visual refuses), `Kiosk controller attached/detached`, `Kiosk socket ended: <reason>` in `api.py`. WARNING because the API configures no logging (INFO is dropped). 113 focused tests incl. the two Chromium camera tests pass; Ruff clean. Needs API restart, then one live attempt, to read the cause.
- Whole stack restarted at 09:28:06 by someone other than this agent (visual 238312, avatar 238352, API 238372, `av_worker` 238429), after the venv fix and with the WebRTC camera code in `kiosk.py`/`camera_rtc.py` and the new build. The logging edits to `kiosk.py` (WARNING, 09:29) and `api.py` (09:30) came after it and are not active yet.
- Live session after that restart (laptop, device camera): `voice_ready: true` at 09:30, 0 `Voice connection failed` since the start, Fusion verdicts ACCEPT 20 / REJECT 7. `camera_transport`: 2327 frames received, 2115 forwarded to Visual, 0 send errors, 0 oversize, max gap 171.8 ms. Visual switched to the device stream once and released it once (session end), instead of a release after every first frame. Cause of the earlier failures is still not proven: Visual was restarted at the same time (as at 23:58, when a restart also cleared it), so this session does not separate "WebRTC camera" from "fresh Visual".
- After an idle/no-microphone check (3 reads, `session_active=false`), restarted API only (238372 → 277757) at 09:36 with the camera-link / kiosk-socket WARNING logs (`Visual camera link open/lost`, `Kiosk controller attached/detached`, `Kiosk socket ended`). `/health` merchant_api/live_pos_connected. Visual 238312 and avatar 238352 untouched. Awaiting a live session; if "Đang kết nối giọng nói… AV" returns, read those lines in `.runtime/kiosk-api.log` plus `Voice connection failed` and Visual `camera_router`.
- Live session after the 09:36 API restart (laptop, device camera, page reloaded, mic on): at 09:41 `voice_ready: true`, gate `locked` source `asd`, 0 `Voice connection failed`; `camera_transport` 1477 frames, 1354 forwarded, 0 errors, max gap 111.7 ms; verdicts ACCEPT 12 / REJECT 33, reasons `kept` 12, `kept_onset` 4, `kept_tail` 3. The new logs show every kiosk socket end in this window as `closed by browser` (09:37:09, 09:39:42, 09:39:48), each followed at once by a controller detach; the camera link to Visual opens with each attach (`local` for the page's first 1–4 s, then `device`). So the Visual `remote -> local (released)` lines in this window follow browser-side socket closes (page load / source change / mic off), not API-side failures. Not shown: whether the earlier `av_fusion` failures had abnormal closes, because the logs did not exist then. The original failure has not reproduced since the 09:28 stack restart; cause remains unproven. Visual `1011` handler errors still appear around each release (sender not traced).

## Pet fits its panel: tall narrow panel no longer clips the robot — 2026-11-04

- User (screenshot of the kiosk's Pet panel, about 358 px wide and tall): the Pet looks too large and its ears touch the panel sides; asked to scale it down a little to fit. Reproduced with real Chromium (`tests/test_pet_fit_browser.py`, new): the robot's distance from the picture edge was 3 px at 1440×900 (panel 358×653) and 0 px (cut) at 1440×1080 (panel 358×833); 34–59 px in shorter panels (1280×720, 1100×800) and 79 px in the wide stacked layout (820×900). Cause: the Pet picture fills the whole panel; the robot is about 0.775 times as wide as tall, so a tall narrow picture is limited by width and the robot touches both sides.
- Change (CSS only, `frontend/src/components/pet/pet.css`): `.pet-floating-body` is a size container; the Pet picture (and the fallback image) keeps its full width and its height is at most 125% of its width (`height: min(100cqh, 125cqw)`), centred. Short or wide panels are unchanged. At 1440×900 the picture is now 320×400 and the robot is 34 px from each side (was 3 px); at 1440×1080 also 34 px (was 0). Test asserts at least 8% of the picture width at each side at 1440×900, 1440×1080, 1280×720, 1100×800, 820×900: 5 pass (2 failed before, with the old CSS). Screenshots `output/pet/fit-*.png`. No logic, voice or Fusion change.
- Not covered: phone-width layouts (390–420 px), where the microphone button overlaps the lower part of the stage and hides the robot's feet; that is a separate layout issue and was not changed. The dev server was not used; changes served after `npm run build` (old hashed assets kept; reload the kiosk page).
- Existing `test_pet_selection_persists_and_voice_never_connects_talking_head[1440]` and `[375]` fail (`dblclick` waits for the canvas to become "stable" and never does, because of the floating animation). They fail identically with the previous `pet.css` restored byte for byte and rebuilt (2 runs), so they are not caused by this change. `src/index.css` was modified at 10:05 by someone other than this agent after these tests last passed earlier today; cause not investigated. The other 8 Pet browser tests pass.
- Cause of the two red Pet tests found (corrects the entry above, which suspected `index.css`): `PetAssistant.tsx` was edited at 08:24 on 2026-11-04 by someone other than this agent (floating body with `pet-hover-float` plus drag), after `test_pet_browser.py` was last green. The canvas now moves 12 px up and down all the time (measured y 193.5–205.5 per frame), so Playwright's "element is stable" wait before `dblclick` never ends. A/B in the same browser: with the animation stopped through CSSOM the double click passes; with it running it fails with "element is not stable" (a style tag cannot be injected, the page CSP blocks it). The `index.css` suspicion was wrong; it has no part in it.
- Fix is test-only: `dblclick(force=True)` with a comment in `tests/test_pet_browser.py`; the test still asserts the `celebrating` state follows and returns to `idle`. No product code changed. `tests/test_pet_browser.py` + `tests/test_pet_fit_browser.py`: 10 passed; Ruff clean. The float/drag change is not described anywhere else in this file.

## Invoice: AI ORDER notice and printing right after payment — 2026-11-04

- User: the printed bill/invoice must carry a fixed "AI Order … đợi 15 phút … nhận tại quầy" line, and asked why printing waits for the customer to request it (reference: OpenJarvis kiosk auto-print / AI order note).
- Read-only findings: printing already starts without a request. `_save_order` enrolls every created merchant order in `print_jobs`; the worker (`TREND_PRINT_QUEUE=GP-C180I`, merchant mode on) printed today's two paid orders automatically: placed 10:26:00 → job completed 10:27:45 (GP-C180I-13), placed 10:36:49 → 10:38:44 (GP-C180I-14); 0 `POST /api/orders/*/invoice` requests in the API log. The delay came from the queue: 185 `waiting` rows (174 with `merchant_rejected`, plus expired/pending QR orders) were re-polled at the merchant forever (every 10 s each, 8 rows per 2 s pass), ahead of a newly paid order.
- User decisions: put the notice in the merchant order description (like OpenJarvis's "AI order"), wording "AI ORDER / Quý khách vui lòng đợi khoảng 15 phút và nhận món tại quầy thanh toán. Cảm ơn quý khách!", and do both queue fixes.
- `merchant.py`: `AI_ORDER_NOTICE` + `order_description(order)` = notice, `Kiosk <order id>`, then the guest's order note. Validation of a guest order without branch accepts the new or the legacy (`Kiosk <id>[\n<note>]`) description, so orders placed before the change keep their payment/invoice checks.
- `invoices.py`: `wake(order_id)` sets the row to `waiting` with `next_check=0` (also from `abandoned`); `service.payment` calls it when the merchant reports `paid` (the QR panel polls every 3 s; the voice `kiosk_payment` tool uses the same path), so the next 2 s worker pass prints it. Unpaid orders older than 45 min (15 min QR + 30 min grace) become `abandoned` (error `payment_expired`/`payment_pending`/merchant code) and are not polled again; a paid order waiting for its invoice is never abandoned. No reprint path, no change to at-most-once spooling.
- Tests (red first): description exact text; legacy description still validates (regression guard); paid order seen by the kiosk prints on the next non-forced pass; expired and merchant-rejected old orders stop polling; late payment revives an abandoned order and prints once; paid order without invoice stays waiting; recent unpaid order stays waiting. 128 related backend tests pass (service, voice checkout, kiosk runtime/checkout, invoice printing, merchant, printer, categories); Ruff check/format clean.
- Not verified: whether TREND's invoice PDF actually prints the order description, and whether TREND limits description length (new description is 136 characters plus the guest note; order notes up to 1000 characters were already sent). Both need the first real paid order after deployment; tests use fixtures only. Needs an API restart; on the first pass after it, the existing stale rows become `abandoned` after one more merchant request each.

## Trend claims actions that never ran — root cause traced — 2026-11-04

- User: Trend says an item was added, an order created, a QR shown or payment done, but the screen shows nothing; happens at add-to-cart, order, checkout and payment.
- Evidence (read-only, today's 22 kiosk rollouts in `~/.codex/sessions/2026/11/04`, which hold transcript segments, `<realtime_delegation>` messages, Codex `custom_tool_call`s and outputs): of 66 Trend sentences that claim an action or screen state, 15 had no delegation to Codex and no kiosk tool call since the guest's turn (e.g. 10:53:19 "thanh toán giúp mình luôn" → "Bạn quét QR…" with an empty cart; 10:53:52 "Tạo lại đơn" → "Đơn … đã tạo xong"; 09:42 "Đã vào giỏ rồi đó"; 10:59/11:00 "Mình đã thêm … vào đơn rồi"), 2 followed a delegation with no tool call in the window (not yet inspected), 0 followed a tool error, 49 followed a tool call. When Codex is delegated, the tools work (10:54:34 add → checkout → QR).
- Root cause: the realtime voice layer (V3, `VOICE_INSTRUCTIONS`) decides on its own whether to delegate; when it does not, it composes the result itself, often copying the success sentences that appear in its prompt and earlier turns. Nothing on the host checks that a kiosk tool ran before such a sentence is spoken. Not a recent regression: Codex CLI 0.166.0 since 2026-10-30; skipped delegations also on 11-02 and 11-03. `thread/realtime/start` (v3) offers no "always delegate" option (checked the experimental protocol schema: delegationAckFiller, codexResponseHandoffMode, clientManagedHandoffs, initialItems, prompt, …).
- No change made yet; awaiting the user's choice of fix.
- User chose both fixes (host check + prompt), measured.
- Host check, test-first (`tests/test_claim_guard.py`, 23 tests; module `trendcoffee/claim_guard.py`): a Trend sentence with completed-result wording (QR/created/sent/paid/added/in cart/updated/on screen) is backed only if a kiosk tool ran after the guest's latest request began (2.5 s allowance; guest utterances under 3 words continue the current request). Offline replay of 2026-11-03/04 rollouts: 23 unbacked results caught; the two true restatements that a plain rule flagged (09:49:00 after "nhé", 10:54:53 "Chắc chưa") are no longer flagged; one arguable explanation (09:04:48) remains flagged. In `_open_voice`: on an unbacked result the speaker queue is interrupted, the rest of that reply's audio is dropped until the next assistant turn, the browser gets the existing `voice_turn` user interruption, `audio_metrics.unbacked_claims` and `fusion_recent {claim: unbacked}` count it, a WARNING is logged, and `CodexVoice.append_text` sends a developer note (`thread/realtime/appendText`) asking the voice layer to delegate the latest request now. The note is sent from a task because transcript events arrive from Codex's reader loop. Checked on transcript deltas and again on the final transcript.
- Prompt, test-first (`test_the_voice_layer_states_results_only_by_relaying_codex`): `VOICE_INSTRUCTIONS` now starts with the rule that the voice never knows kiosk state, states results only when relaying Codex's result for the latest request, delegates otherwise and never repeats an earlier result as new. Exact QR/paid sentences unchanged (locked test still passes); both realtime start paths use the same text for `prompt` and `initialItems`.
- Verification: 126 voice/kiosk/speaker/camera/native tests, 33 prompt/checkout tests, 89 of 90 Pet browser/socket/invoice/merchant/service tests (the failing Pet `[375]` test passed 2/2 when rerun alone; known flaky page load); Ruff check clean; Ruff format clean on touched files (pre-existing drift in `test_live_tables_browser.py`, `test_reference_cart_browser.py` untouched).
- Not measured: how much of an unbacked sentence is already heard before the stop (depends on transcript vs audio timing; Pet has a ~0.5 s playout buffer, Avatar 3D uses socket PCM), whether the realtime model acts on the developer note, and the prompt's effect on the rate. Plan: after an API restart, compare `unbacked_claims` and the rollout replay (`claims.py`-style) on new sessions against the 2026-11-04 baseline (15 unbacked of 66 result sentences, 22 sessions). Needs an API restart (also activates the invoice changes above).

## Voice A‑V wait again; camera choice persisted; API restart — 2026-11-04

- 11:20 user: "Đang kết nối giọng nói… / Đang chờ camera thấy rõ khuôn mặt và kết nối A‑V… / Đang chờ micro". New logs: every attach since 10:22 used `camera local`; 40 `Voice connection failed at av_fusion` since the 09:36 API start. The user then said they were working at the kiosk's C920, so my first reading ("nobody in front of the C920") was wrong for that moment and is withdrawn.
- Read-only probes: 11:23:25 (mic just turned off) Visual saw no person (61/61 empty face events) with changing C920 frames (mean abs diff ≈1.6 per frame, 31.5 fps, not frozen); 11:24:31 (session active) 44/60 face events had tracks, 39 live tracks, 22 `person_near`. The worker's `media_ready()` also needs a live face within 0.8 m in the nearest faces event (`FaceTrackBuffer.anchor(now, 0.8)`) and the ASD bridge ready; which condition failed is not yet measured. A background probe now records per second: face events, live faces, live faces ≤0.8 m, nearest distance, and the API's failure lines for the next session.
- Camera source choice is now kept per browser (user decision), test-first: `tests/test_device_camera_browser.py::test_the_chosen_camera_source_survives_a_page_reload` failed before (reload reverted to "Camera tại kiosk"), passes after; a browser that never chose still starts on the kiosk camera. `useKioskVoice.ts` stores `trendcoffee.cameraSource` (try/catch like the voice preference). 54 frontend tests, typecheck, oxlint, Prettier; 3 device-camera Chromium tests pass. Built (old assets kept).
- After waiting for one minute of idle (`session_active` and `microphone_receiving` false; a first idle window at 11:23:53 was skipped because a guest reconnected), restarted API only (277757 → 662208) at 11:25 with: AI ORDER description + paid-first/abandoned print queue, claim guard + voice prompt rule, camera choice persistence (page reload needed). `/health` merchant_api/live_pos_connected. Visual 238312 and avatar 238352 untouched.

## Invoices failed after the AI ORDER change: stale MCP invoice worker — 2026-11-04

- User at 11:31: "bây giờ không in hóa đơn". Orders created after the 11:25 API restart had print jobs `failed` with `merchant_order_mismatch` (terminal), including paid order 7a0305c952 (11:29:37 +07). The running API's validation passed for all of them (read-only re-check: slug, description, type, subtotal, items).
- Cause (introduced by the description change): a second invoice worker. `trendcoffee mcp` (pid 173344), started 08:01 by the Codex app-server daemon from `.codex/config.toml`, runs `invoice_worker` on the same database with code loaded at 08:01; its `validate` accepted only the legacy `Kiosk <id>` description and marked the new orders failed. Restarting the API does not restart this process.
- With user approval: stopped 173344 (no other `trendcoffee mcp/serve` left except API 662208), then requeued the four never-spooled jobs (`failed`, `merchant_order_mismatch`, `job_id` NULL, orders after 04:25 UTC) to `waiting`, next_check 0. The paid order printed through the API worker: CUPS job GP-C180I-15 at 11:33:34; the three unpaid orders keep waiting.
- Lesson: merchant/invoice code changes need both the API and the MCP server (Codex daemon child) restarted; otherwise two code versions process the same print queue. Not automated yet.

## av_worker names the failing media condition — 2026-11-04

- Pattern so far: the `av_fusion` timeout ("Đang chờ camera thấy rõ khuôn mặt và kết nối A‑V…") appeared about 1–2 h after each API start (08:03 → 09:10; 09:36 → by 11:20, 40 failures) and cleared after each API restart (the worker is the API's child). At 11:24:31 Visual reported 39 live faces while the voice still failed; at 11:27:56 after the restart a live face at 0.25–0.32 m and voice ready. Root cause unknown because the worker logged nothing.
- Test-first (`tests/test_av_worker_queue.py::test_a_media_wait_names_every_condition_that_is_missing`, red then green): `Worker.media_missing(now)` lists `no_stream`, `asd_bridge_not_ready`, `no_faces`/`faces_stale`/`no_live_face_within_0.8m`, `fusion_tasks_stopped`; `media_ready()` is now `not media_missing()` (same conditions as before). `media_report()` writes one stderr line to `.runtime/av-worker.log` with the time, stage (`begin` 10 s timeout or failed `check_ready`), the missing conditions, face count/live count/nearest distance and the ASD bridge state (ready/terminal/closed/version). Numbers and states only. 87 worker/Fusion/kiosk tests pass; Ruff clean.
- Needs an API restart to take effect. Next occurrence: read `grep 'media not ready' .runtime/av-worker.log`.
- After one minute of idle (user turned the mic off; background idle check), restarted API only (662208 → 679206) at 11:51:10 with the av_worker media diagnostics; new av_worker 679215. `/health` merchant_api/live_pos_connected. Visual 238312 and avatar 238352 untouched. MCP server (`trendcoffee mcp`) is not running; the Codex daemon starts it on demand with current code.

## Pet floats higher inside its stage — 2026-11-04

- User: `pet-floating-body` should float higher; scope = up to the top of the panel (screenshot of the panel's top with the "Mic off" line). My reading: the float may rise as far as the top of the Pet's stage and no higher; the stage (`.avatar-stage`, overflow hidden) starts below the "Mic off" line and clips anything above it, so the Pet never covers that line. Changeable: the cap below.
- Measured before: the float rose only 14 px (keyframes −10/−4/−12 px) although the robot's highest point rests 90 px (1440×900), 180 px (1440×1080), 32 px (1280×720) and 40 px (1100×800) below the stage top.
- Change (CSS only, `frontend/src/components/pet/pet.css`): the container query box moves to `.assistant-pet` (the stage-sized parent) so `.pet-floating-body` can size its float from it. `--pet-room` = space above the picture + 9% of the picture height (the robot's own top margin, measured 10%); `--pet-rise` = clamp(12 px, room − 4 px, 44 px); the keyframes scale the old −10/−4/−12 px shape by the rise. The picture sizing from the earlier fit change (`min(100cqh, 125cqw)`) is unchanged, now through `--pet-picture`.
- Test-first (`tests/test_pet_fit_browser.py::test_the_pet_floats_higher_but_never_above_its_stage`, 4 sizes; red first: 14–15 px rise): animation paused at its rest and highest phase in real Chromium, robot's highest pixel measured inside the stage image. After: rise 47 / 47 / 26 / 34 px, highest point still 43 / 133 / 6 / 6 px inside the stage (test requires ≥2 px and a rise of at least min(40, room − 10)). Screenshots `output/pet/float-rest-1440x900.png`, `float-peak-1440x900.png`.
- Verification: 14 Pet browser tests pass (the 2 earlier failures were fixed by the `dblclick(force=True)` change); 54 frontend tests, typecheck, oxlint, Prettier, Ruff. Built with `npm run build` (old assets kept); reload the kiosk page. Not changed: the drag range (±65/±45 px) can still push the Pet out of the stage on a short panel; the Wobnimo mouth/eye animation; no logic or voice code.
- User asked for a higher float ("cao hơn"). Cap raised from 44 px to 90 px in `pet.css` (`--pet-rise: clamp(12px, room − 4px, 90px)`); test-first: the float test now requires a rise of at least min(80, room − 10) and failed first at 1440×900 and 1440×1080 (47 px). After: rise 84 / 93 / 27 / 34 px at 1440×900 / 1440×1080 / 1280×720 / 1100×800, the robot's highest point 6 / 87 / 5 / 6 px inside the stage at the top of the float (the Pet nearly touches the stage top at 1440×900 and still stays under the "Mic off" line). Screenshot `output/pet/float-peak-1440x900.png`.
- Fix to the test from this change: the side-margin test (`test_the_pet_fits_inside_its_panel_with_room_at_the_sides`) was phase-dependent: at 1440×900 it failed once because, with the higher float, part of the canvas box reached over the "Mic off" line and that text counted as robot pixels. It now measures with the float paused at rest; 3 consecutive runs 9/9 pass. 14 Pet browser tests, 54 frontend tests, typecheck, oxlint, Prettier, Ruff pass; built (old assets kept), reload the kiosk page.

## Kiosk Codex threads: readable names and archive at session end — 2026-11-04

- User (screenshot of Codex's session picker, Filter Cwd / Active / Sort Updated, full of `<realtime_delegation> <input>…` rows): asked how to handle voice/Codex sessions; chose naming and archiving at session end; retention/deletion declined ("no need"), so nothing is ever deleted by the kiosk.
- Before: each guest session starts a Codex thread; Codex stores a rollout per thread (1434 kiosk rollouts, 70 MB, 53 on 2026-11-04, among 151 `codex-tui` operator sessions); the picker title is the first message, i.e. the XML. Nothing named, archived or removed them. Rollouts hold the guest's spoken text (local only).
- Change (test-first, `tests/test_codex_threads.py`, 4 red then 5 green): `CodexVoice.stop_voice` now also sends `thread/archive` after `thread/realtime/stop` and `thread/unsubscribe` (failures ignored); new `CodexVoice.name_thread` (`thread/name/set`, cosmetic, never raises). `InteractionHost`: when a guest's thread is bound it is titled `Kiosk HH:MM — đang phục vụ` from a background task (a hung request cannot delay the greeting, tested); at session end or a voice reconnect `_retire_voice` titles it `Kiosk HH:MM–HH:MM` and then stops (= archives) it. Unused warm-up threads are archived by `stop_voice` too. `session_wall` stores the guest session's start.
- Live check with the real Codex app-server and one empty throwaway thread (no turn, no tool, no merchant; deleted afterwards): the title is stored; after `stop_voice` the thread is absent from `thread/list` (archived=false) and present with its title under archived=true; its rollout moved to `~/.codex/archived_sessions/rollout-…jsonl`. An empty thread has no rollout until its first message.
- Effect on tooling: new kiosk threads now end up in `~/.codex/archived_sessions/` instead of `~/.codex/sessions/YYYY/MM/DD/` once the call stops. Analysis scripts (the claim/transcript replays) must read both locations. Existing 1434 threads were not touched (still listed as active); archiving them in bulk is possible on request.
- Verification: 126 related backend tests pass (kiosk runtime/socket/checkout, speaker, claim guard, voice prompt/start, native peer, camera, vision link); Ruff clean. Needs an API restart; the first new guest session after it shows the new titles.
- After three idle reads (`session_active` and `microphone_receiving` false), restarted API only (50494 → 117400) at 14:36:08 with thread naming/archiving, the claim guard, the AI ORDER/print-queue changes and the av_worker media diagnostics; new av_worker 117406. `/health` merchant_api/live_pos_connected. The user allowed a full-stack restart, but only the API carries these changes, so Visual 50434 and avatar 50454 were left alone. Found on the way: Visual/avatar/API had been restarted at 13:25:22 by someone other than this agent.
- Three `trendcoffee mcp` processes exist (49004 from 13:23:53, 106758 from 14:23:09, 108779 from 14:23:59, all children of the Codex app-server daemon); each runs an invoice worker on the same database. All started after `merchant.py`/`invoices.py` were last edited (10:52), so none has the stale validation behind the 11:30 incident; double printing is prevented by the database compare-and-set (`tests/test_invoice_printing.py`). No print job failed since then (last `failed` row is from 2026-10-28).

## Guest identity principle confirmed — 2026-11-04

- User decision: a kiosk session and its Codex conversation serve whoever is the current guest at that moment. No names or guest profiles; the same person returning later is a new guest; no face or voice data is kept between sessions (confirmed as intended). Attribution stays: face `track_id` → session token/generation → Codex thread → tools scoped to that token; the per-session speaker lock in Fusion. Linking a thread to its orders (proposed) was not requested and is not implemented.

## One guest, one Codex thread across voice reconnects — 2026-11-04

- User: a voice drop and reconnect mid-session must not split the conversation into several rows. Before: every `_connect_voice` attempt ran `_disconnect_voice` (stop + archive the thread) and `_open_voice` created a new thread; failed attempts (e.g. the `av_fusion` timeouts) also made a new, empty thread each time.
- Live check first (real Codex app-server, one throwaway thread, two silent calls, no guest/tool/merchant, thread deleted): a second realtime call on the same thread after `thread/realtime/stop` started in 2.2 s (first call 2.8 s).
- Change, test-first (`tests/test_codex_threads.py`, 6 new: 4 red then green, 2 guards): `CodexVoice.end_call` stops only the realtime call (peer closed, `thread/realtime/stop`); `CodexVoice.resume_thread` rebinds the new call's handlers to a thread this app-server process created and still holds (else `voice_thread_not_resumable`; `_thread_process` maps thread → process). `InteractionHost`: `_drop_call` ends the call and keeps `thread_id`; `_open_voice` resumes the guest's thread when it can (else retires it and creates a new one, titled as before); `_connect_voice` keeps the thread after camera/microphone/A‑V failures and replaces it only when the failure was at `codex_thread`/`codex_voice` (the thread could not carry a call). Fakes without `end_call` keep the old behaviour. The thread is stopped, titled `Kiosk HH:MM–HH:MM` and archived once, at session end.
- Mid-session drops are now logged: `Voice call dropped at HH:MM:SS (closed|error, reason …); reconnecting on the same thread` (WARNING, `kiosk-api.log`), so the cause and rate of drops can be measured next.
- Verification: 160 voice/kiosk/Fusion/worker tests, 8 Pet and device-camera Chromium tests, Ruff clean. Not verified live: a real mid-session drop and reconnect on the same thread (only the protocol step was checked). Needs an API restart.

## Reverted: Pet float height change — 2026-11-04

- User (angry): never asked to make the Pet float or to change its pose; keep Volt at its default. My reading of "pet-floating-body expected pet floating height more … scope top panel" as "float higher" was wrong.
- Reverted `pet.css` to the state before the float change (the 12 px `pet-hover-float` keyframes −10/−4/−12 px that existed since the undocumented 08:24 `PetAssistant.tsx`/`pet.css` change; container on `.pet-floating-body`); removed `test_the_pet_floats_higher_but_never_above_its_stage`. Kept the earlier user-requested fit sizing (`height: min(100cqh, 125cqw)`) and the side-margin test measured at rest. Built (old assets kept); 10 Pet browser tests pass. Reload the kiosk page.
- Open question to the user: the remaining 12 px float and the drag-to-move were not added by this agent (08:24 change, not in this file); whether to remove them for a fully default Volt, and what "pose" change they saw, is pending.
- User decision: remove the hover float, Volt stands still (keep drag-to-move). `pet.css`: `pet-hover-float` animation, its keyframes and the paused-while-dragging rule removed; `.pet-floating-body` stays as the sizing container. Test-first: `test_volt_stands_still_without_a_page_float` (no animation on `.pet-floating-body`, canvas y unchanged over 1.5 s) failed before, passes after. The persistence test's `dblclick` is back to a plain `dblclick()` (the float was the only reason for `force=True`); the side-margin test no longer needs to pause an animation. 11 Pet browser tests pass; Prettier/Ruff clean; built (old assets kept). Volt's own Wobnimo animation, click = poke, double click = celebrating and drag are unchanged.

## "Đang chờ camera… A‑V" again: the worker's reply reader dies silently — 2026-11-04

- 15:11 report (bug back, 40 min after the 14:36 API restart). Evidence (read-only): 20 `Voice connection failed at av_fusion` since 14:36, all `TimeoutError` from the 12 s wait for the worker's `session_ready` in `FusionProcess._session_command`; `av-worker.log` has 0 `media not ready` lines (the new diagnostic never fired, so the worker never reached its own 10 s face wait) and nothing after 14:36:28; the worker (pid 117406) is alive, 1.5% CPU, 59 threads all idle (stdin reader thread waiting in `anon_pipe_read`, event loop in `ep_poll`); both IPC pipes have 0 unread OS bytes (not conclusive: asyncio buffers data in memory). So the worker is idle and its replies are not reaching the `begin` waiter.
- Defect found in `FusionProcess._read` (the API's one task that reads the worker's JSON lines): any exception ended it silently (`except (Exception, CancelledError): pass`) — a non-JSON line on the pipe (a C library writing to fd 1), a line over the 2 MB stream limit, a non-dict JSON value, or any exception from the kiosk's `fused` event handler (unguarded `b64decode` and `await codex.append_audio(...)`, which can fail when the native call closes). Nothing restarted the reader and `start()` returns at once for a live process, so every later `begin` waits 12 s and times out until the API is restarted — matching "after 1–2 h, only a restart fixes it". Not proven to be the trigger in this incident (no log existed); proven to be a real way to reach exactly this state (tests below fail before the fix).
- Test-first (`tests/test_fusion_reader.py`, 6 tests, 5 red then green): a non-JSON line, a non-event JSON value and an over-long line are skipped and logged and later replies still arrive; a failing event handler does not end the reader and later events are delivered; a `fatal` event still ends the reader and fails the wait (kept); a reader that ended while the worker lives makes `start()` stop and respawn the worker (safety net, logged `reader had ended…`); the reader logs `av_worker reader ended (worker returncode …)` when it ends. 150 related tests pass; Ruff clean.
- Needs an API restart. If the symptom returns afterwards, `kiosk-api.log` will name the cause (`not a JSON event`, `over-long line`, `event handler failed …` with traceback, `reader ended`) and `av-worker.log` the media condition (`media not ready …`).
- Follow-up the same afternoon (user: "fix, stop explaining"): the first guest session after the 14:36 API restart (15:00) already failed — not a decay after 1–2 h. A real standalone av_worker (same code and models, fake Visual URL so the live Visual was untouched; GPU had room) answers `begin` correctly: error after 10.0 s when no face is available, no non-JSON line on its stdout, 20 s to load. So the worker side works; the silence is between the API and the worker. Root cause of the silence in the live incident is not proven (no log existed).
- Fixes (test-first, 9 tests in `tests/test_fusion_reader.py` incl. 3 for this, 154 related tests pass): the worker now logs the traceback and duration of a failed or successful `begin` (`[av_worker] begin failed after …`, `begin ready after …`; it used to swallow the exception); the API waits 15 s (was 12) for any worker answer; two consecutive silent commands stop the worker and the next session starts a fresh one (`av_worker did not answer … / is not answering; stopping it…` in `kiosk-api.log`) — an `error` answer (no face yet) never counts as silence; plus the reader fixes above (survives a bad line or a failing handler, restarts the worker if the reader ended). Net effect: the kiosk recovers by itself within about two attempts instead of staying stuck until the API is restarted.
- Needs an API restart (the stuck one at 15:11 is cleared by it too).
- After three idle reads, restarted API only (117400 → 158232) at 15:23 with the worker self-heal, the reader fixes, `begin` logging in the worker, one Codex thread per guest across reconnects, the stand-still Volt build and the earlier changes; new av_worker 158241. `/health` merchant_api/live_pos_connected. Visual 50434 and avatar 50454 untouched. If "Đang chờ camera… A‑V" returns: `grep -E 'did not answer|not answering|reader|event handler|not a JSON' .runtime/kiosk-api.log` and `grep -E 'begin (failed|ready)|media not ready' .runtime/av-worker.log`.

## New sessions read: slow replies and results spoken but not shown — 2026-11-04

- User: Trend is slow and sometimes only reads search results without showing them. Read 41 kiosk sessions of 2026-11-04 (199 guest turns; active and archived rollouts).
- Speed, measured: guest → first speech (acknowledgement) median 2.4 s (p90 5.7); guest → spoken result median 12.5 s (p90 18.7, max 39.9). Kiosk tools themselves are fast (median 0.2 s per turn, max 4.7 s). Per delegated request: delegation → first tool call 2.1 s; each extra sequential tool call adds a model round trip of 1.8 s median; last tool result → Codex final answer 1.7 s; Codex final answer → Trend speaks it 5.3 s median (p90 10.2) — the largest single part, in the realtime voice layer. Requests with 1 / 2 / 3 sequential tool calls reach Codex's final answer in 4.3 / 8.4 / 10.9 s (76 / 58 / 9 requests); the model calls one tool per script. Nothing changed for speed yet: the remaining levers are the user's baseline (gpt-6-luna medium, Fast off) or prompt/tool-flow changes; awaiting the user's choice.
- Not shown, measured: 20 of 90 replies that named menu items or prices had no display tool behind them (advice/search answers from the catalog in the prompt, and replies the voice layer composed without delegating). Fix, test-first (`tests/test_spoken_items.py`, 8 tests, red then green): `claim_guard.spoken_items(text, catalog)` finds catalog drinks named in a reply (spoken order, names under 6 characters ignored, a name inside a longer matched name dropped, at most 6). At the end of a Trend reply that names drinks while no kiosk tool has answered the guest's latest request, the host waits `show_delay` (4 s) and, if still no tool ran and the session is unchanged, shows those drinks with the same `view: menu` event `kiosk_menu` uses; counted in `audio_metrics.shown_for_speech`. Replay of today's transcripts: 20 replies would now show their drinks; 3 acknowledgements are left to the tool that followed within 4 s (no flicker). Related suites pass; Ruff clean. Needs an API restart.
- API restarted only after one minute of idle (background check) at 15:40:02: 158232 → 168161, with show-what-is-said. Visual/avatar untouched.
- User chose two speed directions: merge cart + checkout, and find the 5.3 s answer-to-speech part.
- Merge, test-first (3 new tests in `tests/test_voice_checkout.py`, red then green): `kiosk_checkout` accepts `lines` (same schema as `kiosk_cart` add, shared `LINES`), adds them to the cart and places the order in the same call; `INSTRUCTIONS` now asks for one `kiosk_checkout` call with `lines` and verification of the returned order lines (kiosk_cart only to change the cart without ordering; "never checkout an older cart" kept). Real-model evaluation (`output/checkout-flow/evaluate.py` copy with a `two` case; GPT-6-Luna medium, temporary database, mocked merchant, no real order): every after-run used 1 tool call instead of 2, correct lines, QR shown. Codex time to its final answer: `two` 10.8 / 10.0 / 14.0 s before → 9.3 / 8.7 / 8.1 s after (median −2.1 s); `latte` 9.9 / 7.4 / 15.1 s before → 8 runs after, median ≈ 8.7 s (5.7–10.7 s, one 28.9 s outlier). Small samples; model variance is large.
- That outlier run (after) replied "Đơn đã được thanh toán." for a pending QR order; one before-run (latte 3) gave an empty reply. Whether the merge changes the error rate is not established (7/8 vs 2/3 correct). Added a host check regardless, test-first (3 tests in `tests/test_claim_guard.py`): the paid sentence is stopped unless a kiosk tool result in this call reported paid (`says_paid`: `payment_status`/`status`/`payment.status` = paid), with a developer note telling the voice to relay `kiosk_payment`'s real status or the QR sentence; counted in `unbacked_claims`.
- The "Codex final answer → Trend speaks it 5.3 s" figure was measured to the END of the spoken sentence (rollout transcript segments are logged when a segment finishes), so it includes the 2.5–3 s it takes to say the QR sentence; the real wait before speech is about 2–3 s, including the 0.5 s playout buffer the user accepted for clean audio. The earlier "guest → spoken result 12.5 s" is also measured to the end of the sentence. No realtime option was changed; no evidence that one would help.
- 197 related tests pass; Ruff clean. Needs an API restart (one-call checkout, prompt, paid guard).
- After three idle reads, restarted API only (168161 → 175733) at about 15:48 with one-call `kiosk_checkout` + prompt, the unverified-paid guard and the earlier changes; new av_worker 175739. `/health` merchant_api/live_pos_connected. Visual 50434 and avatar 50454 untouched. Check next: `audio_metrics.unbacked_claims` and `shown_for_speech` in `/api/kiosk/status`; Codex rollouts (now in `~/.codex/archived_sessions/` after a session ends) for guest → first tool call and calls per request (baseline 1.9 s; 1 / 2 / 3 calls = 76 / 58 / 9 requests).

## Search found the dishes but the screen stayed empty until the guest asked again — 2026-11-04

- User: a search needs two attempts; the first time Trend finds the dishes but only reads them out, the second time it shows them. Reproduced in the 15:20–15:53 conversations: 15:26:46 "Tìm cho mình những món có hoa" → `kiosk_menu({queries:["món có hoa"]})` → Trend said "trà nhài hoa cúc" → guest: "Hiển thị đi, hiển thị đi" → second call with `item_ids` showed it; 15:52:28 "tìm cho tôi món trà" → `kiosk_menu({queries:["món trà"]})` → "Mình đã mở thực đơn trà rồi" → guest: "Có cái gì đâu" → second call.
- Root causes (measured): (1) `menu_search` compared the whole phrase, so descriptive wording found nothing: "món có hoa", "món trà", "món có kem" returned 0 items (the words "món", "những", "các", "cái", "loại", "nào", "gì" were not ignored). (2) With 0 items the kiosk still sent `view: menu` with `item_ids: []` and the guest's wording as the search text; the screen treats `[]` as "show nothing", so the grid was blank, while Trend answered from the catalog snapshot in its prompt (the tool result carries the full catalog when nothing matches).
- Fixes, test-first (`tests/test_menu_descriptive.py` 5 tests, 3 red; `tests/test_spoken_items.py` +5, 1 red): those words are now filler in `menu_matching._FILLER` (named drinks still resolve exactly; a phrase with no matching dish still matches nothing); a search with no result now shows the whole menu (`item_ids: null`, `query: ""`) instead of an empty screen; the host remembers what the last display tool put on screen (`self.screen`) and, after a reply that names drinks, adds those drinks to a menu view that lacks them (keeps what was shown, menu order), after `show_delay` and only for a menu view made for the guest's latest request — cart, payment and other screens are never replaced, and the whole menu counts as showing everything.
- Replay on the 47 distinct text searches Trend ran on 11-03/04: "món có hoa" and "món trà" went from 0 items to 1 and 3; "món latte" now also adds Latte; 9 searches still match nothing (e.g. "kem tươi", "chè vải": not in the menu) and now show the whole menu instead of a blank screen. 204 related tests pass; Ruff clean. Frontend unchanged. Needs an API restart.

## Trend ordered nothing: the voice never delegated, then claimed a QR — kiosk now runs the request itself — 2026-11-04

- User screenshot/transcript (session 15:59:50, 16:00): guest "một latte mang đi" → Trend "để mình lên đơn ngay cho bạn đây" → 19 s later "Bạn quét QR trên màn hình để thanh toán nhé…" while the cart was empty. Rollout read: no `realtime_delegation`, no Codex turn, no tool call at all for that request — the realtime voice acknowledged and never delegated (the 15/66 pattern again, 2026-11-04 baseline). The claim guard worked (`unbacked_claims` 1, reply stopped; the first words were already audible) but the voice then only apologised and still did not delegate, so the guest got no order.
- Live check (real Codex, fixtures only: temporary database, mocked merchant, silent realtime call, no guest): a host-started `turn/start` on the guest's thread ran `kiosk_checkout` with `lines` 3.6 s later, posted one fixture order, and the realtime voice itself spoke "Bạn quét QR trên màn hình để thanh toán nhé." (184 audio chunks) — Codex answers of host-started turns reach the voice automatically.
- Change, test-first (`tests/test_claim_guard.py` +7: 5 red, 2 guards; 32 pass): when the guard stops a result claim, the kiosk starts a Codex turn itself with the guest's own words, the last 6 finished turns as context and the instruction to run the request with the kiosk tools and report only the real result (`CodexVoice.start_turn`, `claim_guard.recovery_turn`); it then tells the voice `TAKEOVER_NOTE` (do not delegate again, do not state a result, relay the result) instead of "delegate now". Once per guest request (and once per payment check); if Codex refuses the turn the old "delegate now" note is sent. An unverified "đã thanh toán" claim starts a turn that calls `kiosk_payment`. Not covered: a voice that acknowledges but never claims a result (e.g. says only "để mình xem") — nothing is run for that; measure first. Not run end to end: the full path (guard → turn → tools → spoken result) was unit-tested with fakes and its Codex step checked live; a risk to watch is a duplicate when the voice also delegates late (checkout repeats return the same order only if the cart is unchanged).
- 192 related tests pass; Ruff clean. A background job restarts only the API after one minute of kiosk idle and will load this code together with the menu-search fix; the API was last started 15:48.
- API restarted only (background job after one minute of kiosk idle) at 16:05:28: 175733 → 188841 (the job's own "new 182966" is a shell it matched by mistake; `kiosk.py status` and `ps` give 188841), after the last code edit (16:03:47), so it carries the descriptive-search fix, the never-empty menu view, the spoken-drinks-on-screen rule and the kiosk recovery turn. `/health` merchant_api/live_pos_connected. Visual 50434 and avatar 50454 untouched. Next check: `audio_metrics.unbacked_claims`, `shown_for_speech`; rollouts for a `turn/start` the kiosk ran itself (a Codex turn without a `realtime_delegation` message) and whether the guest then got an order.

## Paid notice: a verified payment reaches the guest and Trend's context — 2026-11-05

- User request: when payment completes, the agent should know the order context and the customer should be told. Before: the screen's QR poll (`PaymentQr`, every 3 s) or the invoice worker could record a merchant-verified paid status, but Trend learned of it only if the voice itself called `kiosk_payment`, so it stayed silent and had no paid-order context for follow-up questions.
- Change, test-first (`tests/test_paid_notice.py`, 10 tests; 6 red before the change, the 4 others guard against extra notices): `Service._save_order` (the one place every merchant-verified paid status is written: QR poll, invoice worker, kiosk tools, checkout) calls `Service.paid_listeners` once per order when it first becomes paid, after the commit; a failing listener is logged and never fails the save. `InteractionHost` listens (thread-safe via its loop) and, for an order of the current guest only, shows the payment screen (`view: payment`) and starts a Codex turn (`claim_guard.paid_turn`) carrying the order context (lines, options, notes, total, takeaway/table, merchant order id) that asks Codex to confirm with `kiosk_payment` and say only 'Đơn đã được thanh toán.'. The confirming tool call is what backs the locked paid sentence, so the paid/unbacked-result guards are unchanged. If Codex refuses the turn, the voice gets a developer note with the same context that does not state paid. No notice when a voice `kiosk_payment`/`kiosk_checkout` result already reported that order as paid (the notice waits up to 20 s for such a call to finish), for another guest's order, after the session ended, or twice for one order. Counted in `audio_metrics.paid_notices`.
- Not run: real merchant settlement, live Codex/realtime speech of the host-started turn, or the browser. Fixtures only; no merchant order, payment action or printer job. Frontend unchanged (it already handles `view: payment`; `PaymentQr` shows the paid state). Needs an API restart to take effect.

## Paid reply worded naturally, not a fixed sentence — 2026-11-05

- User decision: "no hardcode 'Đơn đã được thanh toán.'". Both prompts (`INSTRUCTIONS`, `VOICE_INSTRUCTIONS`) and the paid-notice Codex turn (`claim_guard.paid_turn`) now ask Trend to tell the guest warmly, in its own words and one or two short sentences, that the payment went through, optionally mentioning the order (at most two drink names, takeaway or table), without another order/QR. The QR sentence stays exact. CLAUDE.md, the handoff and `docs/evals/qr-checkout-flow.md` are updated.
- Because the wording is free, the unverified-paid guard (`claim_guard.PAID`) now also recognises "đã thanh toán thành công/rồi", "thanh toán xong/thành công rồi", "thanh toán thành công", "đã nhận (được) tiền/thanh toán"; QR instructions and payment questions are not matched (tests in `tests/test_claim_guard.py`). The rule is unchanged: a paid claim is stopped unless a kiosk tool result reported paid.
- Tests: `tests/test_voice_tone.py` now asserts the fixed paid sentence is absent from both prompts and the natural paid result is described; 87 related tests pass; Ruff clean. Not run with the real model or voice: whether real replies stay within the 1–2 sentence budget is not measured. Needs an API restart.

## Shortcut to hide/show the Settings button — 2026-11-05

- User request: a shortcut to hide/show the header Settings (gear) button. `Ctrl+Alt+S` (`⌘+⌥+S` on macOS) toggles it; matched by physical key (`KeyS`) so the Vietnamese IME or any layout works; held keys and AltGr typing are ignored. The choice is kept per browser in `localStorage` (`trendcoffee.settingsButton`, guarded when storage is unavailable); default is shown, so nothing changes until staff press it. Hidden means the button is not rendered (no tab stop).
- `frontend/src/settingsShortcut.ts` + `settingsShortcut.test.ts` (4 tests); `App.tsx` wiring. Frontend tests 58 pass, lint/format/typecheck clean; built into `trendcoffee/static`. Checked in Chromium against a fixture server: shown → hidden after the shortcut → still hidden after reload → shown again; Ctrl+S alone does nothing; the dialog still opens. Not checked on the physical kiosk keyboard.

## Settings → Kiosk: staff-tuned session start/end boundaries — 2026-11-05

- User request: tune kiosk boundary times from the Settings dialog. User chose the session-start and session-end groups, protected by the staff code and saved on the server.
- Before, fixed in code: presence 0.6 m and 2 s to open a session (`PresencePolicy`), 3 s away to end it, 120 s idle, 600 s maximum with a warning at 540 s (`InteractionHost._ticks`), and the screen's own 120 s idle reset / 90 s notice (`App.tsx`).
- Change: `trendcoffee/kiosk_timing.py` keeps `presence_distance_m` (0.3–2 m), `enter_seconds` (0.5–10), `leave_seconds` (1–30), `idle_seconds` (30–600), `session_limit_seconds` (120–3600) and `warning_seconds` (0–300, below the limit; 0 = no warning) in `kiosk-timing.json` next to the database (`.runtime/` by default), written atomically; an unreadable or out-of-range file falls back to the defaults (same as the old fixed values). `GET /api/kiosk/timing` is public (values, defaults, limits); `PUT /api/kiosk/timing` needs `Authorization: Bearer $TREND_STAFF_TOKEN` (503 `staff_disabled` without one, 403 `staff_forbidden`, 400 `invalid_kiosk_timing`). The host takes a guest's session limits when the session opens (`session_timing`) and applies presence limits only between guests (`apply_timing`, also after `end`), so a guest in a session keeps their limits. The warning text stays "Phiên trò chuyện còn một phút." at 60 s and states the seconds otherwise. The screen reads `idle_seconds` for each new guest and shows its notice at three quarters of it (90 of 120 s as before).
- Settings dialog: new **Kiosk** section (`KioskTimingSettings.tsx`) with the two groups, range/default hints, inline validation (decimal comma accepted), staff code field (kept only while the dialog is open), Restore defaults and Save. The virtual keyboard now also opens for password fields so the staff code can be typed on the touch screen.
- Tests: `tests/test_kiosk_timing.py` (18), `frontend/src/kioskTiming.test.ts` (5); 449 backend tests pass (same 60 environment-only failures), frontend 63 pass, lint/format/typecheck clean, built. Chromium against a fixture server: Save disabled until a change and a code; out-of-range value flagged; wrong code → "Mã nhân viên không đúng."; correct code saved 1.5 s / 90 s to the server; light, dark and 390 px layouts checked. Not checked with the real camera/Visual presence or a physical guest. Needs an API restart (and `TREND_STAFF_TOKEN` set) to use it.

## Shortcut to turn the on-screen keyboard off/on — 2026-11-05

- User request: a shortcut for the virtual keyboard (it opens on every text field and covers the screen when testing with a physical keyboard). `Ctrl+Alt+K` (`⌘+⌥+K`) turns the on-screen keyboard off or on; turning it off also closes an open one; physical typing is unaffected. Kept per browser (`trendcoffee.virtualKeyboard`); default on, so the touch kiosk is unchanged until staff press it. `Esc` still closes an open keyboard once.
- `settingsShortcut.ts` became `kioskShortcuts.ts` (Ctrl+Alt+S Settings button, Ctrl+Alt+K keyboard; same modifier, AltGr and key-repeat rules; the saved Settings choice keeps its storage key). Frontend tests 64 pass, lint/format/typecheck clean, built. Chromium against a fixture server: keyboard opens on focus → closes on Ctrl+Alt+K → stays off on focus and after reload while typing still works → opens again after a second Ctrl+Alt+K; Settings button unaffected. Not checked on the physical kiosk.

## Session warnings spoken by Trend instead of shown on screen — 2026-11-05

- User request: remove the on-screen "Phiên sẽ kết thúc sau 30 giây không tương tác. / Tiếp tục chọn món" notice and have the agent (Codex voice) say the warning instead, including the warning before the session limit.
- Before: the screen showed that notice at 90 of 120 s only for guests without a voice session; in a voice session the server ended an idle guest with no warning, and the time-limit warning was a status text line ("Phiên trò chuyện còn một phút.").
- Change, test-first where possible (`tests/test_spoken_warnings.py`, 6 tests; `tests/test_kiosk_timing.py` updated): in a voice session the host starts a Codex turn (`trendcoffee/session_notices.py`) a quarter of `idle_seconds` before an idle end (30 of 120 s) and `warning_seconds` before the time limit; the turn asks Trend for one short, warm sentence in its own words and forbids tools/cart/order changes. Trend's own speech still counts as kiosk activity, so the host now tracks the guest's own activity separately (`guest_activity_at`: speech transcript, accepted audio, screen touch, cart change): after an idle warning the session ends at the promised time unless the guest acts, and a returning guest clears the warning (a new idle stretch warns again). The screen shows the warning text only if Trend cannot say it (no conversation thread, or Codex refuses the turn). Counted in `audio_metrics.spoken_warnings`. The per-tick logic moved to `InteractionHost._session_step`.
- Screen: the idle notice, its state, CSS and translations are removed; a guest without a voice session is still reset after `idle_seconds`, now without a countdown (nothing can speak for them). `tests/test_browser.py` updated accordingly (cannot run here: needs `data/trendcoffee-public.json`); the same flow was checked in Chromium against a fixture server: no notice at 91 s, cart kept, reset at 121 s.
- 455 backend tests pass (same 60 environment-only failures), frontend 63 pass, lint/format/typecheck clean, built. Not run with the real model/voice: whether Trend speaks the warning promptly (a Codex turn takes seconds) and how it words it are not measured. Needs an API restart.

## Trend's reply cut after a few words — 2026-11-05

- User: Trend's speech sometimes stops after the first few words although the transcript is complete, e.g. "Bạn quét Q.." (Bạn quét QR trên màn hình để thanh toán nhé.) and "Dạ, k…" (Dạ, kem tươi mang đi, để mình đặt luôn … Bạn chờ mình chút nha.). The kiosk machine was not reachable from this session, so no live log was read.
- Only two places stop a reply that is already playing: the claim guard (`stop_unbacked_result` → `speaker.interrupt()`, logged "Trend stated a result with no kiosk tool behind it") and a native guest turn (`userTurn/started` → `speaker.interrupt()`, `fusion_recent` `{turn: user, dropped_ms}`).
- "Bạn quét Q..": reproduced a false positive of the claim guard. A guest remark of three or more words while Codex was still working ("Ừ nhanh nha bạn ơi") moved `request_at` past the tool, so the real QR relay matched "quét QR" without backing and was cut at those words (end-to-end test logged the warning and interrupted the speaker). Fix, test-first (`tests/test_claim_guard.py` +5, 4 red): a tool result not yet read out still backs a result reply for `RELAY_WINDOW` = 15 s after the tool, until a reply with result wording has finished after it (`ClaimGuard.done`, called on Trend's finished transcript). Repeating an already read-out result for a new request is still caught; an old unread tool result does not cover a claim 31 s later; all earlier guard tests pass.
- "Dạ, k…" contains no result wording, so it was not the guard; the only other cause is a guest turn interrupting Trend: the guest continuing to speak after a pause, or Trend's own voice coming back through the microphone (the unmeasured hypothesis of 2026-11-03). Added, test-first: such a cut is logged ("A guest turn cut Trend off at HH:MM:SS; N ms of the reply dropped", numbers only) and counted in `audio_metrics.reply_cuts` (`count`, `dropped_ms`). Next step: after a cut, read `fusion_recent` around that time — heard rows (`heard: true`) while the guest was silent point to echo.
- 461 backend tests pass (same 60 environment-only failures); focused voice suites stable over 5 runs; Ruff clean. Not checked with the real voice. Needs an API restart.
- Follow-up (review): the cut log first relied on the server speaker's buffer, which exists only for Pet; in Avatar 3D (browser player, the default character) every cut went unlogged. A cut is now any guest turn that starts while `playing` is true (server speaker or browser playback report) or the server speaker still holds audio. `reply_cuts` = `{count, dropped_ms, unmeasured}`; `unmeasured` counts cuts whose lost duration is unknown (browser player). Test: `test_a_cut_while_the_browser_plays_trend_is_counted_without_a_duration` (red before).

## A quiet guest is asked, not sent away — 2026-11-05

- User decision: "Không tương tác" must not end the session ("kiosk kết thúc phiên và chờ khách tiếp theo" is unwanted); Trend should only ask the guest, depending on the session (e.g. what to buy, whether to pay, add to the cart).
- Change: `idle_seconds` (default 120 s) now triggers one spoken question per quiet stretch (`idle_nudge`), never an end and no "session will end" warning. The host describes where the guest is (`InteractionHost.guest_situation` → `session_notices.guest_situation`): nothing chosen / cart not ordered (lines, takeaway or table) / order awaiting payment / paid, and the Codex turn (`idle_nudge_turn`) asks for one short question in Trend's own words that fits it: what they would like (may show the menu), pay now or add more (may show the cart with `kiosk_cart` view before naming it), refresh with `kiosk_payment` then the exact QR sentence or a paid answer, or anything else. It must never add, change, remove or order anything unless the guest asks. The guest's own activity (speech, touch, cart) starts a new quiet stretch; Trend's own speech does not, so a guest who stays quiet is asked once. Sessions still end when the guest leaves the camera (`leave_seconds`) or at `session_limit_seconds` (warning still spoken). The screen shows "Bạn cần Trend giúp gì thêm không?" only if Trend cannot speak. Counted in `audio_metrics.idle_nudges`.
- Settings → Kiosk: the field moved to a new group "Nhắc khách", renamed "Hỏi khách sau khi im lặng", with a one-line explanation. A guest without a voice session is still reset by the screen after `idle_seconds` (nobody can ask them).
- Tests: `tests/test_spoken_warnings.py` rewritten (7), `tests/test_kiosk_timing.py` updated; related suites stable over 3 runs; frontend 67 pass, lint/format/typecheck clean, built; Settings checked in Chromium. Not run with the real voice: the wording and timing of Trend's question are not measured. Needs an API restart.

## A guest who stays after a session ended is welcomed again — 2026-11-05

- Report: after a session ended for idleness, the guest still standing at the kiosk got no new session. Cause: an idle/time-limit/next-guest end blocks the guest's track until a camera frame shows nobody near; a guest who stays is blocked indefinitely. Evidence: after an API restart (which clears the block) a session opened at once for the same guest at 0.35 m.
- User decision: a guest who stays is a new customer, with no pause (a first 10 s pause was rejected by the user). `BLOCK_SECONDS` is 0: after the end, the usual `enter_seconds` near opens a new session. A positive value would hold the same track back for that long. Watch for the new greeting overlapping the farewell clip; not measured.
- `/api/kiosk/status` now has `presence`: the last camera decision (`stale` with age, `far`/`near` with distance and track, `blocked_same_guest` with seconds left, `enter`), counts per reason, and the blocked track. Tests: `tests/test_presence_diagnostics.py` (3). Not run with a real guest yet.

## Spoken warnings wait for Trend to finish — 2026-11-05

- Evidence (rollout 11:12:43, kiosk log): with `session_limit_seconds` set to 120 by staff, the time warning fired at 11:13:43 while Trend was saying "Dạ, hiểu rồi, mình sẽ bật nhanh ngay đầu câu."; the warning turn replaced it ("Dạ, kiosk sắp hết giờ rồi…") and the guest heard only "Dạ, hiểu rồi, mình sẽ…". No guest-turn cut was logged at that moment.
- The other reported loss ("Ừm, có lần một bạn ghé…", cut 11:13:26, 440 ms dropped) was a guest turn: Fusion ACCEPT with the guest's face locked and mouth moving, then the guest's own sentence ("Câu sau bạn trả lời cho tôi phải có một chữ ừm…"). Not echo; unchanged by design (the guest may interrupt Trend).
- Change, test-first (`tests/test_spoken_warnings.py` +2, red before): `_warn` waits, at most `WARNING_WAIT` (12 s), until `playing` is false before starting the warning turn, and drops it if the session ended meanwhile. Not run with the real voice.

## Visual console: device camera 12–16 fps; no target lock or audio monitor — 2026-11-05

- User screenshots of the Visual console (`Visual/presentation/console`, port 9876) in device-camera (remote) mode: frame rate 12–16 against 29–30 with the kiosk's C920; "TARGET LOCKED" never shown; "Giám sát âm thanh" flat.
- Target lock / audio monitor, root cause: the console's voice half is fed by `voice_monitor_start` + `voice_telemetry` from `Audio`'s `SpeakerConsole`, which `SpeakerStream` creates only when it is given `speaker_settings`; `av_worker.begin` passed none, so no session ever published (no publisher of those commands exists elsewhere in OpenAIMK). Fix, test-first (`tests/test_av_worker_ready.py`, red then green, Audio modules faked because this environment has no numpy/torch): the worker passes the same `settings` the `FusionGate` uses. The console now receives lock state, target face, verdicts, ASD use and audio levels/waveform (128 level values, never PCM), at most 10 Hz, over the existing loopback Visual socket. Its live tuning of fusion thresholds applies to the current session only; "Save" reports "No settings store configured" (no store passed); the target-audio listen switch stays unavailable.
- FPS: the console's "Tốc độ khung hình" counts frames entering Visual. Device mode was capped at 15 fps in four places (getUserMedia ideal 15 / max 20, WebRTC `maxFramerate` 15, `camera_rtc.MAX_FPS` 15, socket JPEG pump 15), so jitter showed as 12–16; face tracking/ASD analyse at most 15 Hz (`track_max_fps`) for both sources. Change: the device camera's WebRTC path now asks for and forwards up to 30 fps (getUserMedia ideal/max 30, `maxFramerate` 30 with 2 Mbit/s, `MAX_FPS` 30), like the C920, so the 15 Hz analysis always has a fresh frame. The socket JPEG fallback (used until WebRTC connects) stays at 15 fps. Tests: `tests/test_camera_rtc.py` (+1: a 30 fps camera keeps every frame; the cap test now 60 → 30 fps), `cameraRtc.test.ts`; `tests/test_device_camera_browser.py` 3 pass in local Chromium (fake camera).
- 470 backend tests pass (same 60 environment-only failures), frontend 67, lint/format/typecheck clean, rebuilt from current main. Not measured on the user's device or a live Visual console. Needs an API restart (av_worker restarts with it) and a browser reload.

## Device camera that stops sending is reconnected — 2026-11-05

- Evidence (kiosk status, 14:15–14:25): after the kiosk page reconnected at 14:15:26 the API's device-camera WebRTC peer received 34 frames, then none for over ten minutes, while the kiosk socket stayed open (`send_errors` 0, Visual alive). Presence went `stale`, so no guest could start a session; the Visual console showed 0 fps with the last frame frozen. The same pattern (camera and microphone stopped, socket open) happened at 13:44 at 15 fps, so it predates the 30 fps change. The page sends socket JPEGs only while the WebRTC camera is not `connected`, so a connected-but-silent camera was never replaced. Where the video stopped (browser sender or aiortc receiver) is not yet known.
- Change, test-first (`tests/test_camera_rtc.py` +5, red before): `CameraPeer.stalled(now)` is true when the connection's video gave no frame for `STALL_SECONDS` (2 s), including a track that ended. After the first restart the track ended again after 34 frames (no hang), so ended tracks are replaced too; `CameraPeer` now logs `Device camera track ended … (connection <state>)` and every connection state change to failed/closed/disconnected, with `camera_transport.state` and `track_ended`. The host checks it every tick (`_watch_camera`): it logs `Device camera stalled at HH:MM:SS after N frames (browser sent M); reconnecting it`, counts `audio_metrics.camera_stalls`, closes the peer and emits `camera_reset`. The page closes its camera connection (socket JPEGs carry the camera meanwhile) and offers a new one after 1 s.
- Diagnosis: the page sends the browser's own sender numbers every 2 s (`camera_stats`, outbound-rtp video: `framesSent`, `framesEncoded`, `framesPerSecond`, NACK/PLI counts, `qualityLimitationReason`), kept as `audio_metrics.browser_camera`; the stall log includes `framesSent`, so the next stall shows whether the browser kept sending.
- Not yet observed on the user's device.
- After the page reload (new JS, 30 fps): every connection stopped after 28–34 frames while the browser reported 58–60 sent, 29 fps, `qualityLimitationReason: none`, no NACK/PLI — the loss is on the API's aiortc receiver. With the old page (15 fps, 14:11) frames arrived continuously. The device camera is back to 15 fps (getUserMedia ideal 15/max 20, `maxFramerate` 15 at 1.5 Mbit/s, `MAX_FPS` 15); the Visual console part of PR #11 stays. The reconnect watchdog fired 34 times in that period and kept presence fresh.
- Native voice was refused from about 13:43 (`thread/realtime/error`, logged only as `codex_voice_unavailable`); the user identified the cause as the ChatGPT weekly limit, now restored. `codex_voice.py` now logs Codex's realtime error/closed params (SDP removed).
- `tests/test_device_camera_browser.py[webrtc]` is flaky on this loaded host (1 of 3 runs short of frames both on this branch and on 32f2f4c before PR #11).

## Ctrl+Alt+K shows the keyboard again — 2026-11-05

- Report: pressing Ctrl+Alt+K a second time did not show the keyboard. Chromium reproduction (fixture server): focus a field → keyboard opens → Ctrl+Alt+K hides it and stores `hidden` → Ctrl+Alt+K again stores `shown` but nothing appears, because the field is still focused and a focused field fires no new `focusin`; it appeared only after touching another field.
- Change, test-first (`tests/test_keyboard_shortcut_browser.py`, red before): `VirtualKeyboard` checks the focused element when it mounts (the shortcut remounts it), so turning the keyboard on shows it for the field that already has focus. With no field focused it stays closed until a field is touched, as before. Frontend 68 tests, lint/format/typecheck clean, built.

## Trend Kiosk Manager: desktop window to start, stop and restart services — 2026-11-05

- User request: a desktop app to start/stop the services and manage their lifecycle, simple for non-technical staff. Defaults chosen by Claude (the user opted out of questions): Python + Tkinter (the project's `.venv` already has Tk 9; no new dependency), Vietnamese text, calls `scripts/kiosk.py` instead of reimplementing it, so ownership rules stay the same.
- `scripts/kiosk_manager.py` (logic, no window) and `scripts/kiosk_manager_gui.py` (window). Per service: status light (running / starting / stopped / port used by another program), Bật, Tắt, Khởi động lại, Nhật ký; also all-services buttons and Mở kiosk. Stop/restart while a guest is served asks: wait until the kiosk has been free for 30 s, do it now, or cancel. Settings: staff code (env first, else `.runtime/kiosk-manager.json` at 0600) and an optional watchdog (off by default; 3 restarts per 10 min, 30 s apart; only services that were running or started from the window).
- Tests (`tests/test_kiosk_manager.py`, 16): state, kiosk status, guest warning rule, launcher command and token, failure text, settings, watchdog limits, idle wait, log tail, desktop entry, and the real window when a screen exists (built with fake data). Run live: a no-op `start all` and an API restart while the kiosk was free both succeeded. The window was seen on the user's X display (screenshot of the window only).
- Not covered: clicking through the dialogs by hand, Avatar/Visual restarts from the window (they load models), and the optional watchdog on a real crash. `docs/workflows/kiosk-manager.md` explains use.

## Pickup cards (thẻ rung) on every order — 2026-11-06

- User decisions (spec `docs/superpowers/specs/2026-11-06-vibrating-card-design.md`): the shop's 16 vibrating pickup cards are assigned by the kiosk, rotating 1→16→1 over all new orders (takeaway and dine-in), with no busy tracking; staff make the card vibrate by hand. The table is still chosen as before.
- Numbering rule (user, after seeing cards 1, 2, 5–10, 12 used by unpaid orders while only 3, 4, 11 were paid): the number advances only past a paid order; an unpaid order's number is reused once its QR (900 s) has expired; a live QR or an order still being created keeps its number and the next order skips it. With that afternoon's data the next order gets 12.
- `Service.submit` stores `vibrating_card` (`_next_card(db, now)`) inside its `BEGIN IMMEDIATE` transaction (persists across restarts, distinct across the API and MCP processes, stable on checkout retries); `Service.payment` returns it.
- Merchant description: `AI ORDER / THẺ RUNG SỐ N · Bàn <table>` (or `· Mang đi`) `/ Khi thẻ rung, mời quý khách đến quầy nhận món. Cảm ơn quý khách! / Kiosk <id> / <note>`; orders without a card keep the previous text and still validate.
- Printed invoice: no card header (user decision 2026-11-06, after a raster `THẺ RUNG SỐ N` header was built and reverted); the printer keeps the previous ASCII notice. The card reaches paper only if the merchant PDF prints the order description (not verified).
- Trend: kiosk_checkout/kiosk_payment results carry `qr_reply` = “Bạn quét QR trên màn hình để thanh toán nhé, thẻ rung của bạn là số N.”; both voice prompts, the claim-guard note and the idle nudge now point to it. The paid reply stays free-worded.
- Kiosk: the payment panel shows the card number alone in large type (96 px); all other panel content unchanged. Not viewed in a browser (needs a merchant order).
- Tests: `tests/test_vibrating_card.py` (11), voice checkout (+2), prompts/nudge updated; frontend `vibratingCard.test.ts` (3). Deploy needs the API **and** the Codex-launched `trendcoffee mcp` processes restarted (see 2026-11-04).

## Hidden 10% voucher on every order — 2026-11-06

- User decision: attach the shop's private voucher `Testmon` (10% `percent_order`, max 20 uses, 2026-11-06..11-11, bank transfer, listed products) to every merchant order while usable, so real guests pay 10% less; guests are not told (no screen, voice or tool mention).
- Real probes (user-authorized real orders, Cà phê đen 35000, takeaway, not paid): voucher field `"Testmon"` was accepted but ignored (order a172f91b46, subtotal 35000); the voucher **slug** `2b155921ee` applied it (subtotal 31500, `originalSubtotal` 35000, `voucher.slug` echoed). End-to-end through the kiosk code on a copy of the database (order a0ab692ef9, card 12): the kiosk attached the slug, validated 31500 and showed the merchant QR for 31500. The payment-initiate call took longer than the 4 s client timeout once (`merchant_unreachable`); the merchant had created the payment and the next poll showed the QR.
- `MerchantClient(voucher_code=...)` (set only by `from_environment`, i.e. the running kiosk): looks the voucher up (cached 60 s) and attaches its slug only if active, has uses left, is in its date window, is `percent_order` ≤ 10%, allows bank transfer, meets `minOrderValue`, and every cart item is a listed product; otherwise the order is placed at full price. The slug is recorded in `order.merchant.voucher` before the POST.
- Money checks: `MerchantClient.payable` accepts a merchant subtotal below the listed total only when our voucher slug is echoed, `originalSubtotal` equals the listed total and the discount is at most 10%; anything else stays `merchant_order_mismatch`/`merchant_payment_mismatch`. QR and paid amounts are compared with that payable amount. Trend's tool results and the screen's order events drop `merchant.voucher` (`kiosk.public_order`).
- Tests: `tests/test_hidden_voucher.py` (8). Three real test orders exist on the merchant (a172f91b46, the slug probe, a0ab692ef9); the user cancels them.

## Pickup card: a live unpaid QR keeps the current number — 2026-11-06 20:45

- User: "'QR còn hạn', still keep number current". Evening data: after paid 13, order 14 (QR still live) and then order 15 (skipped 14 because of that live QR). Now `_next_card(db)` is simply the latest paid (or local-queue) order's card + 1; unpaid orders never move the number, live QR or not. With that data the next order gets 14.
- Accepted risk (user-visible only if it happens): a guest who leaves with a live QR and pays later shares the number with the next guest.

## Voice latency: undelegated promises taken over; merchant steps timed — 2026-11-06 21:00

- Analysis of 109 Codex turns and 47 checkouts (2026-11-05/06 kiosk rollouts): Codex time to first token median 2.0 s (p90 3.9), turn start → first tool 2.8 s (p90 5.1), whole turn 6.8 s (p90 12.1, max 23.9); `kiosk_checkout` 2.9 s median (p90 4.7, max 10.5, all merchant calls); menu/cart/progress ≈ 0 s, `kiosk_payment` 0.3 s. A typical "một cà phê đen mang đi" took ≈12–15 s from the guest to the spoken QR sentence. Machine resources were idle (17 GB RAM free, load 0.1/20 cores, GPU 2%).
- Worst cause: the realtime voice promised ("mình làm ngay / gửi ngay / ghi liền", "đang chờ hệ thống") without delegating (16:07, 20:38, 20:44); guests waited until they repeated (20:38: >25 s, then a false "waiting for the system"). A: `codex_voice.FORWARDED_EVENTS` now includes `turn/started`; when Trend's finished reply matches `claim_guard.PROMISE` and no Codex turn/tool followed the guest's latest request (Codex may start up to 3 s before the transcript), the kiosk waits `PROMISE_WAIT` (3 s), runs the request itself (`recovery_turn`, once per request), tells the voice (`PROMISE_TAKEOVER_NOTE`), logs "Trend promised … handed nothing to Codex" and counts `audio_metrics.undelegated_promises`.
- C: every merchant checkout logs `Merchant checkout at HH:MM:SS took N s (<outcome>): voucher …, create …, fetch …, payment …, initiate …` to find the slow merchant step (the payment-initiate call once exceeded the 4 s client timeout).
- Also found, not changed yet (B): each Codex turn carries 17–19k input tokens, including ~26k chars of unused multi-agent tools, the repo's coding `AGENTS.md` (Codex runs with the repo as cwd) and multi-agent role text; the first turn per guest is uncached.
- Tests: `tests/test_claim_guard.py` +6, `tests/test_merchant_timing.py` (2); backend 564 passed (13 environment-only collection errors).

## Takeover notes cover only the one request — 2026-11-06 21:20

- Why Trend promised without delegating: (1) the realtime voice sometimes speaks its acknowledgement and never emits the delegation (16:06:22, the first request of a session, no kiosk note before it); (2) our own note after a takeover — "Do not delegate it again … wait for the result and relay it" — was applied to every later request: at 20:38:27 the claim guard took over, at 20:38:42 a new order got "mình gửi ngay" with no delegation, at 20:39:17 Trend said "mình đang chờ hệ thống trả kết quả", and at 20:44:06 again in the same session.
- `claim_guard.takeover_note(request, promise=False)` replaces `TAKEOVER_NOTE`/`PROMISE_TAKEOVER_NOTE`: it quotes the guest's request, says not to delegate *that same request* again, and ends "This applies only to that request: delegate every new guest request to Codex as usual, right away." Used by the unbacked-result and promise takeovers. Tests +3 (one old assertion reworded); backend 567 passed.

## "thẻ rung" → "thẻ" — 2026-11-06 21:35

- User: the noun "thẻ rung" is just "thẻ". QR sentence is now "Bạn quét QR trên màn hình để thanh toán nhé, thẻ của bạn là số N." (`session_notices.qr_sentence`, both voice prompts), the merchant description line is "THẺ SỐ N · Bàn <table>" / "· Mang đi", the kiosk label is "Thẻ số" (en "Card number"). "Khi thẻ rung, mời quý khách đến quầy nhận món…" keeps "rung" as the verb (the card vibrates).
- `merchant.order_description(order, old_wording=True)` rebuilds the previous "THẺ RUNG SỐ N" description, and `validate` accepts it, so orders already on the merchant (including unpaid ones) keep validating. `claim_guard.SPOKEN_CARD` spots a wrong number in either wording. Older entries above keep the old wording as history.
- Tests: `test_orders_made_with_the_old_card_wording_still_validate` (+1); wording updated in 5 test files; backend and frontend suites green.

## Bill note (merchant description) as one readable paragraph — 2026-11-06 21:55

- User, after seeing a printed bill: the "Ghi chú" printed as `AI ORDER THẺ RUNG SỐ 3 · Mang Đi Khi Thẻ Rung, Mời Quý Khách Đến Quầy Nhận Món. Cảm Ơn Quý Khách! Kiosk 556aef…`. The merchant prints the description as ONE paragraph (line breaks dropped, each word capitalised), so the two-line form ran together and the card was hard to find. Format it, and word it so the guest understands.
- New description (`merchant.order_description`): `THẺ SỐ 3 - Mang đi. Khi thẻ rung, mời bạn đến quầy nhận món. Cảm ơn bạn! [Ghi chú của khách: <note>.] (AI ORDER - Kiosk <id>)` (dine-in: `THẺ SỐ 7 - Bàn 05.`). My calls: card and place first, "bạn" instead of "quý khách", the guest's note in its own labelled sentence, the technical tag (AI ORDER, kiosk id) last in brackets. Printed it reads `Thẻ Số 3 - Mang Đi. Khi Thẻ Rung, Mời Bạn Đến Quầy Nhận Món. Cảm Ơn Bạn! (Ai Order - Kiosk 556…)`.
- Orders already on the merchant keep their description: `validate` accepts the no-card notice, "THẺ RUNG SỐ N" and the two-line "AI ORDER / THẺ SỐ N" forms (test `test_orders_already_on_the_merchant_keep_validating_in_every_earlier_wording`). Needs the API restart; no `trendcoffee mcp` process is running.

## Kiosk Codex thread without coding context (option B) — 2026-11-07

- Evidence (kiosk rollout 08:33 and a probe with the kiosk's own argv, tools and menu): every guest thread carried context meant for a coding agent: the host's skill list `<skills_instructions>` (22,150 chars, ~87 personal skills appended to the kiosk developer message), the repo's coding `AGENTS.md` (~2,460 chars, Codex runs with the repo as cwd) and the multi-agent role text (~2,600 chars). Correction to the 2026-11-06 entry: the ~26k chars were mostly the skill list, not multi-agent tools; `features.skip_host_skill_discovery` and `--disable multi_agent` did not remove either. The kiosk's own instructions are ~11.3k chars (correction 2026-11-07: that probe's database copy had an empty menu; with the 51-item menu the kiosk developer message is ~20.8k chars, and a real guest turn after the change used 11,524 input tokens).
- Change, test-first (`tests/test_av_transport.py::test_guest_thread_leaves_out_coding_context_codex_would_load`, red then green): `thread/start` config adds `project_doc_max_bytes: 0` and `skills.include_instructions: false` (keys found in codex-cli 0.167.0). cwd, argv, tools, model and effort unchanged.
- Measured (probe, text turn only, no realtime, no kiosk tool executed, database copy; 5 runs each, alternated): first-turn input 14,481 → 8,659 tokens (−40%); time to first text 3.20 s → 3.26 s median and whole turn 3.57 s → 3.48 s median: no measurable latency change at this sample size (run-to-run spread ~±0.7 s; prompt-cache hits vary between runs). A tool-requesting prompt still called a kiosk tool with the change. Real realtime turns are larger (~17.4k), expected ~11.6k; not measured live.
- Left in: `~/.codex/AGENTS.md` (806 bytes, user-global; `project_doc_max_bytes` does not cover it) and the multi-agent role text, which comes from the server's model catalog (`model_messages.multi_agent`); no config key removes it.
- Backend 568 passed, 10 skipped, 13 environment-only collection errors (browser tests not run); Ruff clean. Needs an API restart (no `trendcoffee mcp` change).

## Codex answers the voice never said are asked for again; "xem ngay" is a promise — 2026-11-07

- Evidence (kiosk rollouts 08:32, 09:09, 09:11; the first one before the lean-context change, so not caused by it): Codex answered correctly but the guest heard only the voice's acknowledgement. 09:09:40 Codex "Bạn muốn dùng tại quán hay mang đi cho ly Latte này ạ?" → spoken only "Dạ, một latte nhé! Mình làm ngay cho bạn đây."; 09:10:05 the same question again, lost; 09:10:46 "Mình chưa thấy chè bắp trong thực đơn…" → spoken only "một chè bắp mang đi luôn nhé, mình làm ngay đây", never corrected; 08:32:19 "tại quán hay mang đi?" → spoken "mang đi nha, để em làm liền". Relayed answers (08:33:48, 08:34:10) were spoken 4.3–6.2 s after Codex answered. Separately at 09:11 the voice said "mình xem ngay nhé" with no delegation; `PROMISE` had no "xem", so nothing ran.
- Change, test-first (`tests/test_unspoken_answer.py`, 14 tests, red before): `codex_voice.FORWARDED_EVENTS` adds `item/completed` (a real app-server run confirmed `agentMessage` items carry `phase: final_answer`). For each final (or phase-less) Codex answer the kiosk waits `RELAY_WAIT` (5 s) and then while Trend is still playing or mid-transcript (at most 12 s). If no assistant transcript carried at least half of the answer's words (`claim_guard.said`; real relays shared 0.6–1.0, lost ones about 0.2) and the guest has not spoken since, it starts a Codex turn `claim_guard.relay_turn` that repeats the exact answer with no tool call, logs "Codex answered at … but Trend did not say it", and counts `audio_metrics.unspoken_answers`. Once per guest request; commentary is ignored. `PROMISE` now includes "xem ngay/liền" and "để mình xem".
- Backend 582 passed, 10 skipped, 13 environment-only collection errors (browser tests not run); Ruff clean. Not run with the live voice: whether the repeated answer is then spoken, and how often a paraphrase under the 0.5 share makes Trend say an answer twice. Needs an API restart.

## The voice delegates first, then acknowledges — 2026-11-07

- Root cause of "Trend acknowledged but did nothing" (29% of 242 guest turns on 2026-11-05..07 had no Codex delegation, about 20 of them clear orders; 17:07 test "Cà phê sữa mang đi"): `VOICE_INSTRUCTIONS` said "FIRST speak one brief acknowledgement, then promptly delegate", with example acknowledgements that read like an accepted order ("Dạ, một trà vải đào mang đi nhé!"). The realtime voice often spoke that acknowledgement and ended the turn; undelegated replies copied the examples. In the successful real turns the voice had delegated first (157 of 173). OpenAI's GPT-Live prompting guide: "A spoken promise such as 'I'm checking that' does not confirm that backend work has started"; `delegationAckFiller: true` already makes the system speak an acknowledgement after delegating.
- Measured with synthetic Vietnamese speech (espeak-ng, `append_audio` into the kiosk's own `CodexVoice`/`NativePeer` WebRTC call, kiosk tools and real 51-item menu, `kiosk_checkout` fixture; no order, payment or printer action), 10 real order turns + 2 greetings per prompt, variants interleaved, two runs: current prompt delegated 4/20 orders and spoke a QR/result sentence with no tool 7 times; "FIRST delegate, then acknowledge" (one paragraph changed, examples replaced by 'Dạ, có ngay!') delegated 18/20, 0 results without a tool, 9/9 Codex answers spoken in run 2, QR sentence exact 2/2, greetings not delegated. Text input (`appendText` as user) is not a valid proxy: 1/36 delegated for every prompt. The documented `<|SpawnThinking|>` trigger syntax (for `gpt-live-1` via the API) was spoken aloud by Codex's realtime voice and delegated 1/10: not usable here.
- Change, test-first (`tests/test_voice_tone.py::test_the_voice_delegates_before_it_acknowledges`, red then green): that paragraph only; the prompt is byte-identical to the measured variant. Both native transports use it as prompt and initial developer item.
- Still open (measured, not changed): "Mở giúp mình menu nha" was not delegated by any variant (the voice says the menu is on screen; the claim guard and promise takeover cover it). Codex answer → end of its spoken relay median 8.1 s in the probe (6.4 s in real sessions, 145 answers): a separate latency target. Recognition of espeak speech misheard some drink names; physical microphone and real guests not measured. Evidence: `output/voice-delegation-2026-11-07/` (probe, prompts, results, rollout statistics script).
- Backend 583 passed, 10 skipped, 13 environment-only collection errors (browser tests not run); Ruff clean. Needs an API restart.
- Live check after the 18:14 API restart (user at the kiosk, device camera, real merchant): 4/4 guest requests delegated as the guest finished speaking ("Một cà phê sữa mang đi", "Tiếp tục cho mình một cà phê đen nha", a fruit-ingredient menu question, "Cho mình một trà nhài hoa cúc với lại một trà vải đào" + "Mang"); 4/4 Codex answers spoken, the QR sentence each time with the right card; no unbacked-result or unheard-answer log line. End of guest speech → end of the spoken QR sentence 12.0–13.5 s (17:07 before the change: 29 s with a made-up card and an apology). Codex answer → end of its spoken relay still about 6 s. Three real unpaid orders were created (card 15 each: unpaid orders do not advance the number).

## Menu filters: category, price range and price order in one call — 2026-11-07

- User request: make the menu tooling faster and more correct for filter/search by price and category. Found: `kiosk_menu`/`get_menu` had no price or category filter; a category asked by keyword ("các loại bánh") went through `menu_matching` partial matching, which returns at most three suggestions, so the screen showed 3 of 10 cakes.
- Change, test-first (`tests/test_menu_filters.py`, 27 tests, red then green): `Service.menu_search(category=, min_price_vnd=, max_price_vnd=, sort=price_asc|price_desc)`; category names are accent/case free with "món"/"các"/"đồ uống" ignored and English aliases (tea, coffee, cake, smoothie) or the category id; an unknown category returns `unknown_category` plus the real categories; malformed filters raise `invalid_menu_filter`; filters combine with queries and are rejected together with `item_ids`. `kiosk_menu` (schema + description) and MCP `get_menu` expose them; the kiosk shows exactly the filtered items. Codex instructions: one filtered call for category/price questions instead of keyword queries.
- Menu snapshot in the Codex developer instructions (`codex_voice.compact_catalog`): every item keeps id, name, category and price; a description that only repeats the name, `availability: unknown`, `stale: false` and the options every item shares (`size: tiêu chuẩn`) are stated once in the legend. 51 items: 9,346 → 5,022 characters (−46%). Sold-out/stale/own-options items stay marked.
- Measured (real Codex `gpt-6-luna`, text turns only, no realtime voice, temporary database, only `kiosk_menu` executable; `.runtime/qa/menu-filter-probe.py`; old = previous tool schema, snapshot and instructions; 4 questions × 2 runs per variant, interleaved): screen showed exactly the right items for "trà dưới 50 nghìn" new 2/2 vs old 0/2 (old showed all 51) and "các loại bánh" new 2/2 vs old 0/2 (old showed 3 of 10); spoken answers for cheapest item / most expensive smoothie correct in both (4/4 each). One tool call per question in both. Time to final answer median ≈5.6 s new vs ≈5.8 s old with ±1.5 s spread: no measurable latency change at this sample size.
- Backend: 576 non-browser tests pass; Ruff clean. The browser tests that fail (menu scroll, merchant categories, navigation, reference cart; 34 in the full run) fail the same way on HEAD without this change (compared in a temporary worktree). Needs an API restart (and MCP clients reconnect) to take effect; not tried with the live voice.

## Trend Kiosk Manager merged into main — 2026-11-09

- Report: the desktop shortcut "Trend Kiosk Manager" did nothing. Root cause: the manager was
  committed only on `feat/kiosk-manager` (a9c23e2, 2026-11-05 16:26); the shortcut was installed from
  that branch and the checkout returned to `main` at 16:27, so `scripts/kiosk_manager_gui.py` was no
  longer in the working tree (`Errno 2`; `Terminal=false` hid the error).
- Merged the branch into `main` (only conflict: this file; both sides kept). `kiosk.py` itself was
  not at fault.

## On-screen keyboard: tab, caps and shift — 2026-11-09

- Report (screens of the staff code prompt): tab typed a dot, caps and shift closed the keyboard.
- Causes, reproduced in Chromium (`tests/test_virtual_keyboard_keys_browser.py`, 4 red before):
  (1) simple-keyboard types a tab character on {tab} by default (`"a\tb"`); (2) caps/shift redraw
  the keys inside the key's own pointerdown handler, so the pressed key was out of the page before
  the event bubbled on: React no longer found the wrapper's `onPointerDown` (no `preventDefault`,
  focus moved to the page, the 120 ms focusout check closed the keyboard) and the document
  listener's `contains` missed it; (3) shift worked as a second caps lock.
- `VirtualKeyboard`: `tabCharOnTab={false}`; the focus guard is `onPointerDownCapture`; the outside-
  press check uses `event.composedPath()`; caps stays on until pressed again, shift applies to the
  next key only (both reset when a field opens the keyboard).
- Ctrl+Alt+S on the fullscreen (idle) assistant already hides/shows "Tắt micro" and "Bắt đầu nói"
  (Avatar 3D and Pet checked in Chromium); regression test added in `tests/test_staff_code_browser.py`.
- Pre-existing, not changed: `tests/test_assistant_idle_browser.py` fails (5) because "Cài đặt" now
  asks for the staff code (since 86c4a5a) and on two layout assertions.

## Kiosk Manager: "Mở kiosk" opens the browser fullscreen — 2026-11-09

- Request: the "Mở kiosk" button should open the browser in fullscreen (F11). `kiosk_manager.open_kiosk` now starts the first Chromium-family browser found (`chromium-browser`, `chromium`, `google-chrome-stable`, `google-chrome`) with `--start-fullscreen`, in its own session so closing the manager keeps the page; with no Chromium it falls back to the default browser (not fullscreen) and the window says so. My call: `--start-fullscreen`, not `--kiosk`, so staff can leave with F11.
- Tests (`tests/test_kiosk_manager.py`, +2, red before). Checked live with the same command and a temporary profile: CDP reported `windowState: fullscreen`. Not checked: the button inside the real window, or a new window joining the already running kiosk browser (which uses the default profile).

## Staff code prompt temporarily off (TREND_STAFF_PROMPT=off) — 2026-11-09

- User request: temporarily stop asking for the staff code; Settings, "Bật/Tắt micro" and "Bắt đầu nói" are then guarded only by Ctrl+Alt+S (hide/show).
- `create_app` writes `TREND_STAFF_PROMPT` into the served page (`<meta name="staff-prompt">`); only `off`/`0`/`false`/`no` turn the prompt off, anything else or a missing value keeps it on (also the Vite dev server). `App.staffOnly` skips `StaffUnlock` when it is off (`frontend/src/staffPrompt.ts`). `TREND_STAFF_TOKEN` is unchanged and still guards `/api/staff/*` and saving kiosk timing (that form keeps its own code field).
- Tests: `tests/test_staff_prompt_page.py` (12), `staffPrompt.test.ts` (2), browser `test_staff_code_browser.py` +5 (prompt off: Settings opens directly, Ctrl+Alt+S still hides/shows, `/api/staff/metrics` still 403); all red before, 25 browser/page tests and 76 frontend tests pass.
- Live: `TREND_STAFF_PROMPT=off` added to `.runtime/kiosk.env` (not committed); frontend rebuilt and API restarted while the kiosk was free (pid 208165); served page has `content="off"`, `/api/staff/metrics` without a token answers 403. To ask for the code again: delete that line (or set `on`) and restart the API.

## Kiosk starts by itself when the machine boots — 2026-11-09

- Request: after a reboot, run `scripts/kiosk.py start` and open the kiosk page fullscreen, ready for guests.
- GDM auto-login was already on (`AutomaticLogin=metek`), so an XDG autostart entry is enough (no root, no systemd unit): `scripts/kiosk_autostart.py --install` writes `~/.config/autostart/trend-kiosk-autostart.desktop` (10 s delay); at login it runs the launcher for all services, waits up to 300 s for `/health`, then opens the page with `kiosk_manager.open_kiosk` (Chromium `--start-fullscreen`). A failed start or a slow API still opens the page; each step goes to `.runtime/kiosk-autostart.log`. `--remove` turns it off.
- My calls: URL `http://127.0.0.1:8080` (the origin whose microphone/camera permission the kiosk browser already has; `localhost` is a different origin and would ask again); autostart rather than a systemd user unit, because the browser needs the graphical session anyway and the services keep the launcher's own process records.
- Tests: `tests/test_kiosk_autostart.py` (6, red before). Installed on this machine; `desktop-file-validate` ok. Dry run on the live services (browser step replaced): start no-op, API ready, exit 0. Not done: an actual reboot.

## "Authentication required" (login keyring) after auto-login — 2026-11-09

- Report: a GNOME dialog "The login keyring did not get unlocked when you logged into your computer" on the kiosk screen. Cause (checked): `/etc/gdm/custom.conf` has `AutomaticLogin=metek`, so no password is typed and PAM cannot unlock `login.keyring`; the autostart (`scripts/kiosk_autostart.py` → `kiosk_manager.open_kiosk`) starts Chromium, which looks up "Chromium Safe Storage" in the Secret Service and so asks for the password (that keyring item exists, `login.keyring` changed at the 18:39 login).
- Change, test-first: `kiosk_browser_command` adds `--password-store=basic`, so a browser the manager or the autostart starts does not use the keyring. Chromium already running keeps its old setting until it restarts. Side effect: cookies this browser profile saved earlier under the keyring key are not reread (the kiosk page stores no passwords; camera/microphone permissions are not encrypted and stay).
- Not done (user decision needed): blank login-keyring password in Seahorse, which would also remove the prompt for every other app but stores secrets unencrypted.
- Checked: 24 manager/autostart tests pass; Chromium started with the new command and a temporary profile made no Safe Storage lookup on the session bus. Not checked: the next real auto-login.

## Voice trace: lost requests, undelegated orders, latency, other voices — 2026-11-10

Read-only investigation, no code changed. Data: Codex rollouts `~/.codex/archived_sessions/` (authoritative;
`thread_history_1.sqlite` misses items, e.g. this morning's tool calls), `.runtime/kiosk-api.log`,
`.runtime/av-worker.log`, live `/api/kiosk/status`; 2026-11-09 16:00 → 2026-11-10 09:17 (staff testing plus guests).
Scripts: `output/voice-trace-2026-11-10/` (`rollout_timeline.py START END` prints guest/Trend/Codex/tool events).

- **Requests lost when the session ends mid-turn (largest "not working" cause):** 16 Codex turns were aborted
  within 1 s of `realtime_session_closed`, e.g. "Đúng rồi, một cam tươi mang đi" (16:03), "Trà Bắc, ờ, tại quán"
  (18:55), "Cà phê sữa" (09:02:46, the session closed 0.9 s after it), "Cho tại bàn 2" (08:20). Sessions end on
  presence "leave": while active, `PresencePolicy` needs the *same face track id* within `presence_distance_m`
  (0.6 m) and ends after `leave_seconds` (5 s, `.runtime/kiosk-timing.json`) without it; a new track id, stepping
  back, or a missed face counts as gone. The end reason is not logged. Voice start also failed 14 times at
  `av_check` with `no_live_face_within_0.8m` ("faces 0"). The C920 runs at ~15 fps in the current low light
  (gain 255, exposure 66.6 ms), which may worsen tracking (not measured).
- **Orders the voice only promised:** in rollouts 73/79 clear order sentences were delegated, 1 rescued by the
  promise takeover, 5 never ("Ok cho 3 latte mang đi nha", "Ờ cho 3 trà bắp tại bàn", "Cho thêm một matcha coco
  tại bàn số 8", "cho cà-phê", "Cho mình 2 cam tươi"). The voice answered "Dạ, có ngay!" / "Trend nhận rồi, có
  ngay nha" / "để mình thêm ngay"; `claim_guard.PROMISE` matches none of these (checked), so no takeover ran.
  The voice also spoke results with no tool ("Đã xong, hai cam tươi…" 17:30:02; "Bạn quét QR… thẻ số 7"
  08:54:32 before any tool); the claim guard stopped 19 such replies since 11-09.
- **Latency (175 Codex answers, 11-09 evening):** guest speech end → spoken answer transcript median 14.4 s
  (p90 23.1). Turn start → first tool 2.7 s (p90 6.7); `kiosk_checkout` 3.3 s (p90 4.6; merchant payment
  initiate 1.5–3.0 s); last tool → final answer 1.8 s (p90 4.7) even for the fixed QR sentence; Codex answer →
  end of Trend's spoken transcript 6.8 s (p90 11.7), which includes the speaking time (start of speech not
  recorded). Turns where the guest spoke again mid-turn (steered, 16) median 14.7 s. First turn per guest:
  ~10.6k input tokens, 0 cached.
- **Other voices:** transcripts contain staff/companion talk ("đứng trước mặt nó thì nó nghe…", "Nó không có in
  ra", "Còn nếu mà em order thất bại…"); Trend answered several, some were delegated. In the four sessions
  sampled live this morning Fusion was locked and rejected 44–48 packets per session (`silenced_reject`), so
  leakage of a non-locked face is not shown; Fusion does not judge whether the locked guest speaks *to the
  kiosk*. The diarizer dropped 29 chunks in 36 sessions since 08:19 (`diarizer behind realtime`); after a
  lock a dropped chunk is silenced, cutting the guest's own words ("cho CD", "hai trái chốt").
- **Misleading logs:** "A guest turn cut Trend off; 380 ms dropped" and "reply audio arrived while the speaker
  was stopped" fire on almost every guest turn: native audio is a continuous WebRTC stream, so the speaker
  queue always holds ~400 ms (quiet frames included); they do not show a real cut. Fusion counters and the
  presence reason live only in memory per guest.
- Open: whether non-locked voices pass Fusion (a read-only sampler of `/api/kiosk/status` with presence was
  left running this morning, scratchpad only).

## Codex reasoning effort low vs medium (A/B probe) — 2026-11-10

- User request: Luna at "Instant/light/low" for faster replies. Luna advertises only low, medium, high, xhigh,
  max (`~/.codex/models_cache.json`); low is the lowest.
- Probe `.runtime/qa/effort-probe.py` (real `gpt-6-luna`, real kiosk instructions/tools/menu snapshot,
  delegation-shaped text turns, `kiosk_menu` on a temporary database, checkout/payment/cart as recorded fixtures
  with a 3.3 s merchant delay; no real order). 6 cases × 2 rounds per effort, interleaved; each turn starts a
  new app-server, so absolute times include that start. Data: `output/voice-trace-2026-11-10/effort-ab.json`.
- Result: answer median medium 9.8 s vs low 9.9 s (first tool 5.5 vs 4.7 s); no measurable speed-up (spread
  6.5–25.6 s). Correct medium 11/12, low 10/12: for "Cho mình một latte" (no fulfillment) low guessed takeaway
  and placed the order 2/2 (medium asked once, ordered without fulfillment once). The "trà dưới 50 nghìn" case
  was scored wrongly by the probe (both efforts filtered `max_price_vnd` 49999 and answered the same).
- Code and test changed to low and `CLAUDE.md` updated. The user chose low anyway ("B. Dùng low"); deployed with
  the API restart at 09:49 (pid 61731), together with the QR speech below.

## The kiosk says a pending QR through the realtime voice at once — 2026-11-10

- User request: the slow part is waiting for the QR sentence; the kiosk should say it (card + QR) as soon as
  checkout finishes, with the realtime voice itself (no pre-recorded clips), Codex keeping the context.
- Probe `.runtime/qa/append-speech-probe.py` (real native voice, no tools): `thread/realtime/appendSpeech`
  (experimental app-server method) made Trend start the exact QR sentence 0.73–0.79 s after the request, 3/3
  word for word; sent while Trend was answering, it was blended into that answer. Data:
  `output/voice-trace-2026-11-10/append-speech-probe.json`. Before: Codex wrote the sentence 1.8 s (median)
  after the tool and the voice started it ~2–3 s later (start not recorded).
- Change, test-first (`tests/test_qr_speech.py`, 7 tests; 6 red before): when `kiosk_checkout`/`kiosk_payment`
  returns `qr_reply`, the result given to Codex gains `qr_reply_spoken: true` (instructions say the guest has
  heard it and the final reply stays exactly qr_reply) and the kiosk calls `CodexVoice.append_speech` after
  Trend stops speaking (at most `QR_SPEECH_WAIT` 3 s). The first reply with "quét QR" after that is the kiosk's
  own; a later one within `QR_REPEAT_WINDOW` (60 s), i.e. Codex's identical answer relayed by the voice, is
  stopped like an unbacked claim (log "Trend began the QR sentence again", `audio_metrics.qr_repeats_stopped`).
  Codex's identical answer no longer counts as unheard, so no relay turn repeats it.
- Backend 655 passed, 9 skipped, 13 environment-only collection errors (no cv2). Deployed with the 09:49 API
  restart. Not yet observed with a real order and guest: whether the relayed repeat is stopped before it is
  audible, and the measured time from checkout to the QR sentence.

## The kiosk page reconnects by itself after an API restart — 2026-11-10

- Report: after the 09:35 API restart the kiosk page never reconnected; the API saw no request until F5.
  Cause: the page retried 0.5 s after its socket closed, while the API was still down; arm() loads the audio
  worklets (`/voice-capture.js`, `/voice-playback.js`) from the API, that failed, and the catch branch turned
  the microphone off without scheduling another try (only `socket.onclose` retried).
- Change, test-first (`tests/test_kiosk_restart_browser.py`: page armed, API stopped 2 s, new API on the same
  port; red "the page never reconnected" before, green after): an automatic reconnect that fails before its
  socket opens schedules the next try with the same backoff (0.5→8 s); a denied or missing microphone/camera
  (`NotAllowedError`, `NotFoundError`, `SecurityError`) still stops for a person; turning the microphone off
  cancels retries. Frontend 76 tests, lint, typecheck; rebuilt. Pages loaded before this build need one F5.
- Also seen: `detach()` logs "Kiosk controller detached" at shutdown even when no controller is attached.
- Browser tests failing since the staff code (86c4a5a), not by this change: 12 in `test_pet_browser.py`,
  `test_microphone_feedback_browser.py`, `test_kiosk_boundaries_browser.py` (they open Settings or press
  "Bật micro", which now ask for the staff code), besides `test_assistant_idle_browser.py`.

## Merchant payment initiation waits 8 s — 2026-11-10

- 10:02 checkout: `initiate` answered in 4.19 s, over the 4 s client limit, so the guest got
  `merchant_unreachable` and no QR (same on 2026-11-06, when the merchant had in fact created the payment).
  Seen initiate times 1.5–3.0 s, up to 4.2 s.
- Change, test-first (`tests/test_merchant.py::test_payment_initiation_waits_longer_than_other_merchant_calls`,
  red before): `MerchantClient.initiate` uses `INITIATE_TIMEOUT` = 8 s; every other merchant call keeps 4 s.
  57 merchant/checkout/voucher/card tests pass. Deployed with an API restart while the kiosk was free.

## Launcher records survive a reboot only within the same boot — 2026-11-10

- Report: after the 10:43 reboot the kiosk did not come up. Autostart ran `kiosk.py start`; Visual and Avatar
  started, but the API record from the previous boot (`{"pid": 3003, "started": "1772"}`) still matched a live
  process: the boots are so regular that a new process (likely a Visual child) got pid 3003 with the same start
  tick (17.72 s after boot). The launcher printed "api: running pid 3003" and never started the API; the API log
  had no line after the 10:42 shutdown.
- Change, test-first (`tests/test_kiosk_launcher.py`, 2 tests red before): records store the kernel boot id;
  a record from another boot is never the running service; a record without a boot id is trusted only if it
  was written after this boot began. 34 launcher/manager/autostart tests pass. The API was started by hand at
  10:46; autostart then opened the page (attached 10:47:02).

## C920 exposure: no dynamic frame rate, 50 Hz anti-flicker — 2026-11-11

- Cause of 15–16 fps in low light: the C920 ran `auto_exposure` 3 (aperture priority) with
  `exposure_dynamic_framerate` 1 (C920 default 0), so in the dark it lengthened exposure past one
  frame (66.6 ms → 15 fps, gain 255). Visual's "fps" is the camera's delivered frame rate
  (`frame_seq`); tracking took 3–6 ms per frame, so the models were not the limit.
  `power_line_frequency` was 60 Hz; the mains here are 50 Hz. Nothing in the repo or udev sets these.
- The user added light in front of the guest. Then, by hand on the running camera:
  `v4l2-ctl -d /dev/video0 --set-ctrl=exposure_dynamic_framerate=0,power_line_frequency=1`.
  Before: exposure 83 (8.3 ms), gain 1, fps median 30.1. After: exposure 99 (10 ms, a 50 Hz step),
  gain 2, fps median 30.1 (min 30.0). Low light with the new setting is not yet measured.
- Made persistent, test-first (`tests/test_local_camera.py`, 5 tests red before): `visual_worker.tune_camera`
  runs `v4l2-ctl` on every `/dev/v4l/by-id/*C920*-video-index0` after each successful camera open (start,
  replug, reopen); a missing `v4l2-ctl`, timeout or refusal only logs "C920 exposure controls not set".
  Checked live: controls reverted by hand, Visual restarted (11:04, pid 55643), the controls came back as
  0 / 50 Hz; fps median 30.1 (min 29.9 after warm-up). Low light not yet measured.
  To undo: remove the `tune()` call in `run_local_camera` and set
  `--set-ctrl=exposure_dynamic_framerate=1,power_line_frequency=2`.

## AV Fusion root causes; evidence logs and Trend's voiceprint wired — 2026-11-11

- User report: with overlap, a hidden guest or a silent guest, other people's speech and Trend's
  own voice still reach the native voice. Code reading (not yet measured live) found:
  1. Voice-to-face binding trusts face evidence computed against the raw microphone mix: Light-ASD
     receives the unfiltered microphone (`Audio/.../stream.py` `push_audio` → `asd_bridge.offer`).
     Before the lock any voice is ACCEPTed when the nearest face's ASD ≥ 0.7 (or MAR ≥ 0.5 without
     ASD); after it an UNKNOWN slot is ACCEPTed on the target's ASD alone (`_locked_frame`, test
     `unknown_with_target_asd`), and a TARGET slot on MAR alone.
  2. A wrong lock persists: lock = (nearest face, solo slot) with 6 ASD rows in 3 s; that slot's
     audio then enrolls the target voiceprint and TSE; `target_slots` never shrink and `label()`
     checks them before `voice_rejected`.
  3. No bot voiceprint: `av_worker` built `FusionGate` without `bot_voiceprint` and the kiosk never
     fed Trend's audio (`bot_audio_sink` unused), so `bot_sim` was always None; Trend's echo was
     recognised only after a slot was heard 2 s (25 rows), ≥80 % during playback.
  4. Hidden guest: a TARGET slot is accepted on `voice_ok`, whose `voice_sim` updates only after each
     1.0 s solo segment is embedded, so another speaker in that slot inherits the guest's score.
  5. No evidence: `av_worker` never configured logging, so the Audio library's INFO lines
     (`speaker_lock`, `speaker_identity`, `separated`) were dropped — 0 of 3.2 M log lines.
  Latency: fixed 0.7 s STT hold, ≥6-row lock, 0.12 s ASD wait; 323 "diarizer behind realtime"
  drops in the log (after the lock a dropped chunk silences the guest).
- Steps 1 and 2 done, test-first (`tests/test_fusion_bot_voice.py`, 6 tests; 4 red before; the guard
  test was green before): `av_worker.configure_logging()` sends `audio.*` INFO with time to
  av-worker.log (model libraries stay quiet, never stdout). Per guest, `Worker.new_bot_voice()` builds a
  `BotVoiceprint` + `bot_audio_sink` and the gate gets `bot_voiceprint`; the kiosk offers Trend's
  first audible 3.5 s per guest (greeting clip and native replies, 48 kHz, after playback) through
  `FusionProcess.bot_audio` (16 kB lines, dropped when the worker's input queue holds > 64 kB).
  `tests/test_av_worker_ready.py` fakes updated for the gate's new argument.
- Limit: slot embeddings skip rows while Trend plays, so the voiceprint labels Trend's slot BOT only
  after that slot has had 1 s of solo speech outside playback (echo tail or flag gaps); it does not
  change the first 2 s rule during playback. Fixes for causes 1, 2 and 4 can cut the guest's own words
  and wait for the user's decision with the new logs.
- Backend: 668–669 passed, 9 skipped, 13 environment-only collection errors; 2 of 4 full runs had one
  failure in `tests/test_kiosk_socket.py::test_touch_checkout_places_shared_cart_without_confirmation`,
  which uses no Fusion (15/15 alone); not shown to predate this change. API restarted to deploy.

## TSE (BSRNN) speed and quality on the RTX 3060 — 2026-11-11

- User authorised the GPU trial and stopped the kiosk services at 12:21 to free the GPU (so all numbers
  are on an idle GPU; the shared-GPU case is not measured). Throwaway scripts in this session's scratchpad
  (`tse_spike.py`, `tse_chunks.py`); no kiosk code touched. Material: the kiosk's own TTS voice clips
  (`trendcoffee/static/voice/<voice>/greeting|goodbye.wav`, 2.8–3.2 s, clean, no café noise):
  target enrolled from its greeting (≥3 s), mix = target goodbye + another voice's goodbye at 0/+3/+6 dB.
- One call on the whole overlap (how `stream.py` uses it): 216–220 ms per call regardless of length
  (the model pads to its 8 s window), load + warm-up 2.8 s. SI-SDR target: mix −0.3 → 11.8 dB
  (maple/ember), −6.5 → 7.5 dB (+6 dB interferer), 0.2 → 16.6 dB (viola/spruce), −3.3 → 13.6 dB
  (sonna/haetsal +3 dB); the other voice ends at −28 to −41 dB. Note `grep separated av-worker.log` = 0:
  TSE had never run on a live guest before today.
- Streamed in short hops with past context (hop output kept only): with 1.5 s context, 2 s hops keep the
  one-call quality (10.9 / 16.3 / 13.6 dB), 1 s hops lose 2–5 dB (9.4 / 13.4 / 8.8), 0.5 s hops lose 4–9 dB
  (5.0 / 12.4 / 4.9); 3 s context does not help 0.25–0.5 s hops (4.5–7.7 dB). Added latency ≈ hop + 217 ms,
  i.e. ≈ 1.2 s at 1 s hops, ≈ 2.2 s at 2 s hops. Conclusion: compute is not the limit; the non-causal model
  needs ≥1–2 s of overlap in hand, so TSE fits as a repair for overlapped stretches, not as a sub-second
  live gate. A causal/streaming TSE would be needed for that.
- Services restarted with `kiosk.py start` after the measurement.

## New voice gate live on the kiosk (TREND_VOICE_GATE=gate) — 2026-11-11

- Built step by step on `feat/voice-gate` (design `docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md`, plan
  `docs/superpowers/plans/2026-11-11-kiosk-voice-gate.md`; 8 tasks, a task review each, a whole-branch review, one fix
  wave re-checked by simulation). Fast-forwarded into `main` (221ff2e) at the user's request to run it on the real
  kiosk; the working-tree duplicates of my own files were byte-identical to the branch and were removed first.
- Switch: `TREND_VOICE_GATE=gate` in `.runtime/kiosk.env`; API restarted 15:29 (pid 280270) with no guest. Worker loaded
  Silero VAD + TitaNet + BSRNN, no Sortformer. **To return to Fusion:** delete that line, `scripts/kiosk.py stop --service api`
  then `start --service api` (only when `session_active` is false).
- Not yet measured with a guest: delay (gate log `.runtime/voice-gate/gate-*.jsonl`, key `delay_ms`, `late`), companion speech
  passed, Trend echo passed, guest words lost. Known limits to measure: first word ~0.2–0.5 s later (utterance hold); barge-in cut
  ~0.16–0.25 s until the first voice score; stale-ASD onset loses ~0.16 s; capture (`TREND_VOICE_GATE_CAPTURE=1`) stays off.
- Tests on main after the merge: 742 passed, 9 skipped, 1 xfailed, 13 environment collection errors; one earlier full run had
  a single failure that three reruns did not reproduce (test not identified; `test_kiosk_socket` is a known intermittent).

## First live test of the voice gate: logs read — 2026-11-11

- Data: `.runtime/voice-gate/gate-*.jsonl` 15:31–15:51 (16 sessions with speech, 1,863 decided speech packets) and the Codex
  rollouts (`output/voice-trace-2026-11-10/rollout_timeline.py "2026-11-11 15:29:00" "2026-11-11 15:52:00"`).
- Works: Trend's echo blocked (315 packets while Trend played, all silenced; the 8 barge-ins accepted had guest ASD 0.91–1.0
  and Trend-voice similarity ≤ 0.09); companion speech passed only 8 packets (0.64 s), all by rule 6 (guest ASD 1.0, no voiceprint
  yet); in-worker delay live p50 13 ms / p90 24 ms, held onsets p50 109 ms / p90 257 ms; short words ("Kem", "Giá hả") reached Trend;
  the 15:48:39 session passed 177/197 packets and every order sentence.
- Root cause of lost guest words: the TitaNet voice score is unreliable on the guest's own voice. On packets that are surely the
  guest (visible, ASD ≥ 0.7, nobody else talking, Trend silent, voiceprint ready; n=507 with a score) the score was p10 0.34 /
  p50 0.54 / p90 0.71; 24 % ≤ 0.45 ("other voice") and only 24 % ≥ 0.65 ("match"). Per session it ranged from all-match (15:32:07)
  to all-reject (15:38:54: median 0.17 on the guest's own ASD-confirmed words). Rule 3 lets a low score override a high ASD:
  90 of 648 such packets (14 %) were silenced as `silenced_other_voice`.
- Session 15:38:54 (97 s): after the QR sentence (15:39:46) about 434 speech packets (≈35 s) were silenced as `silenced_other_voice`
  with guest ASD missing (None on 495/559 packets although the face was visible); with that session's bad voiceprint this was most
  likely the guest. Why ASD stopped arriving while the face was visible is not yet known (no ASD-bridge log lines).
- Trend's own voiceprint never matched (max similarity 0.21 vs 0.70), so echo blocking relies on ASD alone.
- Staff meta-talk ("nó sẽ có tín hiệu khác nhau đi") reached Trend from the person at the kiosk (high ASD): the gate cannot tell
  whom the guest is speaking to (known, by design).

## Voice gate: lip movement alone no longer opens an utterance (7f7ac98) — 2026-11-11

- User report: when the guest only moves the lips and another person talks, the other person's speech was accepted.
  Reproduced in the log of session 16:00:07 (16:01:15–16:01:28): guest ASD 0.95–1.0, voice score 0.07–0.29, and the first
  4 packets of every VAD run left as `kept_asd` because no voice score existed yet (24 of 112 packets accepted).
- The voice score itself separates the voices; the gate used it wrongly. On the logs (labels inferred from ASD, no audio):
  guest's own score with ≥ 1 s of speech p5 0.42 / median 0.60 (485 packets, 3 guest-alone sessions); speech over a silent
  guest face max 0.24 (62 packets), lip-test voice max 0.32; a score on 0.32 s of speech put 67 % of sure guest packets
  ≤ 0.45. So the handoff's "TitaNet unreliable" was mostly threshold and window length; "voiceprint learnt badly" in
  session 15:38:54 is not proven. The model was not changed (`titanet_small`).
- Change (user approved items 1, 2, 4; short words pass on ASD): see rule 3 and "Guest voiceprint" in
  `docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md`. Score only after 12 speech packets of a phrase (pauses
  ≤ 0.32 s do not end a phrase); onset held until then; short phrase released on ASD 0.32 s after it ends; 10 s without
  ASD-only short releases after lips moved over a rejected voice (added because the lip test's phrases were mostly < 1 s:
  without it the replay still accepted 25 of 112); `voice_reject` 0.35; voiceprint discarded when its chunks disagree or it
  matches over a silent guest face (`enrol_resets` in the decision log).
- Verification: gate tests 90 passed, 1 xfailed; root suite in the worktree 737 passed, 9 skipped, 1 xfailed, 13 environment
  collection errors, 0 failed; Ruff clean. Approximate replay of the live logs through the new core (logged scores, masked
  and carried as the new driver would; not a live measurement): lip test 24 → 0 of 112 packets accepted; guest-alone
  sessions with ASD ≥ 0.7 87 % → 98 % accepted (807 packets); speech over a silent guest face 5 % → 5 %.
- Live: `main` fast-forwarded to 7f7ac98, API restarted 16:43 with no guest (pid 343230); worker loaded VAD, TitaNet, BSRNN
  without errors. **Not yet measured with a guest.** Rollback: `git reset --hard 221ff2e` is NOT safe in the shared tree;
  use `git revert 7f7ac98` or delete `TREND_VOICE_GATE=gate`, then restart the API with no guest.
- Costs and known limits: first word of a phrase ≈ 1 s late, a short word 0.32 s after it ends; before the voiceprint exists
  (first ≈ 1.5 s of clear guest speech) the lip bug remains (rule 2 is ASD only); rule 1 (Trend playing) unchanged: a
  barge-in onset still opens on ASD and then needs score ≥ 0.65, which the guest's own voice reaches on about a third of
  packets; a companion answering within 0.32 s of the guest is judged for up to ≈ 0.3 s with the guest's carried score;
  thresholds rest on a few staff voices; missing ASD with a visible face (session 15:38:54) is still unexplained.

## Voice gate: second lip test read; barge-in onsets also wait for a score (34c0355) — 2026-11-11

- Logs 16:53–17:05 after 7f7ac98. Trend silent: every lip-over-another-voice stretch was silenced (scores 0.17–0.30);
  guest-alone sessions 16:53 and 16:58 lost no packet as `silenced_other_voice`; no `enrol_resets`.
- Still leaking: (1) session 16:56:57, while Trend spoke, 28 packets that later scored as another voice or echo (0.05–0.30)
  were accepted before a score: 14 as barge-in onsets (rule 1 released on 2 ASD packets) and 14 from onsets that began in
  Trend's playback tail (my 7f7ac98 exempted them from waiting). Codex heard "A lô, xin chào bạn", "Này", "Giúp" and Trend
  answered. (2) sessions 17:02:53 and 17:03:08: no voiceprint yet (each test was a new guest, ≈10 s), so rule 2 and rule 1
  decide on ASD only; "Chọn cho em một cái déc" and "Qua đây qua đây" passed. Speaker identity inferred from scores only.
- Fix for (1), user report "vẫn bị" taken as the go-ahead: with a voiceprint a barge-in onset waits for the score and passes
  when it is not a reject; after the release each packet needs score > 0.35 (was ≥ 0.65: the guest's own barge-ins at
  0.52–0.61 were silenced, e.g. 16:54:22); tail onsets wait too; a reject over moving lips distrusts short ASD phrases
  while Trend plays as well. Cost: a barge-in starts ≈ 1 s after the guest starts.
- Verification: gate tests 99 passed, 1 xfailed; root suite 743 passed, 9 skipped, 1 xfailed, 13 environment collection
  errors; Ruff clean. Approximate replay (logged scores): the 90 suspect packets of 16:56:57 28 → 0 accepted; guest-alone
  16:53/16:58 while Trend plays 13 → 51 of 69 accepted, Trend silent 366 → 366 of 369; speech over a silent face 4 % → 4 %.
- Live: main = 34c0355, API restarted 17:10 with no guest (pid 365126), models loaded. Not yet measured with a guest.
- Open, not fixed: (2) before the voiceprint exists the gate has no voice identity, and Light-ASD cannot tell mouthing from
  talking. Candidate: correlate the guest's mouth opening with the speech envelope; needs a staff capture session
  (`TREND_VOICE_GATE_CAPTURE=1`, no real guests) to measure before building.

## Lip movement versus real speech: SyncNet separates them, Light-ASD does not (CPU trial) — 2026-11-11

- User decision: move to a model that measures lip–audio synchronisation. Research (primary sources): general ASD models share
  the defect (LASER paper, arXiv 2501.11899: "existing ASD models often misclassify non-speaking instances when lip movements
  and audio are unsynchronized"; LoCoNet audio-swapped accuracy 75.9 / 72.1 / 56.7 % on AVA / Talkies / ASW), so LR-ASD,
  TalkNet or LoCoNet are not expected to fix it. SyncNet (joonson/syncnet_python) is built for this.
- Offline CPU trial, no GPU, no guests: `output/voice-gate-sync-2026-11-11/sync_exp.py`, result `result-cpu.txt`. Clip:
  SyncNet's `example.avi` (224×224 face crop, 25 fps, 12.7 s, real speech; same crop geometry as our Light-ASD crop before
  its centre cut). "Other speech" = the clip's own audio rotated by 3 / 5 / 7 s (lips move, words differ). 1 s windows that
  are mostly speech (30 matched, 97 other).
  - Light-ASD (our ONNX): median probability 1.00 matched and 0.98–1.00 on other speech; at the gate's 0.7 it accepts 100 %
    of matched and rejects only 24 % of other speech. The kiosk defect reproduces on an independent clip.
  - SyncNet confidence: matched p10 8.6 / median 10.5; other speech median 3.1–3.4. Best threshold 6.5: 100 % matched
    accepted, 98 % other rejected. The adapter is right: offset +3 and confidence ≈ 10 match the repository's documented
    output for this clip.
  - Crop rate is not the cause: with crops at 15 Hz filled to 25 slots (what `track_max_fps: 15` gives today) Light-ASD is
    unchanged (23 % rejected); SyncNet still separates (threshold 5.0: 100 % / 92 %).
  - Cost on 4 CPU threads per 1 s window: SyncNet 336 ms, Light-ASD 136 ms. GPU cost not measured (needs the user's go).
- Limits: one clip, one speaker, English, clean studio audio, S3FD crops; "other speech" is the same voice. Nothing is
  measured on the C920, Vietnamese, SCRFD boxes or with a real second speaker. Not wired into the kiosk.
- Kept: weights at `.runtime/models/syncnet_v2.model` (sha256 in the `.json` beside it). **Licence: code MIT; the weights
  carry no stated licence — not cleared for commercial use.**
- To integrate (not started): Visual must keep the 224×224 colour crop (today only the grey 112×112 centre reaches ASD) and
  publish a sync confidence per window; the gate then needs it, with ASD, wherever ASD alone opens audio today (before the
  voiceprint, short phrases, missing score). First step: a staff capture with colour crops to measure on the kiosk itself.

## SyncNet cost on the RTX 3060 (user authorised the GPU trial and accepted the weights' licence) — 2026-11-11

- User decisions: GPU measurement allowed, kiosk services stopped for it; the SyncNet weights' unstated licence is accepted
  for this kiosk; restarts no longer need a "no guest" check.
- `output/voice-gate-sync-2026-11-11/sync_gpu_bench.py`; results `result-gpu-alone.txt`, `result-gpu-shared.txt`. fp32:

  | Batch | GPU free (services stopped) | GPU shared (visual + avatar + api loaded, idle) |
  |---|---|---|
  | one full 1 s window (21 positions) | 14.5 ms median, 14.8 p90 | 16.7 ms median, 20.3 p90 |
  | 3 new crops (0.2 s at 15 Hz) | 3.1 / 3.6 ms | 2.9 / 3.5 ms |
  | 1 new crop | 1.7 / 2.3 ms | 1.8 / 3.2 ms |

  Memory of the process: 364 MiB allocated, 522 MiB reserved by torch (GPU 5.8 → 6.3 GB of 12 GB with the kiosk loaded).
  fp16 is slower (18.7 ms) and gives the same confidence, so fp32 stays. Whole-clip check on GPU: confidence 9.55, offset +3
  (repository documents 10.02 / 3).
- Not measured: cost while the avatar generates (GPU at its ~13 faces/s limit) and its effect on the avatar's frame rate;
  accuracy on the C920, Vietnamese speech and a real second speaker.
- Services stopped 17:5x and started again (visual 396353, avatar 396392, api 396414); all three ports listening, av-worker
  loaded without errors.

## Capture ready for a kiosk measurement of SyncNet — 2026-11-11

- `Visual/tools/asd_capture.py`: the operator capture (`VISION_ASD_CAPTURE_DIR`) now also keeps the 224×224 colour face view
  of each crop (JPEG 95) and the guide has a `lip_other_voice` phase (lips move without a voice while a video or another
  person talks). The live path is unchanged: only the recording buffer asks for colour views. Focused Visual tests pass
  (37); the 13 failures in `tests/application/test_ports.py` and `tests/presentation/test_mission_control.py` and the
  `tests/test_imports.py` failure (it imports `Visual/.venv`) are the same before the change.
- `output/voice-gate-sync-2026-11-11/sync_capture_eval.py CAPTURE_DIR`: SyncNet confidence, best offset and Light-ASD
  probability per labelled phase. Checked end to end on a synthetic capture made from `example.avi` through the real
  recorder at 15 Hz: speaking median 8.7, lip-over-other-speech median 3.3, threshold 5.75 → 100 % / 97 %; Light-ASD 1.00 / 0.99.
- Not done: no kiosk capture yet (it records staff faces and voices, so it waits for the user's go); SyncNet is not wired
  into Visual or the gate.
- 18:16 capture switched ON at the user's request: `VISION_ASD_CAPTURE_DIR=.runtime/asd-capture` in `.runtime/kiosk.env`,
  `trendcoffee/visual_worker.py` now honours it (`capture_buffer`, test `tests/test_visual_capture.py`; uncommitted, the
  file also carries the earlier uncommitted C920 tuning). Visual restarted (pid 411705). **Every voice session is recorded
  (faces, audio) until that line is deleted and Visual restarted.** Waiting for the staff run of
  `Visual/.venv/bin/python Visual/tools/asd_capture.py guide .runtime/asd-capture`.

## SyncNet measured on the kiosk itself (staff capture, real café noise) — 2026-11-11

- Capture 18:21–18:31 (one staff member, C920, Vietnamese, real F&B noise, kiosk speaker not muted), 599 s, colour views at
  14.7 Hz. The user noted the 7 phases could not be done as in a lab: Silero VAD heard no speech at all in `silent_video` and
  `lip_other_voice` (no other voice loud enough), so the "other voice" negatives are made from the capture itself: the audio
  of each phase where the guest reads aloud, shown with the face views of another phase (lips moving silently, or the guest
  saying other words). Scripts and results: `output/voice-gate-sync-2026-11-11/sync_capture_eval.py`, `sync_capture_roc.py`,
  `result-kiosk-capture.txt`, `result-kiosk-roc.txt`. Raw capture kept at `.runtime/asd-capture/` (249 MB, faces and audio,
  directory mode 700).
- Live gate in that session: guest speech accepted 148/148, 147/147, 73/76 packets; café noise gave 0 speech packets in the
  four phases without the guest's voice.
- Kiosk audio–video offset from matched speech: −1 frame (−40 ms), 98 % of 137 windows within ±1 frame.
- Windows with VAD speech in ≥ 70 % of the window; confidence = median over offsets − best distance within ±2 frames of −1:

  | Window | Keep 95 % of guest speech at | Moving-lip negatives rejected | of which silent mouthing |
  |---|---|---|---|
  | 1.0 s | 3.21 | 87 % | 89 % |
  | 1.5 s | 3.41 | 93 % | 98 % |
  | 2.0 s | 3.73 | 95 % | 98 % |

  Without the offset restriction 1.0 s rejects only 73 %. Light-ASD on the same windows at 0.7: keeps 90 % of guest speech,
  rejects 20 % of the moving-lip negatives (median 0.98 on them); with only café noise it scored silent mouthing 0.95–0.98.
- SyncNet's confidence on real kiosk speech is about half the lab clip's (median 5.2 vs 10.5), so the lab threshold (6.5)
  does not transfer.
- Limits: one person, one session; the "other voice" is the same person's voice from another moment; not a live measurement.
- Capture switched OFF again (line removed from `.runtime/kiosk.env`, Visual restarted).
- Next (not started): Visual computes the calibrated confidence on ~1.5 s and publishes it with ASD; the gate requires it
  wherever ASD alone opens audio or enrols the voiceprint.

## SyncNet lip sync live in shadow mode (5242a3c) — 2026-11-11

- User decision: before the voiceprint exists, phrases too short for lip sync (< 1.52 s) still pass on ASD.
- Live adapter threshold, measured on the staff capture with the exact live computation (isolated 1.52 s windows, VAD speech
  ≥ 70 %, offset −1; `output/voice-gate-sync-2026-11-11/sync_adapter_eval.py`, `result-kiosk-adapter.txt`):

  | Threshold | Guest speech kept | Silent mouthing over other speech rejected | Guest saying other words rejected |
  |---|---|---|---|
  | 3.00 | 95 % | 95 % | 82 % |
  | 3.25 | 93 % | 97 % | 85 % |
  | 3.50 | 91 % | 98 % | 86 % |

- Built (tests first): Visual `domain/lip_sync.py`, `infrastructure/active_speaker/syncnet.py`, sync windows from colour face
  views in `AVBuffer`, scored in the ASD worker every ≥ 0.24 s, optional `sync` field on the pushed `asd` event; Audio
  `FaceTrackBuffer.lip_sync`; gate `Signals.guest_sync` plus `guest_sync` / `sync_raw` in `.runtime/voice-gate/gate-*.jsonl`.
  **Shadow mode: no gate rule reads it yet.** `trendcoffee/visual_worker.py` turns it on (`TREND_LIP_SYNC=0` turns it off;
  uncommitted together with the C920 tuning and the capture switch in the same file).
- Tests: root 770 passed, 9 skipped, 1 xfailed, 13 environment collection errors; Visual touched suites 354 passed; Audio domain
  130 passed (with `PYTHONPATH=src`: Audio's own `.venv` imports another checkout, `/home/metek/Projects/jarvis/Audio`).
  `test_av_worker_ready` caught a crash: a face buffer without `lip_sync` stopped the gate task; the read is now guarded.
- Live: Visual 439793 ("SyncNet on cuda, offset −1 frames"), API 446592; GPU 6.5 GB of 12 GB with everything loaded.
- Next: read `guest_sync` in the new decision logs from real use; if it separates there too, let the gate require
  `guest_sync ≥ 3.0` where ASD alone opens audio before the voiceprint, and for voiceprint enrolment.

## SyncNet now decides: low lip sync vetoes ASD-only audio (72e10cb) — 2026-11-11

- Live logs 18:47–19:49 in shadow mode (`guest_sync`, windows ≥ 70 % speech): silent guest face (ASD ≤ 0.3) 208 windows,
  none ≥ 3.0; ASD high and voice guest (≥ 0.5) 320 windows, 88 % ≥ 3.0; ASD high, voice unknown 73 %; ASD high, voice
  ≤ 0.35 49 % (mixed: some are the guest with a wrong voice score, e.g. 19:40:34 lip sync 6.8). Likely lip test at 19:43:07
  (ASD 0.97, voice 0.45, lip sync 1.25, accepted as `kept_asd`; Codex heard "Có kem tươi nữa", "Đổi tên thôi"): now cut.
  A guest's own words at 19:42:09 had lip sync 2.4 but a matching voice (0.69): voice decisions are not vetoed.
- Rule: `Thresholds.sync_accept = 3.0`. Below it (and only when a score exists): no rule 2 confirmation or release, no
  `kept_asd` / `kept_asd_short` / ASD barge-in, no rule 6 mix → `silenced_lip_sync`. Once lip sync runs in a session the
  voiceprint learns only from packets scored ≥ 3.0. No score (short phrase, first 1.5 s, lip sync off) → unchanged.
- Replay of those logs (logged scores; approximate): voice-confirmed guest packets 604 → 588 accepted (−2.6 %); packets
  without a voice decision 1105 → 1017 (−8 %, mix of guest and lip tests; speaker not labelled).
- Tests: gate 117 passed, 1 xfailed; root suite 779 passed, 9 skipped, 1 xfailed, 13 environment errors (one run had one
  failure that the next run did not reproduce, as noted before). API restarted 19:55 (pid 486891); the first start raced
  with the old process shutting down and had to be repeated.
- Rollback: `TREND_LIP_SYNC=0` in `.runtime/kiosk.env` and restart Visual (no scores → old behaviour), or revert 72e10cb.
- Still open: lip movement over another voice in a phrase shorter than 1.52 s passes on ASD (user decision); thresholds rest on
  one capture and one evening of staff use; missing ASD with a visible face is unexplained.

## Codex guest reasoning upgraded to medium — 2026-11-12

- User requested upgrading Codex/agent reasoning effort from low to medium.
- `CodexVoice._create_thread` now sends `model_reasoning_effort: medium`; model remains
  `gpt-6-luna`, Fast/priority remains disabled and model fallback remains off.
- Updated the existing thread-configuration regression and current project rules.
- Verification: `tests/test_av_transport.py` and `tests/test_codex_threads.py`: 20 passed; `git diff --check` clean.
- Applied: restarted only the owned API service (pid 8786). `/health` and
  `/api/kiosk/status` return HTTP 200; kiosk enabled, no active guest at verification.
  Newly created guest threads use medium; response latency was not remeasured.

## Lip-sync retest read; overlap path now vetoed too (62f8fb9) — 2026-11-12

- Staff retest 09:33–09:43 (speaker inferred from voice/lip-sync scores and what Codex heard; step times not given):
  lip movement over another voice with the voiceprint ready 09:42:28–09:42:43, 135 packets, none accepted; while Trend spoke,
  3 tries, none accepted; guest speech 09:42:07 and 09:42:46–53, 116 packets, all accepted (lip sync 3.9–7.8).
- Three leaks, 68 packets; Codex answered words of the other voice:
  - 09:42:25, 23 packets ("Trâm tươi trà vải đào vô bánh tráng"): held onset released on an uncertain voice score 0.42; lip
    sync later 3.35–3.52, just above 3.0. Not changed (one borderline case).
  - 09:43:08, 30 packets ("Tất cả bánh tráng. Avocado, trà bánh"): a second person in view → overlap path (rule 5/6); the
    mix and TSE output had no own lip-sync score, lip sync around them 0.3–1.8. **Fixed (user chose this proposal only).**
  - 09:43:18, 15 packets ("Trà thảo mộc, bánh lan"): a 1.2 s phrase passing on ASD (lip sync ≈ 0 but no usable score).
    Not changed: the user kept "short phrases pass on ASD".
- Fix: rule 6 mix needs the packet's own score ≥ 3.0 or no low score in the last 10 s; a rule 5 stretch whose middle score
  (or, without scores, the newest one ≤ 10 s old) is < 3.0 leaves as silence. Replay of today's logs: that leak 33 → 0
  accepted, guest speech 116 → 116, everything else unchanged. Tests: gate 127 passed; root 790 passed, 9 skipped, 1 xfailed,
  13 environment errors. API restarted (pid 35706); Visual and avatar had been restarted by someone else before (pids 2680,
  2820), SyncNet still loaded.

## Retest after 62f8fb9 read (2026-11-12 09:57–10:14) — overlap fix holds; lip sync now cuts some real speech

- Mostly real staff use (orders 09:59–10:05, a long talk to Trend about recognition errors 10:10–10:12), few deliberate
  lip tests. Speaker inferred from voice/lip-sync scores and what Codex heard.
- Overlap path (fix 62f8fb9) live: another face talked in 107 speech packets; 5 accepted (10:02 "Bánh… Roll", the guest;
  10:11:0x lip sync 2.5–4.4). With lip sync 0.0–0.5 (10:10:5x) nothing passed. Lip-movement-over-another-voice moments
  10:08:25 (35 packets, voice 0.10, lip sync 1.8), 10:11:28, 10:12:28: none accepted.
- New cost: `silenced_lip_sync` 92 packets, 23 with a guest-like voice (≥ 0.5) and 35 without a voice score. In the long
  talk the guest's own sentences reached Codex in pieces ("Hay là nó hay bị nhầm chữ Bắc" / "với chữ kem"); lip sync on
  the guest's speech there was often 2–3 (lower than the 3.9–7.8 of earlier tests).
- Before the voiceprint, 10:06:31–36: ~60 packets accepted while ASD was mostly missing (None) after a rule 2 release; lip
  sync 3.0–3.5 then 1.89; Codex heard "Trô nhỏ cái… mít to dữ vậy" (talk not addressed to Trend; known limit plus the
  unexplained missing ASD). A missing ASD does not end a rule 2 release (only 4 explicit silent-face packets do).
- Replay of today's logs (logged signals, approximate), accepted packets per window:

  | Rule | Lip tests today (3 windows, 219 packets) | Guest talk 10:10–10:12 | Guest orders 09:59–10:05 |
  |---|---|---|---|
  | no lip sync | 53 | 398 | 392 |
  | now: < 3.0 vetoes | 0 | 331 | 374 |
  | 3.0, not when voice ≥ 0.5 | 0 | 349 | 374 |
  | < 2.5 vetoes | 0 | 347 | 386 |
  | < 2.0 vetoes | 0 | 371 | 389 |

  Staff capture at 2.5 (2026-11-11): guest speech kept 99 %, silent mouthing rejected 90 %, guest saying other words 78 %.
  Not changed: threshold choice waits for the user.
- 2026-11-12 user chose 2.5: `Thresholds.sync_accept = 2.5` (commit after 62f8fb9); gate tests 128 passed, root 791 passed,
  9 skipped, 1 xfailed, 13 environment errors; API restarted. Not yet measured live at 2.5.

## First use at lip sync 2.5 read (2026-11-12 10:22–10:32)

- 631 speech packets, real staff orders and a real complaint ("Ủa, hai ly mà sao một trăm năm mươi sáu ngàn"); no deliberate
  lip test, so blocking at 2.5 is not re-measured live. `silenced_lip_sync`: 0. Long sentences reached Codex whole.
- Still cutting real speech, now through the **voice score**: during the complaint (10:28:33–10:28:36, guest ASD ≈ 1.0) the
  guest's own excited words scored 0.16–0.37 and were `silenced_other_voice`, while lip sync was 3.8–7.2; Codex got the
  complaint in pieces ("Nhiêu", "Một ly trà đào", …). Lip tests so far never scored above 3.5; guest speech median ≈ 5.
  Possible next rule (needs the user): high ASD and lip sync ≥ 5 accept even on a voice reject.
- Unclear: 10:28:23 "Năm tháng nào đó" (before the voiceprint, lip sync 2.7, no voice score).

## Voice order quantity doubled after a failed checkout — fixed (2026-11-12)

- Complaint 10:28 ("hai ly mà sao một trăm năm mươi sáu ngàn"): Codex called `kiosk_checkout` with Trà vải đào ×1
  and no fulfillment → `fulfillment_required`, but the drink had already been added to the kiosk cart. After the
  guest said "Dùng tại quán", Codex resent Trà vải đào ×1 with the fulfillment; the cart merged it → order ×2,
  156.000đ (merchant slug `5d54443943`, card 10). Codex's arguments were right; the kiosk doubled them.
- Rollouts 2026-11-06..12: 30 failed checkouts carrying lines; 27 retries resent them, 26 doubled every drink
  (e.g. 2026-11-07 Trà vải đào 3 → 6; today also 10:31 cinnamon roll 1 → 2). The 3 retries without lines were right.
- Fix (`trendcoffee/kiosk.py`, `kiosk_checkout`; user asked that the drink stay on screen while Trend asks
  "mang đi hay tại quán?", so a first rollback version was replaced): a call that adds lines and then fails keeps
  them in the cart and remembers the cart before it and what it added (`self.unplaced`). The next
  `kiosk_checkout` whose lines contain every drink of that failed call (by item id, quantity ≥) into the cart it
  left, untouched since, starts again from the cart before it, then adds. A later cart change, or a resend
  lacking one of those drinks, adds normally. Order placement and its idempotent retry are unchanged.
- Replay of the recorded failed checkouts with this rule: all 26 resends are folded (no doubling); the 3 retries
  without lines were already right; no cart change between the two calls in any of them.
- Tests in `tests/test_voice_checkout.py`: the 10:28 shape (resend + a new drink), resend alone, retry without
  lines, and a cart change in between (red before, green after). Root suite 795 passed, 9 skipped, 1 xfailed,
  13 environment errors; ruff clean. API restarted (pid 79668), `/health` 200. Not yet verified with a live
  voice order.
- The 10:28 support request was `queued_local` (not delivered): staff should check order `5d54443943` by hand.

## Real use at lip sync 2.5 read (2026-11-12 10:32–11:19)

- ~1,550 speech packets, almost all real staff orders; no clear deliberate lip test. Packets with guest ASD ≥ 0.7 and lip sync
  < 2.5 since 10:22: 63, none accepted (lip sync working in real use). Lip sync cut almost no real speech.
- Main remaining loss is the **voice score** on the guest's own short answers: since 10:22, 93 packets with ASD ≥ 0.7 were
  `silenced_other_voice` (voice 0.16–0.37); 73 had no lip-sync score yet, 8 had ≥ 5. Example 11:08:07–11:08:16: Trend asked
  "dùng tại quán hay mang đi?", the guest's answer was cut twice (voice 0.27–0.33) and only the third try got through.
- Replay (logged signals, approximate), accepted packets, current gate vs `voice_reject` 0.25:

  | Window | Now (reject 0.35) | Reject 0.25 |
  |---|---|---|
  | guest answers cut today (4 windows, 112 packets) | 9 | 97 |
  | lip test 09:42:28–43 (137 packets) | 0 | 28 |
  | other lip tests (A, B, 10:08:25, 11:12:02) | 29 | 29 |
  | everything since 10:22 (2,186) | 1,385 | 1,492 |

  Not changed: needs the user, and the 28-packet lip-test leak at 0.25 should be closed first.
- 11:11:59–12:00.1 (before the voiceprint): a rule 2 release carried 8 held packets without their own lip-sync score while
  lip sync just before was 0.08–0.68; Codex heard "Vẫn liền hả", "Mang đi" (speaker unclear).

## Merchant rejections now log the merchant's reason (2026-11-12)

- Read of 11:05–11:20 after the quantity fix: 3 failed checkouts retried, all 3 orders had the requested quantities
  (11:08 Trà vải đào 1 / Latte 1 / Trà Bắc 3, 11:11 cam vắt 1, 11:16 Chocolate Coco 1); the other 13 checkouts matched.
- Two orders were rejected by the merchant at creation (11:08:28 Trà vải đào, Latte, Trà Bắc ×3; 11:19:36 Matcha latte,
  Cinnamon rolls, Salted egg charcoal croissant): stored `merchant.state = rejected` (an HTTP 4xx, not 5xx), but
  `MerchantClient._request` dropped the status and body, so the reason is lost. Same for earlier rejections.
  Unverified guess: Trà Bắc or the croissant unavailable on the merchant while the kiosk menu says `unknown`.
- Change (`trendcoffee/merchant.py`): a non-2xx merchant answer logs `Merchant <method> <path> rejected at HH:MM:SS
  with HTTP <status>: <first 300 characters of the body on one line>`; a failure while reading that body keeps the
  rejection a rejection. Test `tests/test_merchant.py::test_a_rejection_logs_the_merchant_status_and_reason` (red
  before, green after). Root suite 796 passed, 9 skipped, 1 xfailed, 13 environment errors; ruff clean. API restarted.
- Done (user go-ahead "progress"): commit after 1ebd564 — `voice_reject` 0.25, and lips moving while lip sync < 2.5 start
  the 10 s ASD distrust, during which an ASD-only onset release needs the releasing packet's own lip sync ≥ 2.5. Replay:
  cut guest answers 9 → 98 of 112 accepted, all lip tests unchanged (09:42:28–43 stays 0), all since 10:22 1,385 → 1,493,
  long guest talk 347 → 337. Tests: gate 135 passed; root 803 passed, 9 skipped, 1 xfailed, 13 environment errors. API
  restarted. Not yet measured live.

## Payment screen names take out / dine in under the order code (2026-11-12)

- User request (screenshot of order #5FD17B85F7): under the order code on the checkout payment screen, show how the
  order is served, in the kiosk language: "Mang đi" / "Take out", "Tại quán" / "Dine in", plus " · Bàn N" /
  " · Table N" when a table is set. Existing translations only (`translations.ts` not changed).
- `frontend/src/orderPlace.ts` (+ `orderPlace.test.ts`, red before, green after); `PaymentQr` takes optional
  `fulfillment` / `tableLabel` (only `CheckoutResult` passes them; the progress view is unchanged); CSS reuses the
  order-code style (`.payment-order-place`).
- Checks: frontend 80 tests passed, typecheck, oxlint, prettier clean; `npm run build`; browser test
  `tests/test_merchant_browser.py` asserts "Mang đi" under the code (2 passed; 375 px screenshot shows "MANG ĐI" under
  "#MERCHANT-BROWSER"). The kiosk page must be reloaded to load the new assets.

## First use after 2d6e8c3 read (voice reject 0.25 + lip-sync distrust; 2026-11-12 11:36–12:15)

- Lips moving with lip sync < 2.5 (guest ASD ≥ 0.7): 129 packets, 3 accepted, all `kept_voice` (a matching voice, by
  design). Lip-movement-like moments 11:52:14, 11:52:18, 11:53:38, 11:54:02 (held by the new distrust), 11:54:04: none
  accepted.
- Voice-score cuts of the guest's face (ASD ≥ 0.7, Trend silent): 24 of 646 packets (3.7 %), voice 0.09–0.13, against
  91 of 1,207 (7.5 %) at 0.35 earlier today. Short answers passed at once ("Dạ có", "Tại quán" 12:07).
  `silenced_lip_sync` on the guest's face: 23 (3.6 %).
- 11:51–11:55 a group stood at the kiosk: the guest's remarks to the others reached Trend with good lip sync (3–4)
  ("Thấy không, hồi nãy em nói cái câu nó nghe chưa hết", …) — the known limit: the gate cannot tell whom the guest
  addresses. 12:04:33 the guest's repeat "bánh lạt" was cut at voice 0.12 (lip sync 2.8).

## Header and boot logo: Halloween → Noel (2026-11-12)

- User request: replace the Halloween "Trend Coffee" logo with `frontend/public/noel_logo_trend.png` (1448×1086, content only
  ~1404×634 inside transparent margins). A margin-cropped, 800 px wide copy is `frontend/Category/Noel Trend Coffee logo.png`
  (the original in `public/` is untouched); `App.tsx` imports it for the top bar and the boot screen (`brandLogo`; the unused
  `brand-halloween` class became `brand-noel`). The old `Haunted Trend Coffee logo-2.png` stays in `Category/`.
- Checks: frontend 80 tests, typecheck, oxlint, prettier; `npm run build`. Screenshot of the live kiosk header (Chromium, 1280 and
  375 px): logo 105×48 px, no overflow. The page must be reloaded to load the new assets.

## Real use read, 2026-11-12 12:15–12:42 (gate 2d6e8c3)

- 1,118 speech packets, 851 accepted; orders plus a guest talking with a colleague about the screen design.
- Lips moving with lip sync < 2.5 (guest ASD ≥ 0.7): 73 packets, none accepted.
- Guest's face, Trend silent (765 packets): `silenced_other_voice` 0 (was 3.7 % at 11:36–12:15 and 7.5 % before the
  0.25 change), `silenced_lip_sync` 34 (4.4 %), `silenced_uncertain` 0.
- 12:19 the guest's talk to a colleague ("Còn cái logo này em làm xinh nữa", …) reached Trend with lip sync 3.6–7: the known
  limit (the gate cannot tell whom the guest addresses). Short words read one by one at 12:37–12:38 passed on ASD (user
  decision for phrases < 1.52 s).

## Trend asks every new guest for fulfillment and a note before the first order (2026-11-12)

- User request: each new guest (one conversation/Codex thread) is always asked how the order is served and for a note.
- `trendcoffee/codex_voice.py` `INSTRUCTIONS`: new "FIRST ORDER OF A NEW GUEST" rule — before the first order, one short
  question for what is still missing ("Bạn dùng tại quán hay mang đi, và có ghi chú gì cho món không ạ?"), skipping parts
  the guest already said; the order is not placed until the answer, and the requested drinks sit in the cart on screen
  meanwhile (`kiosk_checkout` with `hold=true`, see the follow-up below); the answer (even "không") places the order in
  one kiosk_checkout with item notes; the note question is not repeated, later orders reuse the fulfillment.
  The "checkout as soon as fulfillment is known" and delegated-choice rules now defer to it. `VOICE_INSTRUCTIONS`: the voice
  delegates fulfillment and note answers, including a plain "không". Project rules updated.
- Cost: an order that names the drink and the fulfillment but no note now takes one more guest turn before the QR.
- Test `tests/test_voice_checkout.py::test_a_new_guest_is_always_asked_how_it_is_served_and_for_a_note` (wording only; red
  before, green after). Root suite 804 passed, 9 skipped, 1 xfailed, 13 environment errors; ruff clean. API restarted.
  Model behaviour not yet verified live.
- Follow-up (13:05–13:06 live): Trend asked the question correctly, but the drinks were only shown on the menu, so the dock
  said "Your cart is empty" (the user wants them in the cart while asked). `kiosk_checkout` gained `hold=true`: the lines go
  into the cart and the cart view opens, nothing is ordered (`held: true`), even with a known fulfillment; the next
  kiosk_checkout resending those lines (with notes and fulfillment) is folded like a retry (`self.unplaced`), so they are
  counted once and the notes land on the right lines. The prompt now holds the drinks in the same turn as the question.
  Tests: hold with and without a known fulfillment, schema; root suite 811 passed, 9 skipped, 1 xfailed, 13 environment
  errors; ruff clean. API restarted. Not yet verified live.

## Guest's first words kept when the releasing lip sync covers them (commit after 2d6e8c3) — 2026-11-12

- User: "cắt nhầm câu trả lời khách". Lip-sync cuts 11:36–12:42 (93 packets) sat mostly at the start of the guest's phrases
  or during overlaps: the first windows of a phrase still hold the sound before it. Tried on the kept logs:
  `sync_accept` 2.0 (staff capture: silent mouthing rejected 90 % → 78 %, rejected); a mid-phrase hold-and-re-check (+3
  packets only, dropped); **release cover**: when the packet releasing an onset scores ≥ `RECHECK_ACCEPT` 3.0, the
  low-scored held packets leave with it (+29 of the guest's packets, lip-like moments unchanged) — implemented, test first.
  2.5 was not used for the cover: a 09:42:33 lip-test onset was released by a packet scoring 2.53.
- Gate tests 99 passed (one older test now confirms with 2.8 so it still checks that low lip sync does not confirm);
  root 808 passed, 9 skipped, 1 xfailed, 13 environment errors. API restarted.
- Decision logs 11:07–12:42 archived in `output/voice-gate-logs-2026-11-12/` (the kiosk keeps only 30 files; the morning
  lip tests are already gone).
- Short words 12:37–12:38 ("Dâu đá", "Cam", "Xoài", "Tiramisu"; user reported them cut): the gate passed them all
  (`kept_asd_short`, released 0.6–0.8 s after each word). Codex heard "Dâu đá" and "Cam" while Trend was saying the QR
  sentence and did not act on them; at 12:37:53 the next late-released word cut off Trend's new reply (460 ms dropped), and
  "Xoài … Tiramisu … Matcha" were transcribed only when the voice session ended at 12:38:39 (no reply for ~45 s). Native
  turn-taking after a barge-in, not a gate cut; not investigated yet.

## Hidden voucher: TestAI replaces Testmon (2026-11-12)

- User request: new voucher code `TestAI`. Public merchant read: `TestAI` active, `percent_order` 10 %, 30 uses left,
  2026-11-12 03:36Z – 2026-11-15 03:36Z, bank transfer allowed, 124 eligible variants, slug `fa180e0df6`; `Testmon` now
  inactive with 0 uses. `HIDDEN_VOUCHER_CODE = "TestAI"` (`trendcoffee/merchant.py`); the eligibility rules and the 10 %
  ceiling are unchanged. A live check of `hidden_voucher` for a Trà vải đào order returned `fa180e0df6`.
- Test `tests/test_hidden_voucher.py::test_the_kiosk_merchant_uses_the_hidden_voucher` now expects `TestAI` (red before,
  green after). API restarted. Not yet seen on a real order: the merchant total should be 10 % below the listed total.

## Why Trend stayed silent after short words (12:37–12:38): the native voice left the guest turn open — 2026-11-12

- Not the gate: all 9 phrases 12:36:56–12:38:28 were forwarded (`kept_asd_short`, 0.6–0.8 s after each word).
- Rollout `01a1ce41-eb99`: one user item was created at 12:37:53.7 (UUIDv7 time of its id) and logged only at session close
  12:38:39.6 with "Te. Xoài. Đánh lạnh. Tiramisu. Matcha": the guest turn opened by a 0.32 s burst (4 packets) never ended, so
  no reply was made for 46 s. "Dâu đá" and "Cam" were separate, ended turns spoken during the QR sentence; no reply followed.
- Probe with synthetic speech straight into the native voice (no microphone, no gate, tools refused):
  `output/voice-turn-end-2026-11-12/turn_end_probe.py`, results `turn-end-*.json`.

  | Session | Burst | Result |
  |---|---|---|
  | fresh | "Te" 0.32 s | turn ended after 2.2 s, reply |
  | after one request + reply | "Te" 0.32 s | turn open 17 s until the next word (`history-no-bargein`) |
  | after a barge-in over a reply | "Te" 0.32 s | open 17 s until the next word (`reply-bargein`) |
  | after a barge-in over the kiosk's QR sentence | "Te" 0.32 s | open 17 s until the next word (`qr-bargein`) |
  | after one request + reply | "Te" 0.32 s | ended after 3.2 s (`unstick`) |
  | after one request + reply | "Cho mình hai" 0.79 s (incomplete sentence) | ended after 2.6 s |
  | any | "Xoài", "Tiramisu", "Matcha", "Mang đi" 0.4–0.6 s | ended after 1.3–1.7 s; "Te" not picked up at all twice |

  So: a very short burst (≈0.3 s) after some conversation opens a guest turn that the native voice often (3 of 4 trials)
  does not close until more speech arrives; it is not caused by a barge-in, by the QR sentence or by an incomplete
  sentence. Turn ending is inside the Codex native voice (`thread/realtime/start` has no turn-detection setting here).
  Not explained: why the four later words did not close the turn in the live case (in the probe the next word did).
- Older than the gate: 27 user turns stayed open ≥ 12 s on 2026-11-10..12 (some are long sentences), e.g. 11-10 08:53
  "Cho mình hai" 22 s until close, 11-11 17:34 93 s.
- Diagnostics defect found on the way: "A guest turn cut Trend off … N ms dropped" fires at almost every guest turn
  (371 of the last 400 report 340–520 ms): `SpeakerTrack.buffered_ms()` is the standing 500 ms playout target, not
  speech. It does not show that Trend was speaking; same for "reply audio arrived while the speaker was stopped".
- `appendSpeech` during the probe's open turn was not spoken (one trial, the turn had already ended): not a proven way out.
- Not fixed. Candidate (needs the user's go; `trendcoffee/kiosk.py` has another session's uncommitted work): a kiosk
  watchdog — a guest turn open for ~4 s after the last forwarded speech hands the words heard so far to Codex
  (`start_turn`, as `take_over_promise` does), so Trend answers or asks again instead of staying silent.

## Remaining 2026-11-12 work committed (user: "commit to latest code")

- Committed in this order after the voice-order work: guest reasoning effort medium (`4ea6804`); staff buttons hidden on every
  page load + `TREND_STAFF_PROMPT=off` + compact staff prompt (`be87aad`); METEK logo on the Volt pet + compact layout
  (`f1a7771`); `docs/workflows/kiosk-project-rules.md` (first tracked here); the rebuilt `trendcoffee/static/` bundle.
- `tests/test_staff_code_browser.py`: 7 of 32 browser tests failed at random (the same parametrised flow passed for one value
  and failed for another) because the fixture pressed Ctrl+Alt+S right after `goto`, before React had mounted the shortcut
  listener. The fixture now waits for `.topbar` / `.assistant-idle` first; 13 passed twice in a row.
- Left out on purpose: `frontend/public/CLAUDE.md` is an unrelated "Enterprise MCP Platform" document and Vite copies it to
  `trendcoffee/static/`, so the live kiosk serves it at `/CLAUDE.md` (HTTP 200); it should be deleted or moved out of `public/`.
  Committed afterwards at the user's request: kiosk autostart + launcher boot-id (`b5a8217`) and the onboarding refresh
  (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `docs/ONBOARDING.md`, `codegraph.json`, `.gitignore`).

## Native voice checked against Codex 0.167.2; small clean-ups (2026-11-12)

- User asked whether the kiosk uses the Codex native voice / app-server correctly. Sources: schema generated from the installed
  CLI (`generate-ts --experimental`, kept in `.runtime/codex-schema-0.167.2/`), strings of the binary, and the Codex source at tag
  `rust-v0.167.2` (read through a web fetch; the long core file was partly summarized). The official app-server docs do not
  document the realtime methods. Result: every call the kiosk sends matches the 0.167.2 shapes.
- Turn ending cannot be set from the kiosk: V3 sends no `turn_detection` and has no commit / end-of-turn client event (only V2 uses
  `server_vad`, 500 ms, fixed in code). So the stuck guest turn (entry above) can only be answered by the kiosk handing the heard
  words to Codex; the watchdog was built afterwards (next entry).
- Done, test first (red, then green): (1) `CodexVoice.argv` no longer passes `--enable realtime_conversation`; `codex features
  list` shows it as removed and `thread/realtime/listVoices` returns the same voices with and without it (live app-server,
  checked); the running app-server of the restarted API has no such argument. (2) The "A guest turn cut Trend off" warning and the
  `reply_cuts` count used `SpeakerTrack.buffered_ms()`, which counts native's silent frames; new `audible_ms()` counts only speech
  and the kiosk uses it, so a guest turn while Trend is silent is no longer logged as a cut (test reproduced the live case:
  500 ms dropped with no words queued). A real cut still counts (existing tests). (3) `docs/workflows/kiosk-voice.md` protocol
  references now name 0.167.2 and the facts above.
- Not changed, on purpose: `initialItems` repeats `prompt` because a prompt-only change failed and aligning the startup item
  produced the reply (native short-turn entry above); an earlier suggestion that the duplicate might be harmful was wrong.
  `flushTranscriptTailOnSessionEnd` is not used; it would hand the tail to Codex at session end only, not fix the silence.
- Checks: root suite 814 passed, 9 skipped, 1 xfailed, 13 environment collection errors (same 13 as before); ruff check and
  format clean. API restarted (pid 275048). Not yet seen live: how many "cut" lines remain per guest turn.

## Guest-turn watchdog: the kiosk hands the words of a turn the native voice left open to Codex (2026-11-12)

- User go: "làm watchdog lượt khách". Cause and limits are in the entries above (V3 has no turn-detection setting and no commit
  event; the kiosk cannot end the turn).
- Design, test first (`tests/test_open_turn.py`, 10 tests; red 8 of 10, then green): on `thread/realtime/userTurn/started` the
  kiosk starts a watcher in `InteractionHost._open_voice` (`watch_open_turn`). It waits `OPEN_TURN_WAIT` = 4 s without guest
  speech accepted by the gate, new user transcript deltas or Trend speech (`self.playing`). Turns that closed by themselves did
  so within 1.3–3.2 s in the probe, so 4 s sits above them. A user `transcript/done` or an `assistantTurn/started` ends the watch.
  If words were heard it runs `codex.start_turn(thread, open_turn_turn(words, history))` and tells the voice with a developer
  note (`open_turn_note`: do not delegate those words again, relay Codex's result; new requests are delegated as usual), the same
  two steps as `take_over_promise`. The turn text asks Codex to act on a clear request, otherwise to ask one short question, and
  never to add words. One hand-over per turn; `audio_metrics["open_turn_handoffs"]` counts them; the log line is
  "A guest turn stayed open at …, N s after the last speech; the kiosk hands the N words heard to Codex" (numbers only).
- No words heard: only the log line "… no words heard; nothing handed to Codex", no Codex turn (a burst nothing transcribed).
- Words are found by role, not turn id: in the probe a delta ("Ừ") came 50 ms before `userTurn/started`, and `NativePeer`
  keeps one id per role once a delta has arrived, so the start event's id can differ from the transcript's. Two tests cover this.
- Tests were checked by breaking each guard in turn (done / answer do not close the turn, playing does not hold it back, new
  words do not renew the wait): all caught; one test was tightened after a break slipped through.
- Real Codex, synthetic speech (copy of the turn-end probe with a `!turn:` step, scratchpad): after `turn/start` the voice spoke
  2.1 s (run 2) and 4.7 s (run 1) later while it was idle. NOT verified: the case that matters, a hand-over while the guest turn is
  still open. In both runs the 0.32 s "Te" opened no guest turn at all (`userTurn/started` never came), so the stuck turn was not
  reproduced; whether the voice speaks Codex's answer while its guest turn is open is unknown until a live test.
- Checks: root suite 824 passed, 9 skipped, 1 xfailed, 13 environment collection errors (same 13); ruff check and format clean.
  API restarted (pid 285678). To read after a live test: `rg "stayed open" .runtime/kiosk-api.log`.

## Kiosk voice-layer config vs the Codex CLI default (A/B, synthetic speech) — 2026-11-12

- User: voice works smoothly in Codex CLI / desktop / chat but not on the kiosk; compare the kiosk config with the CLI's.
- CLI config (Codex source at `rust-v0.167.2`, `tui/src/chatwidget/realtime.rs`, read through a web fetch): the TUI sends only
  the thread id and an SDP offer on the active thread, V3, voice from config; no prompt (so Codex's own `BACKEND_PROMPT`,
  "You are Codex, an OpenAI general-purpose agentic assistant"), no initial items, no handoff mode, no ack filler.
  The kiosk sets `prompt` + `initialItems` (`VOICE_INSTRUCTIONS`), `realtimeStartInstructions`, `includeStartupContext: false`,
  `delegationAckFiller: true`, `codexResponseHandoffMode: "commentary"`.
- Harness `output/voice-config-ab-2026-11-12/ab_voice.py`: the same Codex thread for both (kiosk `INSTRUCTIONS`, the real menu
  from a copy of the database, kiosk tool schemas); tools answer from a fixed fixture (no merchant, order or printer); only the
  `thread/realtime/start` parameters differ (A = kiosk, B = CLI). Script, espeak-ng Vietnamese: "Cho mình xem thực đơn" →
  "Cho mình một ly cam tươi" → "Mang đi, không có ghi chú" → "Đơn của mình thanh toán chưa". Runs interleaved A,B,A,B,A,B;
  errors counted with the kiosk's own `ClaimGuard` / `promises` / `wrong_card`. Results in `ab-results/`.

  | | A kiosk | B CLI default |
  |---|---|---|
  | guest requests handed to Codex (turn or tool within −3…+10 s) | 7 / 12 | 11 / 12 |
  | "show the menu" handed over | 0 / 3 (run 5 said "Menu đã mở…" with no tool) | 3 / 3 |
  | results stated with no tool (`ClaimGuard`) | 2 (+1 the regex missed: "đã đổi đơn sang mang đi", run 1) | 0 |
  | order placed | 2 / 3 | 3 / 3 |
  | first sentence heard right ("thực đơn") | 3 / 3 | 0 / 3 ("chụp chân", "tụi tôi", "chụp đơn") |
  | tone | "Dạ … ạ" | "Ok", "Ừ", no "Dạ" |
  | reply start after the guest's transcript | 0.01–0.51 s | 0.01–0.57 s |

  B's errors: run 6 answered "cam tươi" with "Bạn muốn mình gọi hay tự làm?" (not handed over), and after the order was
  placed said "Mình chưa thấy xác nhận đặt hàng" (wrong relay). In B Codex starts its turn ~0.4 s before the guest's transcript
  ends: the voice hands every guest turn over; in A the voice decides, and it kept the menu request to itself every time.
- Reading: 3 sessions per side, synthetic voice, fixture tools: a signal, not a measurement of the kiosk. The kiosk voice
  settings make the voice answer by itself more often (the errors the guards catch live); the CLI default delegates almost
  everything but hears the first Vietnamese words worse and loses the kiosk's tone. Which kiosk setting causes the
  non-delegation is not isolated yet (prompt vs ack filler vs handoff mode). Nothing in the kiosk was changed.
- Follow-up, user: "chạy C1 và C2" (results `ab-results-c/`, same script and fixture, interleaved C1,C2 ×3). C1 = the kiosk
  parameters without `delegationAckFiller` and `codexResponseHandoffMode` (checked by capturing the real request: only those two
  keys differ). C2 = the CLI parameters plus a short café `prompt` (Vietnamese, "Dạ … ạ", hand every request to Codex), no
  initial items, startup context left at its default.

  | | A kiosk | C1 kiosk − filler/handoff | B CLI | C2 CLI + short prompt |
  |---|---|---|---|---|
  | requests handed to Codex | 7 / 12 | 8 / 12 (0, 4, 4) | 11 / 12 | 9 / 12 (4, 3, 2) |
  | menu actually shown (`kiosk_menu`) | 0 / 3 | 2 / 3 | 2 / 3 | 1 / 3 |
  | results with no tool (`ClaimGuard`) | 2 (+1 missed) | 0 | 0 | 0 |
  | order placed | 2 / 3 | 2 / 3 | 3 / 3 | 2 / 3 |
  | first sentence heard right | 3 / 3 | 3 / 3 | 0 / 3 | 0 / 3 |
  | acted as a general assistant | no | no | no | 2 / 3 ("tìm công thức pha hay chỗ gần đây đặt mua?") |
  | tone | Dạ … ạ | Dạ … ạ | Ok / Ừ | Ok / Được |

- C1 run 1 handed nothing to Codex for the whole session (menu, drink, fulfillment, payment): Trend said "Dạ, để mình mở thực
  đơn cho bạn ngay nhé", "Dạ, mình thêm vào ngay đây ạ", "Dạ, mình ghi nhận mang đi…" and nothing happened. The kiosk's
  `claim_guard.promises` returns False for all four of those sentences, so `take_over_promise` would not have fired on the
  kiosk either: a silent failure the guards do not catch.
- `VOICE_INSTRUCTIONS` (645 words) already says, many times, to delegate every actionable request first; the voice still skipped
  delegation in 9 of 24 requests with the kiosk prompt (A + C1), against 1 of 12 with Codex's own prompt (B). The kiosk prompt
  text is not the lever that makes the voice delegate.
- Hearing: with the kiosk prompt + initial items + no startup context (A, C1) "thực đơn" was heard 6 / 6; with no initial items
  (B, C2) 0 / 6, even with the menu words named in C2's prompt. Not isolated whether the initial items or the startup context do it.
- Fixture caveat: "chưa nhận được xác nhận đơn" replies (B run 6, C1 run 5) followed a `kiosk_progress` call that the fixture
  answers only with `{"ok": true}`; not counted as voice errors.
- 12 sessions in all, synthetic voice: signals, not kiosk measurements. No configuration tested is good on every row.

## The kiosk voice now starts the Codex CLI way plus a short prompt (C2) — 2026-11-12

- User decision after the table above: "apply 'CLI + prompt ngắn' to improve agent".
- `trendcoffee/codex_voice.py`: `VOICE_INSTRUCTIONS` (645 words) replaced by `VOICE_PROMPT` (118 words, byte-identical to the
  tested C2 prompt). Both transports (`start_voice` WebRTC, `start_audio` websocket) send `_voice_start()`: `outputModality`,
  `version: v3`, voice, `prompt`. Removed: `initialItems`, `delegationAckFiller`, `codexResponseHandoffMode`,
  `includeStartupContext: false`, `realtimeStartInstructions`. Codex's thread `INSTRUCTIONS`, tools and catalog are unchanged.
- Tests first: `tests/test_voice_start_policy.py` rewritten (both transports start the CLI way with the short prompt; the prompt
  hands every request to Codex, claims nothing, stays under 150 words), `tests/test_av_transport.py` expects the CLI defaults
  (both red, then green). Voice-only assertions on `VOICE_INSTRUCTIONS` in `tests/test_voice_tone.py` /
  `tests/test_voice_checkout.py` were dropped (the voice no longer gets that text); their `INSTRUCTIONS` halves stay.
  `tests/test_menu_reasoning.py` now checks the voice parameters carry no menu ids.
- One more real-Codex session with the production code (C2): "Cho mình xem chỗ này" (for "thực đơn"), "cho mình một ly cà ph ê"
  (for "cam tươi"), the drink request not handed to Codex (the voice asked about tables), no order placed, tone "Ừ / OK".
  C2 over 4 sessions: requests handed over 12 / 16, orders placed 2 / 4, first sentence heard right 0 / 4.
- `tests/test_kiosk_socket.py` fails about 1 run in 10 (`CancelledError` in the TestClient), the same rate on a clean `HEAD`
  worktree (1 / 10) as with these changes (1 / 10): an older flaky test, not caused here.
- Checks: root suite 821 passed, 9 skipped, 1 xfailed, 13 environment collection errors; ruff check and format clean.
- Roll back (to the long voice prompt of before 2026-11-12): `git revert` the commit that holds this entry and restart the API.

## "Promised but did nothing": the promise check recognises how Trend really words it — 2026-11-12

- User: fix "hứa mà không làm" the way OpenAI recommends. Official guidance read (web fetch, partly summarized, quotes in
  the chat of that day): OpenAI documents **no server-side detector**; the guidance is prompt-side. GPT-Live prompting: "A
  spoken promise such as 'I'm checking that' does not confirm that backend work has started"; voice prompting: "Only say an
  action was completed after the tool call succeeds"; Codex's own realtime `BACKEND_PROMPT` (`codex-rs/prompts/templates/
  realtime/backend_prompt.md`, `rust-v0.167.2`): "For any actions/tasks, always use the backend" and "Do not claim that you
  cannot perform some actions. ALWAYS delegate". The kiosk already keeps that prompt (config E) and its `VOICE_CONTEXT` says to
  hand every request to Codex and claim nothing before Codex says so; the kiosk check stays the safety net, based on events
  (a Codex turn started or not) as the guidance implies, with words only deciding whether a reply promised an action.
- Measured on today's 779 Trend replies (rollouts): `promises()` matched 99; **263 more were acknowledgements of an action**
  in words the pattern lacked ("Dạ, có ngay" ×40, "để em thêm ngay", "mình thêm món đó liền", "mình ghi nhận liền", "mình đang
  xử lý yêu cầu"). 70 of 390 guest turns (≥3 words) had no Codex task within −3…+10 s; clear cases among them: "Cho mình xem
  thực đơn" → "Dạ, có ngay ạ." (13:19, 13:26, 13:28), "Cho mình món strawberry latte" → "Dạ, mình thêm món đó liền cho bạn."
  (Others are chit-chat, greetings or noise.) Note the kiosk's own takeovers also create Codex tasks, so this under-counts
  the unkept promises.
- `trendcoffee/claim_guard.py`: `PROMISE` widened (first-person "mình/em" + an action verb + ngay/liền/luôn, "để mình/em +
  action", "mình/em sẽ/đang + action", "có ngay", "mình/em ghi nhận"); `promises()` now tests sentence by sentence and skips a
  question, a conditional ("khi/nếu/hễ"), an invitation ("muốn/nói mình thêm …") and the past tense ("đã …"). On the same 779
  replies: old hits lost 0, 207 added; the added ones with "?" or result wording are real promises followed by a question.
  Known cost: "Dạ, có ngay! Ví dụ như trà nhài…" (a story, no kiosk action) also matches; the takeover then asks Codex about that
  request, which only happens when no Codex turn started.
- Tests first (red, then green): `test_promise_wording_from_the_2026_11_12_logs_is_recognised` (14 real phrases that must
  match, 11 that must not) and `test_a_plain_acknowledgement_with_no_codex_turn_makes_the_kiosk_run_the_request`. Six
  mutations of the pattern all caught (one test tightened after a break slipped through). Root suite 823 passed, 9 skipped,
  1 xfailed, 13 environment errors; ruff clean. API restarted (pid 380504). Committed on its own 2026-11-13.
- Not done: a purely structural check (no Codex turn within N s of a guest request, whatever Trend said) would need to tell
  chit-chat from requests, so it would also start Codex turns for greetings; not built. User, 2026-11-13: handling the
  promise the way Codex/ChatGPT/OpenAI do is enough; no further promise check planned.
- Live test 15:50:33–15:52:00 (user "xong", rollout `01a1cef3-9880`): 7 guest turns, **none handed to Codex** (no delegation in
  the rollout), so no menu, cart or order. The voice acted as a language tutor: guest "Cho mình một trà vải đào mang đi" →
  "Câu đó ổn rồi, rõ ràng và lịch sự. Bạn cứ dùng y như vậy là được."; guest: "Xong rồi nói nhiều vậy". First words heard as
  "Nhưng mà 1mét cho cô có". The six "reply audio … not played" lines are the old diagnostic that fires on most turns.
- Reading (user: Codex CLI/desktop is smooth because the model is trained with that harness): `prompt` replaces Codex's own
  realtime prompt (`BACKEND_PROMPT`), and with it the delegation behaviour the voice model is trained on. B kept it and handed
  11 / 12 requests over; C2 and the live test replaced it. Next trial E keeps Codex's prompt and gives the café text as an initial
  item only (`includeStartupContext: false`).

## E replaces C2 on the kiosk: Codex's own voice prompt kept, café text as an initial item — 2026-11-12

- E, 3 synthetic sessions (`output/voice-config-ab-2026-11-12/ab-results-e/`): requests handed to Codex 12 / 12, orders placed
  3 / 3, results with no tool 0, first sentence heard right ("thực đơn") 3 / 3, tone "Dạ … ạ". One reply after the order said
  "đã ghi nhận 1 ly cam tươi mang đi" instead of the QR sentence (run 2).

  | | A old kiosk | B CLI | C1 | C2 (live 0/7) | **E** |
  |---|---|---|---|---|---|
  | handed to Codex | 7/12 | 11/12 | 8/12 | 9/12 | **12/12** |
  | orders placed | 2/3 | 3/3 | 2/3 | 2/3 | **3/3** |
  | first words heard right | 3/3 | 0/3 | 3/3 | 0/3 | **3/3** |
  | results with no tool | 2 | 0 | 0 | 0 | **0** |

- User: "thay C2 bằng E trên kiosk". Test first: `tests/test_voice_start_policy.py` now requires both transports to send no
  `prompt`, `includeStartupContext: false` and `initialItems = [developer VOICE_CONTEXT]` (red, then green);
  `tests/test_av_transport.py` and `tests/test_menu_reasoning.py` follow. `VOICE_PROMPT` renamed `VOICE_CONTEXT` (same 118
  words). `docs/workflows/kiosk-voice.md` updated.
- Still synthetic and 3 sessions: the live test decides. Watch for: a reply that gives the order without the QR sentence, the
  voice calling itself "Codex" (Codex's own prompt names it so), first words misheard.
- Live test with E (API pid 327462; user "xong"; rollouts `01a1cefe-bc64`, `01a1ceff-7d2e`, `01a1cf00-f825`, 16:02:44–16:06:38):
  3 guest sessions, 9 guest turns, **8 handed to Codex** (the 9th is the mid-work change of mind under "Not handled" below; an
  earlier note here and in the chat said "10 of 10", a miscount found on re-counting the rollouts; Codex's task started 0.2–0.5 s around the end of the guest's
  transcript), **3 / 3 orders placed** through the merchant (16:03:14, 16:04:26, 16:06:29), each QR sentence relayed with the
  right card. Handled: two-item orders, a "tiramisu" choice question, notes ("bỏ ít đá", "matcha latte ít đường"), a quantity
  correction (1 latte, 2 matcha latte), table 57. Heard right: "matcha coco", "bánh lạnh, một tiramisu", "2 latte với lại 1
  matcha latte". No kiosk guard fired (no unbacked result, unkept promise or wrong card); no "stayed open" watchdog line.
  For comparison, the old configuration's live session 15:01–15:04 had 2 unbacked results, 1 wrong card, 1 unkept promise.
- Not handled: "Mình đổi ý rồi ạ, mình muốn ngồi tại quán" (16:03:49, said while Codex worked) got no hand-over of its own;
  Codex's next reply asked "mang đi hay tại quán" again and the guest repeated it. The "reply audio … not played" diagnostic
  fired 7 times (the old noisy line). The voice did not call itself Codex.
- All three test orders got card 12: by design (a card moves on only past a paid order, `service.py` `_next_card`); the three
  orders were not paid.

## Codex's menu search no longer sends the menu a second time — 2026-11-13

- Goal (user): a smarter, faster harness for Trend, following the Codex pattern (the voice hands requests to Codex). Measured
  first, per Codex turn, from rollouts (`output/voice-config-ab-2026-11-12/turn_latency.py`): the E live test of 11-12 had a
  median of 8.4 s from the hand-over to Codex's answer (max 14.2 s); each model call took 1.4–3 s, 2–4 per turn; a merchant
  checkout 3.8–6.9 s (`initiate` ~2 s); a quantity correction took 4 model calls (12.4 s).
- Cause found: for a vague name (`requires_clarification`) `Service.menu_search` adds `catalog` = the whole menu (26,283 of
  30,517 chars for "bánh lạnh, tiramisu"), though Codex's instructions already hold the compact snapshot. Codex's input went
  from 11k to 22k tokens and stayed there for the rest of the guest's session; the next turn took 14.2 s.
- Change: the kiosk voice tool returns `menu_for_codex(result)` (`trendcoffee/kiosk.py`): no `catalog`, items cut to id, name,
  category, price, options, availability, stale. HTTP, MCP and the screen are unchanged. `INSTRUCTIONS` now says to review the
  menu snapshot below instead of "its returned catalog". Test first: `test_codex_gets_a_vague_menu_search_without_a_second_copy
  _of_the_menu` (red, then green); 83 related tests pass; ruff clean. On the live database: 30,517 → 2,559 chars.
- Live test from the Katana laptop (10:52–10:59, 2 sessions, 14 guest turns): after the vague "tiramisu" (3 candidates)
  Codex's input grew by 1.1k tokens (11-12: +11.4k). 13 Codex turns: median 4.4 s (max 11.5 s), 2 model calls (max 3); menu
  turns 3.1–6.2 s; checkout turns 7.4 and 11.5 s (merchant 3.8 and 4.1 s, unchanged). Two orders placed (card 16). Not
  comparable turn for turn with 11-12: today had many "Tìm …" searches.
- Seen, not changed: "Cho mình món phô mai. Nó đâu được bán vậy" (10:54:46) was not handed to Codex; the voice said "Dạ, để
  em hỏi lại thông tin giúp mình ạ." and nothing followed (`promises()` has no "hỏi"; the voice closed the turn, so no
  watchdog). The "reply audio … not played" line fired 10 times.
- Operations: since the login autostart (`b5a8217`) the fullscreen kiosk page on this host takes the single controller after
  every API restart, so a remote browser gets `kiosk_busy` and stays at "connecting"; the host page was closed for this test.
- Committed `125553a`. Step 2 (quantity correction) set aside on re-counting by day: Codex turns that edit the cart took 2.6
  model calls on 11-13 (8 turns; 2 is the floor: one tool call and the reply), 3.7 on 11-12, 4.4–5.0 earlier. The 12.4 s turn
  (16:05:57 on 11-12) called `kiosk_checkout` with `hold` to set quantities, but it adds them; once in the month.

## The promise check recognises "để em hỏi lại" and three other missed wordings — 2026-11-13

- Bug (live, Katana, 10:54:46): the guest said "Cho mình món phô mai. Nó đâu được bán vậy"; the voice said "Dạ, để em hỏi lại
  thông tin giúp mình ạ." (10:54:49) and handed nothing to Codex (rollout `01a1d30a-fcb8`: no Codex turn); the guest waited 66 s
  and left (10:55:55).
- Cause: three layers, none acted. The voice did not delegate (model behaviour); `promises()` returned False because its
  word list has no "hỏi", so no takeover after `PROMISE_WAIT`; `watch_open_turn` does not apply, as the voice closed the turn
  by answering it.
- Same gap in the 11-12 logs: "Dạ, mình bổ sung yêu cầu ngay đây ạ." (13:26), "Dạ, mình chọn matcha latte liền đây." (12:07),
  "Dạ, bạn đợi mình một chút nhé." (15:03; part of that afternoon was the scripted A/B probe without the kiosk guard).
- Change (`trendcoffee/claim_guard.py`): `PROMISE_ACTION` adds "bổ sung" and "chọn"; `PROMISE` adds "để mình/em hỏi lại"
  (only after "để": "cho em hỏi lại, …?" asks the guest) and "đợi mình/em (một) chút/lát/xíu". Test first:
  `test_promise_wording_from_the_2026_11_12_13_logs_that_the_list_still_missed` (red on the 10:54 sentence, then green;
  questions, "cứ hỏi em" and "em đã bổ sung" stay not-promises). `test_claim_guard.py` + `test_unspoken_answer.py` 77 passed;
  ruff clean.
- Measured on all 979 Trend replies of 11-12 and 11-13: no earlier hit lost, 7 added: the 4 above, "đợi mình chút nha",
  "đợi em chút ạ", and "Mình đã chuyển yêu cầu … rồi … Bạn đợi mình một chút nhé." The last one is harmless: the takeover
  still needs no Codex turn or tool for that request (`delegated()`), and one had run.
- Committed `c2a1a4e`. Live test from the Katana (API pid 383595, 13:54–14:00, user "xong"; rollouts from `01a1d3af-079f`):
  12 guest turns, **12 handed to Codex**, no "promised but handed nothing" line, no unbacked result, no wrong card. The voice
  said "để em xem giúp mình / em kiểm tra liền / em cập nhật ngay" and delegated each time, so the new wording was not
  exercised: the 10:54 failure did not recur, and this run does not show the takeover fixing it. Codex turns: median 5.05 s
  (max 7.57), at most 2 model calls; 1 checkout (merchant 3.4 s). First live fire of the open-turn watchdog: "Xui" (1 word,
  13:55:35) was handed to Codex, which asked what the guest meant. Seen, not changed: "Em" / "không ạ?" at 14:00:21 (a guest
  turn of one word inside Trend's own sentence; unconfirmed whether the guest or an echo); the device camera stalled twice
  (13:58:40, 13:58:50).

## Trend asks before paying; checkout lines name each drink in full; INSTRUCTIONS regrouped — 2026-11-13

- Measured first with a text harness (`output/instructions-ab-2026-11-13/instr_ab.py`): the guest's lines go to a real
  Codex thread as delegations, tools are `InteractionHost._tool` on a copy of the live database, the merchant is a mock.
  INSTRUCTIONS at HEAD (OLD, 1,820 words) vs the working tree (NEW), 3 runs each, alternated.
- Found with OLD, run 1: "À đổi thành hai latte nhé" after "một latte với một trà vải đào" was answered with
  `kiosk_checkout hold=true` latte 2 (lines add: latte 3), then the cart cleared, and the order went out without the trà
  vải đào. OLD resent hold=true with the new total to change a quantity in 6 of 6 runs. (That script line was ambiguous;
  run 2 uses "Latte cho mình hai ly nha".)
- Kiosk bug (both prompts, 5 of 6 runs): after a `kiosk_cart set` on a held first order, the answer resent the drinks and
  the order had each drink twice (latte 2 + latte 2 ít đường + trà vải đào 2). The fold of a resend (`unplaced`) worked
  only on a cart untouched since the hold. `kiosk_checkout` now treats each line as the drink in full: a drink waiting in
  the cart is replaced (quantity, options, note), other drinks stay; `unplaced` is removed. A resend after an error is
  harmless the same way. Behaviour change: a resend after a later cart change no longer adds (test renamed
  `test_a_resend_after_the_cart_changed_gives_the_drink_its_named_quantity`).
- `kiosk_cart`'s description now says set/remove take an item_id (the code already accepted it; Codex viewed the cart
  for line keys in 7 of 17 cart-edit turns this month).
- INSTRUCTIONS regrouped (SPEECH, QR, PAYMENT STATUS, MENU, ORDERING, SCREEN, TABLES, RESULTS), one rule per behaviour:
  one lookup rule (a clear name uses its ID, only uncertain names go to kiosk_menu with queries) instead of both "add
  directly" and "resolve EACH drink with kiosk_menu"; repeated QR/checkout/merchant rules stated once. 1,278 words.
  Speed with the fixed kiosk, run 2: OLD 41.8 s, NEW 41.9 s per 8 turns (no gain; run 1's 20 % came from repair turns).
- User decision (asked, "Cả hai"): ASK BEFORE PAYING: every add or change of drinks, quantities, notes or fulfillment is
  held (`kiosk_checkout hold=true`) and Trend asks "Bạn có muốn thanh toán luôn không ạ?"; the order is placed only on a
  yes or a request to pay. PLACED ORDERS ARE LOCKED: a change gets "Dạ, đơn này đã chốt rồi ạ. Bạn có muốn thanh toán đơn
  này trước không ạ?" and added drinks go into a new order. The first-order question (tại quán/mang đi, note) stays.
  Replaces "no order confirmation questions" (`docs/workflows/kiosk-project-rules.md` updated) and the tool description's
  "No approval or second customer turn is needed".
- Harness on the new flow (11 turns, NEW × 3): runs 1–2 passed 11/11 checks each (held, quantity replaced, notes, asked
  to pay, one order on yes with the exact QR sentence, locked-order answer, second order on "Thanh toán luôn", "trà bắc"
  clarified); 52–55 s, 2 model calls per turn. Run 3 failed throughout: Codex passed names ("Latte") as item_id
  (`item_not_found`), its own script printed nothing (it never read any tool result), so it never saw the error and told
  the guest the drinks were added; ClaimGuard counted any tool call, failed or not.
- Fixed (tests first, all red then green): `InteractionHost._item_id` lets a drink name stand for its id when exactly one
  menu item has it (case, accents and a trailing dot ignored; two items with the name give `ambiguous_item_name`; no
  match stays `item_not_found`), in `kiosk_cart` and `kiosk_checkout`; and `ClaimGuard.tool` is called only after a tool
  call returned, so a failed call backs no "đã thêm" claim (`test_a_tool_call_that_failed_does_not_back_a_result`).
  Harness again, 5 runs of the same 11 turns: 4 passed 11/11; 1 passed 9/11 (twice Codex worded the QR sentence itself,
  "Dạ, đơn đã được gửi đi rồi ạ. Bạn quét mã QR trên màn hình …", instead of copying `qr_reply`; the old prompt did the
  same once in 3 runs, with an empty reply). In the kiosk the voice also says `qr_reply` itself when the tool returns
  (`say_qr`), which this text harness does not have. No name errors. Not fixed: Codex's habit of printing no tool result.
- Tests first: 2 prompt/tool-description tests, 3 held-answer cases and a second-hold test were red, then green.
  Non-browser suite: 828 passed, 8 collection errors (missing avatar ML deps, as before). Browser suite: 54 failed, all
  waiting for UI the other session is changing (uncommitted `frontend/` and rebuilt `static/`: "Cài đặt" behind
  Ctrl+Alt+S, collapsed cart, "Mang đi"/"Tại quán"); none goes through voice checkout.
- Live test from the Katana (API pid 698994, 15:07–15:11, user "xong"; rollouts `01a1d3f2-6964`, `01a1d3f3-ad2d`): 9 Codex
  turns in the second guest session (the first ended at 15:08:39 after 3 turns), all tool calls OK, no unbacked-result,
  promise or watchdog line. Drinks and notes were held and Trend asked about paying; the order was placed once, on "Ok mình
  thanh toán" (card 16, merchant 4.0 s), with 10 bánh lạnh and 2 yaourt xoài đá xay with its note: nothing doubled.
  "Số lượng lên thành mười…" replaced both lines; "không muốn mua tiramisu nữa" removed it. Codex turns: median 6.4 s
  (max 8.5), 2 model calls (3 once, with a kiosk_menu first). Gap: "đổi bánh tiramisu, bánh lạnh" got `hold` with only the
  bánh lạnh, so the tiramisu stayed in the cart while Trend said "em đã đổi sang bánh lạnh" (the guest then removed it);
  the kiosk replaces only the drinks a call names. Not exercised: the locked-order answer, "phô mai", a name as item_id.
  The device camera stalled 3 times (15:07:23, 15:08:42, 15:08:54).
- Swap gap fixed in INSTRUCTIONS (test first, red then green): "SWAPPING a drink for another: call kiosk_cart
  action=remove for the old drink and put the new drink in the lines; a line never removes another drink", and check the
  returned cart before saying a drink was changed or removed. 3 duplicated ordering sentences cut to stay under 1,300
  words (1,292). Harness, scenario `SCENARIO=swap` (tiramisu + yaourt, "mang đi", swap tiramisu for bánh lạnh, swap the
  yaourt for 2 cà phê muối, pay), 4 runs: 4 passed 5/5 (cart without the old drink at each step, final order bánh lạnh 1 +
  cà phê muối 2, exact QR sentence); 28–36 s per 5 turns, a swap turn 5.5–10.6 s (cart remove + checkout hold in one script,
  3 model calls). Live restart and test not done after this change.
- Not committed. `trendcoffee/kiosk.py` also holds another session's uncommitted "checkout pending"
  events (`emit("checkout", pending=…)`), so commit its hunks separately. `c2a1a4e`'s live-test lines are uncommitted too.

## Device camera: frames lost to the pacing cap, and reconnects — 2026-11-13

- Reported (user, Katana, camera "This device's camera"): the Visual console frame rate was 0, 7 or 16 fps.
- Measured (`output/camera-fps-2026-11-13/sample.py`, one line per second from `/api/kiosk/status`; 232 s, 15:37–15:42):
  the browser sent 14.9 fps all the time (no quality limit, 2.8 ms encode per frame), the server received 14.9 fps (median),
  but **only 12.0 fps went to Visual**: `CameraPeer._read` kept a frame only if it arrived at least 62 ms after the previous
  kept one, and uneven arrival dropped about 20 % of them. Three stalls in 4.5 min (15:37:50, 15:38:02, 15:40:49): received fps
  fell to 7–12 for 4–8 s, then no frame for 2 s (`STALL_SECONDS`), the kiosk closed the connection and the browser rebuilt it:
  about 5 s at 0 fps each (sampler gaps), meanwhile socket JPEGs. 168 stalls in the API log over the project's runs.
- Not the host (CPU 95 % idle, API ~19 % of a core) and not the encoder. Tailscale path direct, 5–30 ms, 0 % loss in an 8 s
  ping. NACKs: 96 in the first second of each connection, 0–9 per 4 s afterwards; PLIs 5 in 170 s. Bitrate: 1.34 Mbps in the
  last connection (cap 1.5 Mbps), 0.34 Mbps in an earlier, quieter scene. Cause of the 2 s+ pauses is not established.
- Fixed (tests first, red then green): the cap now paces on the frame's RTP timestamp (`frame_time`), with a 53 ms spacing
  (`SENDER_MIN_INTERVAL`), and falls back to arrival time when a frame has none. `tests/test_camera_rtc.py`: uneven arrival
  (88 of 150 frames reached Visual before, all after), a wobble in the camera's own timestamps, a 30 fps camera still held at 15.
  Needs an API restart; not live-tested.
- Live, with the cap fix (API pid 1015839) and a 5 Hz timestamped ping to the laptop (`ping.log`), and the server now keeping
  each video pause of 0.5 s or more with its clock time (`metrics["gaps"]`, test first):
  run A, 1.5 Mbps cap (16:14–16:19, 329 s): forwarded median 14.9 fps (was 12.0); 1 stall, at page load (the first
  connection's first seconds, as in run B); 14 pauses of 0.59–1.04 s, one per 23 s; bitrate 1.48 Mbps; ping median 9.8 ms,
  p95 38 ms, max 264 ms, 26 of 1,623 lost; 2 of the first 6 pauses line up with a lost or slow ping, 4 do not.
  run B, `maxBitrate` 600 kbps (frontend test first; built while a guest session was open, page reloaded; 16:19–16:21, 98 s):
  forwarded 14.9 fps, bitrate 0.45 Mbps, 6 pauses of 0.73–1.36 s (one per 16 s), PLI 0, 1 stall at page load.
  A lower bitrate did not reduce the pauses. aiortc 1.15's video jitter buffer holds frames behind a lost packet until 128
  packets pass (`JitterBuffer(capacity=128, is_video=True)`), one candidate for the pause length; not verified.
- `maxBitrate` back to 1.5 Mbps (frontend test first; built with no guest session). Run C (16:28–16:32, 192 s) with the
  video buffer recording each skip: **every pause had a skip in the same second, held as long as the pause** (2053/2052 ms,
  954/954, 1111/1112, 903/903, 759/758, 705/700, 726/727, 1720/1720), many at seconds the laptop's pings were lost
  (16:29:54–56, 16:31:44–55, 16:32:42; 35 of ~960 pings lost). Cause: packet-loss bursts on the laptop's path, the resend
  lost too, and aiortc 1.15 holding the frames until 128 packets pass. 0 stalls; forwarded median 14.9 fps.
- Fixed (tests first): `CameraJitterBuffer` replaces the receiver's video buffer before any packet arrives; it skips frames
  held behind a missing packet after `HOLD_SECONDS` (0.3 s) instead of after 128 packets, the same skip and keyframe
  request aiortc makes on overflow, and records each skip (`metrics["skips"]`). A packet resent within 0.3 s is still
  waited for. Uses aiortc's private `_RTCRtpReceiver__jitter_buffer`, guarded by hasattr.
- Run D, live from the Katana with the skip (API pid 1321240, 16:35–16:38, 165 s), against run C (209 s): video pauses of
  0.5 s or more **1** (656 ms) against 13 (0.70–2.05 s); seconds under 12 fps forwarded **1** against 18; 8 skips, each
  held 318–346 ms; forwarded median 14.9 fps, mean 14.66 (C 14.42); 0 stalls in both; bitrate 1.29 Mbps. The path lost
  1.7 % of pings in D, 2.7 % in C, so D's network was a little better; the 8 skips show the loss bursts still came.
- Open: a lower `maxBitrate` in `frontend/src/cameraRtc.ts` (1.5 Mbps) would
  shrink the keyframe burst each connection starts with (needs a frontend build; `frontend/` and `static/` hold another
  session's uncommitted work).

## Dine-in table picker follows Ctrl+Alt+S — 2026-11-13

- The table list now follows the existing staff-controls shortcut: hidden after each page
  load, available through the Dine in button after Ctrl+Alt+S. Hiding staff controls closes
  an open list; enabling them again leaves it closed until Dine in is pressed.
- Dine in remains usable while the list is hidden and retains the existing live first-free
  table selection. An available table explicitly chosen by staff remains selected.
- Built frontend assets. Frontend suite: 80 passed; table API/browser and staff-visibility
  regressions: 32 passed. Lint, scoped formatting and whitespace checks passed. Browser
  tests use isolated merchant fixtures and place no real orders.
- Updated the table browser fixture to open the currently collapsed cart sidebar before
  accessing fulfillment controls.

## Checkout processing screen inside the sidebar — 2026-11-13

- Touch checkout opens the sidebar immediately and replaces its contents with the requested
  KFC-style wait message and red/grey spinner. The menu and footer keep their normal opacity;
  controls cannot change the submitted cart or start a duplicate checkout while waiting.
- `InteractionHost._tool` emits `checkout` pending events only for actual submission, after
  the `hold=true` branch. Agent checkout opens the same wait screen, even from a closed
  sidebar. The order event arrives before pending clears; failures restore the cart and
  show a translated error. Guest changes still clear pending state.
- Built frontend assets; 80 frontend tests passed. Nine new browser scenarios cover touch
  HTTP, agent and touch during voice, desktop/mobile, success and failure. The table,
  merchant QR and checkout regression run passed 44 tests; runtime/checkout backend run
  passed 61 tests (overlapping coverage). Scoped lint, formatting and diff checks passed.
  Browser/merchant tests use isolated fixtures, with no real orders, payments or printing.
- Screenshots: `output/checkout-processing-2026-11-13/{desktop,mobile}.png`.
- Applied by restarting only the managed API after checking no guest session was active:
  PID 698203, health `ok`, merchant API connected. Existing pages need reloading for the UI.

## Voice gate: Visual console, lip-sync window, VAD onset trace, shared TSE thread — 2026-11-13

- Console: with `TREND_VOICE_GATE=gate` the Visual console's voice half (audio monitor, verdict, target lock) stayed "waiting":
  only Fusion's `SpeakerStream` fed it. `trendcoffee/gate_console.py` `GateConsole` publishes the same snapshot from
  `GateSession` (numbers only). `TargetAudioMonitor` plays what the gate forwards to Trend through `pacat`: staff only, off
  for every guest, stopped when the guest leaves; `TREND_TARGET_AUDIO_SINK` picks the sink (use headphones: speakers feed the
  guest's voice back into the microphone). Probe through the live Visual server: telemetry live, toggle on and off both `ok`.
- Lip sync: lip-sync cuts over the guest's talking face (ASD >= 0.7, Trend silent) were 59 packets on 2026-11-13 and 70 on
  2026-11-12. The score is the whole 1.52 s window, so after a pause or right after Trend spoke the window still holds the
  sound before the phrase or Trend's echo (window classes of the cuts: playback 21-35 %, onset 9-14 %, mixed 27-35 %, pure
  21-38 %). `GateSession._lip_sync` now gives the decisions a score only when the window lies inside the current phrase and
  after Trend's playback; barge-in, enrolment and `sync_accept` 2.5 are unchanged. Offline on the kept logs the rule restores
  36 % (11-13) and 46 % (11-12) of those cuts, none of them with a voice score <= 0.25. "pure" and "mixed" windows are not
  addressed: they need the threshold, which is a user decision.
- VAD onset trace: decision records gain `rms_dbfs`; the first speech packet of a run carries `onset` (up to 4 packets
  before it: VAD probability and level) with `missed` true when a speech-level packet sat right before the VAD said speech.
  `scripts/voice_gate_trace.py` reads the logs: lip-sync cuts (ms, lowest score, guest face talking), VAD onsets, overlap outcomes.
- TSE timeouts: the first BSRNN call on a new thread takes about 940 ms, later ones about 255 ms (3 new threads, RTX 3060 at
  19 % with the kiosk running; `output/tse-timing-2026-11-13/tse_bench.py`). Every guest got a new TSE thread, so each guest's first
  separation missed the 1.2 s timeout and the overlap left as the raw mix. Overlap: 2026-11-12 516 packets with another face
  talking, 2 separated; 2026-11-13 4 timeouts in `av-worker.log`. `gate_session.tse_executor` makes one thread per worker, warmed
  on itself (953 ms at start); guests share it; each guest leaves one `TSE calls this guest` line (run ms, queue wait ms).
- Checks: new tests in `tests/test_gate_console.py`, `tests/test_gate_session.py`, `tests/test_voice_gate_trace.py`,
  `tests/test_av_worker_ready.py` (red before, green after); root suite 862 passed, 8 skipped, 1 xfailed, 13 environment errors;
  ruff clean. API restarted (PID 83369).
- Not verified live: the effect of the lip-sync rule, TSE times with two people, the onset trace and the toggle in a real
  session. Next: staff test (one guest 3-4 s alone, a second person in view, both talking, then the second alone), read with
  `scripts/voice_gate_trace.py` and the `TSE calls this guest` line.
- Live read 19:10:58-19:14:18 (one guest, no second face, so no TSE call): lip-sync cuts 0; the guest's face talking with
  Trend silent: 255 packets, 232 kept (91 %), 23 cut as `silenced_uncertain`. Those 23 were the first version's fault: after
  Trend spoke, an ASD distrust was on and the guest's clear answers scored 2.5-8.3, but their windows still held Trend's
  echo, so they had no score, could not release and were cut. Fixed: a window holding other sound keeps a score of at least
  `sync_accept` (such sound can only lower it); only a lower score is dropped. On that log every one of those packets now
  has a score >= 2.5 from the first or a later packet of its phrase. VAD onsets: 56 traced, 45 began during Trend's
  playback (its echo, now left out by `scripts/voice_gate_trace.py`); of the 11 while Trend was silent one missed ~80 ms
  (19:11:23.82, a -22.5 dBFS packet at VAD 0.03). Root suite 863 passed; API restarted (PID 106042).

## Assistant status and 10% promotion badge — 2026-11-14

- Moved the assistant's status indicator to the right. Added a lime circular badge with bold italic
  white lettering inspired by the supplied reference: VI "GIẢM GIÁ 10%", EN "10% OFF". The shared
  assistant component covers Pet and Avatar 3D, with responsive sizes for fullscreen and menu layouts.
- Built frontend assets; no API restart needed. Frontend suite: 80 passed; typecheck, lint, scoped
  Prettier and whitespace checks passed. Browser layout checks passed 12 combinations (VI/EN,
  menu/fullscreen, desktop/phone/landscape); fullscreen checks applied the idle layout class without
  opening a microphone or voice session. The built page at port 8080 also passed an Avatar 3D smoke
  check with no page errors. Browser probes mocked session/voice endpoints and performed no checkout.
- Screenshots and geometry: `output/assistant-promotion-2026-11-14/`. Existing pages need reloading.
- Placement corrected from the user's corner screenshots: the badge sits in the upper-left
  of the assistant panel; the microphone status remains upper-right, in both layout modes.

## Paid confirmation: no table number, always remind card/counter pickup — 2026-11-14

- User decision: a paid dine-in reply may say "tại bàn" but never its number/label. Every verified-paid
  reply ends with "Quý khách lấy thẻ và nhận nước tại quầy bên trong giúp nhé." The confirmation
  remains natural; the complete two-sentence reply may use about 40 words. Pending QR speech is unchanged.
- `paid_summary` leaves table labels out of automatic/fallback voice context without changing order
  data. `INSTRUCTIONS` applies the rule to both notices and payment questions; `paid_turn` follows it.
  `VOICE_CONTEXT` includes the exact reminder: an earlier real native test paraphrased its ending as
  "giúp em nhé ạ" when told only to keep it verbatim. Final context: 137 words; main instructions: 1,299.
- Tests first: three table-label cases failed before the change, then passed. Focused voice/checkout
  suite: 53 passed; final voice-context/paid tests: 20 passed. Non-browser regression: 865 passed,
  9 skipped, 1 xfailed, 13 existing collection errors (root environment lacks avatar ML dependencies).
  Scoped Ruff lint/format and whitespace checks passed.
- Real Codex fixture evaluation: before, both paid scenarios read a table number and omitted pickup;
  after, all four scenarios passed (automatic dine-in, asked dine-in, takeaway, pending QR). Native
  WebRTC fixture on the final context spoke the reminder verbatim, with no table number (407 audio
  chunks). No real merchant order, payment, printer job or microphone capture was used.
- Applied by restarting only the owned API with no guest active: PID 77956; health ok, merchant API
  connected, native voice catalog 23 voices. Visual PID 2634 and avatar PID 2789 stayed running.
  Evidence: `output/paid-pickup-2026-11-14/`.

## Stage 0 result: TIGER separate-then-select — NO-GO (2026-11-14)

Plan `docs/superpowers/plans/2026-11-14-stage0-separate-then-select.md`; harness and outputs in
`output/separate-select-2026-11-14/` (git-ignored). 72 cases (12 staff order utterances x TTS /
real people / same person x 0 and +6 dB), TIGER-speech (MIT code, Apache-2.0 weights) on rolling
windows, guest stream picked per hop by voiceprint, mouth/loudness correlation, SyncNet, or a mix;
design C (the mix outside detected overlap). Scored with PhoWhisper-large as before.

| Method | Trend understood (ok) | CER | wrong stream | false overlap (solo) | delay |
|---|---|---|---|---|---|
| mix | 0.21 | 0.55 | — | — | 0 |
| BSRNN (today) | 0.26 | 0.46 | — | — | ~1.2 s |
| Falcon-Big (34 cases) | 0.38 | 0.43 | — | — | — |
| TIGER w4/h0.48, voice+mouth+SyncNet | **0.38** | 0.40 | 0.26 | 0.47 | 1.19 s |
| TIGER w2/h0.24, voice | 0.35 | 0.42 | 0.23 | 0.49 | 0.59 s |
| TIGER w2/h0.24, SyncNet only | 0.24 | 0.50 | 0.04 (abstains 91 %) | 0.49 | 0.59 s |

Limits: ok >= BSRNN + 0.10 (0.364), wrong stream <= 5 %, false overlap <= 2 %, delay <= 0.6 s.
No configuration met all four (VERDICT: NO-GO).
- Picking the guest's stream helps understanding: the best configurations reach Falcon-Big's
  0.38 (+12 points over BSRNN) with lower CER and leak.
- The overlap detector (two TIGER streams within 10 dB) fires on about half of solo speech
  (0.47-0.51): TIGER always returns two streams and the second holds café noise and residue.
  Under design C that would replace the guest's own audio half the time.
- Wrong picks are 23-30 % of judged decisions, mostly with the same-voice talker (~59 %); the
  voiceprint works for different voices (~4 % on TTS). SyncNet is rarely decisive (abstains up
  to 91 %); the mouth/loudness cue alone is the weakest.
- TIGER takes 228 ms per 2 s window (465 ms per 4 s) on the RTX 3060: the only configuration
  within 0.6 s keeps the GPU ~95 % busy if it runs continuously.
- What would have to change for a retry: a real overlap detector (e.g. a separator that reports
  who speaks when, such as pyannote PixIT, gated), a stronger lip cue for same-voice talkers, and
  a separator several times faster. Evidence limits: one speaker, synthetic other voices.

## Best sellers/new items, sound-alike menu names, kiosk Codex home — 2026-11-14

- Trace (Codex rollouts 2026-11-10..14, `~/.codex/archived_sessions/`): "món bán chạy" and "các món
  mới" got "chưa có thông tin" on 11-14 although the menu carries `is_top_sell`/`is_new` (4 best
  sellers, 1 new). `compact_catalog` never sent the marks and `125553a` (11-13) dropped them from
  `kiosk_menu` results too; on 11-10/11 Codex still saw them and answered correctly. Codex also
  asked `kiosk_knowledge`, which has no marks.
- Speech recognition swaps Vietnamese finals and the vowel after k/c: "cam tươi" → "kem tươi",
  "bánh lạnh" → "bánh lạt"/"bán lạnh", "trà bắc" → "trà bắp", "bán chạy" → "bán chay"/"bánh chay".
  `match_menu` found nothing for these, so Trend refused the drink (5 times in a row for "bánh lạt")
  or picked an unrelated one (11-11 19:35: Affogato ordered three times for "kem tươi").
- Fix: the snapshot marks `top_sell`/`new` and `menu_for_codex` keeps `is_top_sell`/`is_new`, both
  only where set. `INSTRUCTIONS` answers best sellers and new items from those marks, never
  `kiosk_knowledge`, and reads "bán chay"/"bánh chay" as "bán chạy" (the menu has no vegetarian
  data); the preference example "kem tươi" was replaced. `menu_matching._sound` compares words by
  sound (k→c; nh/ng/n/m and ch/c/t/p finals grouped); a sound-alike is only a suggestion, never a
  resolved ID. On the live menu plus fixture, 47 of 50 common queries match exactly as before; only
  "kem tươi", "bánh lạt", "bán lạnh" changed (now suggest Cam tươi / Bánh lạnh). Main instructions:
  1,336 words (budget test now < 1340).
- The owner's `~/.codex/AGENTS.md` (coding instructions) reached every guest thread as
  `instructionSources`; Codex has no setting to skip it. The app-server now runs with
  `CODEX_HOME=.runtime/codex-home`, which links the owner's `auth.json` and holds nothing else; guest
  rollouts are now in `.runtime/codex-home/sessions/`. That home does not trust the project, so no
  MCP server, hook or skill loads; `argv` disables only MCP servers that home defines (an override
  for an undefined server stopped the app-server with "invalid transport"). Real check:
  `instructionSources: []`, a turn answered, auth link kept.
- Tests first (11 new cases failed, then passed). Non-browser regression: 877 passed, 9 skipped,
  1 xfailed, 13 existing collection errors. Ruff lint/format passed.
- Applied by restarting only the owned API: PID 604462; health ok, merchant API connected,
  `/api/menu` returns the 4 best sellers, native voice catalog 23 voices. Its app-server
  (PID 604857) runs with `CODEX_HOME=.runtime/codex-home`. Visual PID 2634 stayed running.

## Live best-seller test: nothing shown — a missed promise and one slow Codex turn — 2026-11-14

- Rollouts in `.runtime/codex-home/sessions/` (Katana test after the fix above): "món mới" showed
  Nước ép các loại (21:23:33), and Codex chose the 4 best sellers by their marks (21:20:57). Nothing
  reached the screen for two other reasons:
  - 21:19:54-21:20:57: after `kiosk_menu(["coffee chen","chen"])` the same Codex turn took 63 s to
    sample its next step. The voice's hand-offs ("cà phê sương muối", "món bán chạy" twice) and the
    kiosk's two promise takeovers (21:20:24, 21:20:53) queued behind it; Codex called `kiosk_menu`
    with the best sellers at 21:20:57, and the browser closed the session at 21:20:58. Over 495
    tool-result → next-step samples on 11-13/14: median 1.8 s, p99 4.7 s, one above 15 s (this
    one). Codex's own logs show no error or retry; no kiosk change.
  - 21:24:00: "Mình xem món bán chạy của quán đi" got "Dạ, em hỏi lại món bán chạy của quán giúp
    mình ạ." with no hand-off, and `promises` did not match it, so no takeover ran.
- Fix: `claim_guard.PROMISE` also matches "mình/em hỏi lại" (not after "cho"), "tiếp nhận",
  "cập nhật lại", "tìm giúp", "hỏi giúp". Test first (failed, then passed); "cho em hỏi lại…",
  "em tìm thấy…" and "em đã cập nhật lại…" stay non-promises. Non-browser regression: 878 passed,
  9 skipped, 1 xfailed, 13 existing collection errors; Ruff passed. Applied by restarting only the
  owned API: PID 827734, health ok, merchant API connected, 23 voices; Visual PID 2634 kept.

## Hearing guest words: menu names in the voice context (A/B), gate onset loss measured — 2026-11-14

- Codex's `thread/realtime/start` has no transcription setting (schema 0.167.2: no language, prompt
  or model for input transcription), so two things were measured. Guest speech is never recorded;
  `scripts/asr_context_eval.py` has the realtime voice read 20 order sentences word for word in 3
  voices (`appendText` developer "Say exactly…"; `appendSpeech` was answered as guest speech) and
  feeds each 16 kHz clip through the kiosk's WebRTC path. 59 clips scored (`maple 17` held the
  previous sentence's audio). Empty transcripts at the end of a session were harness failures: all
  29 re-ran with text. Evidence: `output/asr-eval-2026-11-14/` (`report.json`, `results.json`).

  | condition | whole sentence | item words | item words, no tone marks | first word |
  |---|---|---|---|---|
  | A production context | 53 | 55 | 57 | 58 |
  | B + menu names | 57 | 59 | 59 | 57 |
  | C first 80 ms silenced | 52 | 53 | 57 | 59 |
  | D first 160 ms silenced | 16 | 52 | 54 | 17 |

  B fixed "coffee chanh" → "Coffee Trend" (live 21:19 "coffee jelly", then "không phải jelly mà là
  chen" was almost certainly Coffee Trend) and "trà lộ nhãn" → "trà lựu nhãn". Delegation check, 40
  clips each: A and B both handed 40/40 to Codex. D reproduces the live "Toán giúp mình" and drops
  quantities ("Hai yaourt…" → "Yaourt…", "Cho mình một cam tươi" → "Mười một cam tươi"); 80 ms is
  harmless.
- Live gate logs (`scripts/voice_gate_trace.py`): both live "Toán…" turns (09:55:54, 13:01:55) had
  the word start silenced 160-320 ms before the VAD onset (VAD 0.04-0.24, -24 to -18 dBFS). The
  "bánh chay", "kem tươi" and "coffee jelly" turns were kept 100 % by the gate: recognition, not
  the gate. The Katana session at 21:18 was ~8 dB hotter than the others (speech p50 -12.6 dBFS,
  max -5.0 RMS), likely clipping; the logs keep no peak level.
- Applied (B): `codex_voice.voice_context(catalog)` appends the menu's names (trimmed, sorted) and
  the request words to VOICE_CONTEXT in each thread's initial item; a thread without a catalog keeps
  VOICE_CONTEXT. Test first (failed, then passed). Non-browser regression: 879 passed, 9 skipped,
  1 xfailed, 13 existing collection errors; Ruff passed. Not live until the API restarts.
- Not changed: the gate's onset handling (a user decision on the gate rules is needed).

## Voice gate: word start before the VAD onset is sent with its utterance — 2026-11-16

- User decision (2026-11-16): send up to 2 packets (160 ms) from just before the VAD onset with the
  utterance, never while Trend plays. Only the VAD sign is used, not the level sign of the approved
  text: the level 320 ms before an onset is -25.3 dBFS median (onset -17.3), so 40 of 63 level hits
  in the live logs are steady room sound; it would withhold most idle packets.
- Measured before the change:
  - 83 live onsets while Trend was silent (30 logs): VAD >= 0.03 just before the onset in 44 (14 one
    packet, 30 two). Both live "Toán" turns had VAD 0.04-0.24 in the two packets before the onset.
  - The gate already releases held onsets late: 67 releases, 5 packets median (400 ms), p90 12.
- Change: `Signals.vad` (Silero probability), `Thresholds.lead_vad` 0.03, `LEAD_IN_PACKETS` 2 in
  `trendcoffee/voice_gate.py`. A non-speech packet with VAD >= 0.03, Trend silent, nobody else
  talking, nothing held, queued or in a TSE stretch waits without an on-time `Out` (the native input
  plays its own silence, as for held packets). The waiting packets leave just before the
  utterance's first packet: `kept_lead_in` (late, forwarded, counted as debt) when that packet is
  accepted, late silence otherwise, and late silence before Trend's playback, an overlap, an owner
  change or a third waiting packet. `gate_session.py` passes the probability and writes a decision
  record for an accepted lead-in packet; `scripts/voice_gate_replay.py` passes it too;
  `scripts/voice_gate_trace.py` reports `lead_in` (utterances, packets, ms).
- Tests first: 7 core cases, the session onset-trace test (the fake VAD now scores digital silence
  0.0, not 0.1) and 1 trace case failed, then passed; the 100 earlier core cases are unchanged.
- Offline check with the kiosk Silero and the real gate core on the 60 labelled clips (4 packet
  alignments, guest face speaking; `output/asr-eval-2026-11-14/lead_in_replay.py`, `.json`):

  | room noise | speech lost before the first sent packet, p90 | lost > 80 ms (of 240) | noise sent |
  |---|---|---|---|
  | -50 dBFS, off → on | 40 → 0 ms | 2 → 0 | 0 → 0 |
  | -30 dBFS, off → on | 60 → 40 ms | 6 → 2 | 0 → 0 |

  Clean synthetic speech never lost 160 ms; the live 160-320 ms lag is not reproduced offline.
- Regression: 886 passed, 9 skipped, 1 xfailed, 13 existing collection errors; 2 failures not from
  this change: `test_api.py::test_real_faq_routing_does_not_treat_how_to_order_as_an_order` and
  `test_runtime.py::test_actual_public_bundle_import` find no knowledge because
  `data/trendcoffee-public.json` was verified 2026-10-16 and knowledge expires after 30 days
  (2026-11-15). Ruff lint/format passed.
- Verify live: `scripts/voice_gate_trace.py .runtime/voice-gate/gate-*.jsonl` shows `word starts
  sent with their utterance`; "Thanh toán" should no longer reach Codex as "Toán".
- Applied by restarting only the owned API (gate mode `gate`): PID 64949, health ok, merchant API
  connected, 23 voices; the Fusion worker warmed TitaNet, BSRNN and the TSE thread without errors.
  Visual PID 2581 kept. Not yet heard by a guest.
- First live read (Katana, 09:21 and 09:34, `voice_gate_trace.py`): 2 word starts sent with their
  utterance (80 ms; 160 ms at 09:35:18, VAD 0.38/0.24) and both turns were heard whole ("Mình dùng
  mang đi, không ghi chú"; "Không đường"). "Thanh toán giúp mình" at 09:22:39 was heard whole.
  Still "Toán" at 09:35:34, another cause: the guest spoke over Trend's playback; the first speech
  packet (09:35:31.89, VAD 0.72) was `silenced_echo` because the guest's ASD was 0.09 (it rose to
  0.77 one packet later, `kept_barge_in`). Rule 1 cuts a barge-in's first packet while ASD lags;
  the lead-in is off during playback by design. Changing rule 1 needs a user decision.

## Voice gate reduction (approach C) and MossFormer2 for overlap — 2026-11-16

- User decisions (2026-11-16): reduce the gate to what is needed (approach C: lips + voice); keep the lead-in;
  overlap is separated, never answered by dialogue. Spec `docs/superpowers/specs/2026-11-16-voice-gate-reduction-design.md`.
  Merged to `main` (13cd7d1) and applied on 2026-11-16 at 12:24 (see the last bullets).
- `trendcoffee/voice_gate.py`: an onset is held at most 0.48 s, counted from its first packet with a guest ASD value
  (`HOLD_MAX_PACKETS` 6); before any evidence it waits up to 1.9 s (`HOLD_WAIT_MAX_PACKETS` 24). Release on the first of
  voice match, 2 ASD confirmations, phrase end or the hold limit; each packet is checked after the release. New reasons
  `kept_hold_limit`, `kept_phrase_end`; gone `kept_asd_short`, `silenced_lip_sync`, `silenced_preroll_limit`,
  `silenced_uncertain`. A held packet Trend played over leaves with a released onset only if it passes rule 1.
- SyncNet is out of the decisions (`may_enroll` keeps 1.52 s ≥ 2.5). `gate_session.py` scores lip sync for enrolment only;
  the decision log's `guest_sync` is now the enrolment score. Short windows failed: 0.6 s ±4 rejects 16 % of moving-lip
  negatives, 0.8 s 49 % (`output/voice-gate-sync-2026-11-11/result-window-2026-11-16.txt`).
- Overlap: MossFormer2 (ClearVoice 0.1.2 model, vendored, Apache-2.0) is the default gate separator (`TREND_TSE=mossformer2|bsrnn`,
  `TREND_TSE_MODEL`); context 1.04 s + 0.96 s stretch, the guest stream picked by TitaNet cosine. Fusion mode keeps BSRNN.
  Checkpoint `.runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt` (untracked). `rotary-embedding-torch` and `einops` are
  now in `Visual/requirements.txt` (0.9.2 was installed by hand into `Visual/.venv`). Timing: 233 ms median, 268 ms p90
  (kiosk running). ViCocktail, gate-mode (`output/blind-sep-2026-11-16/`): ok 0.55 / 0.42 against BSRNN 0.39 / 0.20 at measured
  0..5 dB / below −2.5 dB.
- Final whole-branch review fixes (2026-11-16): an overlapped packet that would leave as the raw mix (no TSE yet, or a failed
  separation) is `silenced_other_voice` when `guest_voice` ≤ 0.25 (the review found 11 unsafe accepts on the logs then
  current, 2,935 packets, `gate-113718-32.jsonl`: a companion over the guest's moving lips); MossFormer2Separator returns
  silence when no stream's cosine to the enrolment exceeds 0.25 (`min_cosine`), never lets a non-finite score win and raises
  on a non-finite output, and `gate_session` treats a non-finite separation as failed (the mix fallback); a held packet Trend
  played over that fails rule 1 leaves as `silenced_echo` when an overlap ends the hold; a MossFormer2 load failure
  (missing checkpoint or `rotary_embedding_torch`, sha256 mismatch with `<checkpoint>.json`) logs an ERROR and falls back to
  BSRNN; the decision log carries the VAD's `speech` flag. `rotary-embedding-torch>=0.8,<0.10`.
- Offline counterfactual, `scripts/voice_gate_counterfactual.py` (2,675 logged packets, 30 sessions, new core against main
  5ace7a8), on the archived logs `output/voice-gate-counterfactual-2026-11-16/logs/` (result beside them,
  `counterfactual-5ace7a8.json`): unsafe accepts 0 (no newly accepted packet with ASD ≤ `asd_reject` over a visible face or a
  voice score ≤ `voice_reject`). Limits: the logs hold only speech and accepted lead-in packets (no audio, no real pauses),
  on-time silence dropped while debt is owed shows as `no_decision`, and every separation fails in the replay.

  | | main | new |
  |---|---|---|
  | hold delay, total p90 / max | 240 / 1120 ms | 160 / 1040 ms |
  | before the voiceprint | 240 / 640 | 240 / 1040 |
  | with a voiceprint | 160 / 1120 | 80 / 880 |

  Newly cut 49: `silenced_unconfirmed` 16, `silenced_guest_silent` 16 (main passed them over a silent face),
  `silenced_no_voice` 8, `no_decision` 7, `silenced_other_voice` 1, `silenced_overlap` 1. Newly accepted: 251.
- Tests (this worktree): root suite 778 passed, 9 skipped, 1 xfailed, 4 failed, 99 errors. The failures and errors come from
  the missing `trendcoffee/data/trendcoffee-public.json` in the worktree (86 fixture errors, 4 failures) and the 13 numpy/cv2
  collection errors of the root venv; none is in the gate, session, worker or separator. Visual-venv gate tests (voice_gate,
  gate_session, av_worker_ready, counterfactual): 140 passed, 1 xfailed. Separator tests: 6 passed. Ruff check and format clean.
  After the final review fixes: voice_gate, gate_session, gate_console, av_worker_ready, counterfactual, voice_gate_trace
  159 passed, 1 xfailed; separator 11 passed (with the real-weights GPU test) plus Audio architecture 5 passed.
- Known limits: a hidden guest before the voiceprint after a release is now `silenced_hidden_unknown`; a stretch the separator
  silences (no stream in the guest's voice) is logged as `separated`, accepted, with silent audio; separator embeds queue behind gate embeds (not measured with a live
  guest); Fusion mode keeps BSRNN. The counterfactual cannot say whether a newly accepted packet was the guest.
- Applied 2026-11-16 12:24: merged to `main` (13cd7d1, `--no-ff`; the branch `feat/voice-gate-reduction` and its worktree are kept)
  and restarted only the owned API (PID 242502; Visual PID 2710 kept). `av-worker.log`: `gate separator: MossFormer2 from
  .runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt (sha256 verified)`, TSE thread warmed in 241 ms (BSRNN: 940-1,700 ms), no ERROR line.
  Tests on the merged `main`: gate suites 155 passed, 1 xfailed; separator and Audio architecture 16 passed; root suite 893 passed,
  9 skipped, 1 xfailed, 2 failed, 13 errors (the 13 are the known numpy/cv2 collection errors; the 2 are the knowledge-freshness
  failures named in the lead-in entry); ruff clean. The shared docs were merged by hand to keep another session's uncommitted edits.
- Not verified live yet (no guest has used it): read one staff session with `scripts/voice_gate_trace.py` (compare `silenced_unconfirmed` 14 %,
  `late` 28 %, p90 0.5 s of the 2026-11-14 logs); also try Trend speaking while the guest mouths along, and a companion talking while the
  guest smiles or nods. Rollback: `TREND_TSE=bsrnn` in `.runtime/kiosk.env` and restart the API (separator only), or revert merge 13cd7d1.
  No two-person capture.

## Pickup cards: 10 instead of 16 — 2026-11-16

- User request: cut the pickup cards from 16 to 10. `CARD_COUNT = 10` in `trendcoffee/service.py`
  and `frontend/src/vibratingCard.ts`; `docs/workflows/kiosk-project-rules.md` updated. Cards still
  advance only past a paid order. An order paid earlier with card 11-16 leads to a card in 1-10
  (14 -> 5).
- Tests first: the rotation, "after the last card comes 1" and the 11-16 transition cases failed,
  then passed; the 2026-11-06 afternoon/evening cases were rewritten on 10 cards. Root: 887
  passed, the same 2 expired-fixture failures as above; frontend 81 tests, lint, typecheck,
  Prettier passed. Frontend rebuilt (`index-iXeIoxGl.js`).
- Restart: `kiosk.py stop` returned while PID 2830 was still shutting down, so `start` saw it and
  started nothing; the API was down from 10:54:38 until it was started again (PID 87173, health ok,
  merchant connected, 23 voices). Visual PID 2710 kept.

## Guest presence: a turned-away guest keeps the session — 2026-11-16

- User report: a guest who turns their back, leans left/right, bows or tilts the head up loses the
  session (cart, call) while still ordering or paying.
- Cause (traced): Visual's ByteTrack drops a face track after 15 updates without a detection
  (~1 s at 15 Hz) and the returning face gets a new id (ReID only matches live tracks); the
  kiosk's `PresencePolicy` knew the guest only by that id, so 3 s later it ended the session and
  opened a new one 2 s after that. The body (YOLO + Metric3D) was ignored unless attached to
  the owner's face track. The API and worker logs said nothing about why a session ended.
- Live staff test 13:17:46-13:19:20 (passive recorder of Visual's 5 Hz presence stream, numbers
  only; `output/presence-continuity-2026-11-16/`): every motion changed the id (11 changes, #70
  to #81, in 85 s); the kiosk really ended 7 sessions (new gate logs at 13:17:48, 18:06, 18:26,
  18:36, 18:45, 18:55, 19:02, 19:13, matching the replay to the second); the body stayed at
  0.36-0.54 m through every face gap. Body distance jumps (0.93 / 1.44 / 2.25 m) appeared with
  the face very close. Stepping back never took the face past 0.56 m, so the 0.6 m stay
  threshold was not exercised.
- User decisions (2026-11-16): fix in the kiosk (approach A), not in Visual; drop the old rule
  "a bystander never keeps the session" with a guard: while a session is active and the owner's
  track is gone, exactly one face nearer than the threshold becomes the guest (re-bind, the voice
  gate is told through `_follow_owner`); with none or several near faces a near body keeps the
  session; nothing near for `leave_seconds` ends it. Risk accepted: one person stepping in
  within 3 s of a guest leaving continues that session.
- Change: `PresencePolicy._reacquire`/`_near` in `trendcoffee/kiosk.py`; diagnostics reason
  `rebind`; log lines "Kiosk guest found again as track N (was M) at HH:MM:SS" and "Kiosk guest
  session ended at HH:MM:SS: <reason>".
- Tests first (`tests/test_kiosk_runtime.py`): turned-away guest returning as a new track, body
  without a face, two near faces, far face, the gate following a re-bound guest, both log lines;
  6 failed, then passed. The two old bystander tests were rewritten to the new rule (owner still
  seen keeps the session against a nearer face; departure = nobody in front). Root suite 900
  passed, 9 skipped, 1 xfailed, the same 2 expired-fixture failures, 13 collection errors; ruff
  clean. Replay of the live recording: 8 leave/8 enter before, 1 enter/1 leave after (the real
  departure at 13:21:55).
- Applied 2026-11-16 13:34 by restarting only the owned API (PID 306047; health ok, merchant API
  connected; kiosk controller and Visual link reattached 13:34:07; worker: MossFormer2 sha256
  verified, TSE warmed 241 ms). Visual PID 2710 kept. The other uncommitted Python edits in the
  tree predate the 12:24 start. Not yet verified with a staff session: repeat the motions and read
  the API log for "found again as track" and "session ended" lines.
- First live read after the fix (13:40:28-13:41:54, one staff session, gate log `gate-134028-85`):
  the guest was found again 3 times (track 85 -> 86 13:40:47, -> 87 13:40:56, -> 88 13:41:50),
  one session instead of a new one per motion; the gate followed the owner (85 -> 87) and logged
  0 hidden-guest packets. Ended 13:41:54 `customer_left`, 4 s after the last re-bind, and no
  new session followed (nobody near). Whether that was the real departure or a step back past
  0.6 m is not in the logs (no presence recording then).
- User request (2026-11-16): leave time 3 s -> 2 s. Replay of the motion recording with the fixed
  policy: 3 s and 2 s and 1.5 s give no false end (only the real departure); 1 s ends a session
  falsely at 13:18:51. Set through the staff timing API (`leave_seconds` 2.0 in
  `.runtime/kiosk-timing.json`, applied at 13:43 with no guest active); the code default in
  `trendcoffee/kiosk_timing.py` stays 3.0.

## Checkout: a late payment-initiation answer no longer hides a QR the merchant made — 2026-11-16

- User report (live test ~13:46): Trend said there was no QR and had the guest order again, while the
  screen showed the QR in full.
- Cause (API log, database): `Merchant checkout at 13:46:03 took 9.1 s (merchant_unreachable): ...
  initiate 8.11`. The initiate call outlived `INITIATE_TIMEOUT` (8 s), so `_send_merchant_steps`
  saved the order as `review_required`/`merchant_unreachable` and `kiosk_checkout` gave Codex
  `qr_available: false` and no `qr_reply`. The merchant had made the payment: the screen's first
  `/api/orders/2f00e994…/payment` poll, right after, read the QR (that path re-reads the merchant
  for this error), and the order now holds it. The guest then placed a second order (13:46:55,
  another drink, `4d794399`); the first merchant order `25833b3477` stays unpaid.
- Change (`trendcoffee/service.py`): when initiate fails uncertainly (timeout, dropped connection),
  `_recheck_payment` re-reads the merchant order up to `QR_RECHECKS` 4 times, `QR_RECHECK_SECONDS`
  1.0 apart, and takes the verified payment once it shows the QR or a final state; otherwise the
  old failure stands. Initiation is never repeated; a rejected initiate (HTTP 4xx) is not rechecked;
  the QR still passes `MerchantClient.payment` validation. Worst case adds ~4 s to a failing checkout.
- Tests first (`tests/test_merchant.py`): QR made behind a lost answer is returned (failed, then
  passed), no QR after the rechecks stays `review_required` with exactly 4 reads (failed, then
  passed), rejected initiate is not rechecked (guard, passed before). Root suite 903 passed, the same
  2 expired-fixture failures, 13 collection errors; ruff clean.
- Applied 13:52 by restarting only the owned API (PID 329112; health ok, merchant connected;
  kiosk and Visual link reattached 13:52:46; worker MossFormer2 13:52:59, no ERROR). Not yet seen
  live: a checkout whose initiate times out.
- Step-back test: the presence recorder ran 13:47:51-13:52:51 with nobody in front, after the two
  session ends at 13:45:11 and 13:47:06, so the step-back distance is still unmeasured.

## Guest presence: a stay distance for the QR step-back — 2026-11-16

- Live step-back test (presence recorder `output/presence-continuity-2026-11-16/stepback2.jsonl`,
  13:53-13:58): standing 0.31-0.41 m; stepping back to scan the QR read the face at 0.60-0.80 m
  (13:57:26-28) and the session ended at 13:57:28 (`customer_left`, 2 s); walking off took the body
  past 3.7 m and ended the session at 13:59:07. The body read 0.34-0.60 m during the step-back but
  counts only when the face is gone.
- User decisions (2026-11-16): a guest in a session stays while their face is nearer than 1.0 m
  (start still needs 0.6 m); staff can change it in Settings.
- Change: `presence_stay_m` (default 1.0, 0.3-3.0, never below `presence_distance_m`) in
  `trendcoffee/kiosk_timing.py`; `PresencePolicy.stay_threshold` applies to the owner's own face
  only; re-binding to a new face and the body fallback keep the start distance. Settings ->
  "Kết thúc phiên" -> "Khoảng cách giữ phiên" (`frontend/src/kioskTiming.ts`,
  `KioskTimingSettings.tsx`, English strings in `translations.ts`).
- Tests first: Python 5 failed then passed (defaults, old stored file, stay below start rejected,
  limits applied to the policy, step-back to 0.8 m keeps the session, past 1.0 m ends it); frontend
  2 failed then passed. Root suite 909 passed, the same 2 expired-fixture failures, 13 collection
  errors; ruff clean; frontend 83 tests, typecheck, lint, Prettier passed.
- Replay with the live policy (leave 2 s): step-back recording 2 enter/2 leave at stay 0.6 (as the
  kiosk did) -> 1 enter/1 leave at stay 1.0 (only the real departure 13:59:07); the motion
  recording is unchanged (1/1).
- Applied 14:04: frontend rebuilt (`index-B57MvMXi.js`), only the owned API restarted (PID 348574;
  status shows threshold 0.6, stay 1.0; kiosk reattached 14:04:05; worker MossFormer2 14:04:19, no
  ERROR). The other uncommitted frontend edits predate the 10:54 build. Reload the kiosk page to
  see the new setting.

## Reading kiosk conversations: `scripts/kiosk_sessions.py` — 2026-11-17

- User question: kiosk sessions and their Codex conversations do not appear in `codex resume`.
  Since 2026-11-14 the kiosk runs Codex with its own home (`.runtime/codex-home`), and each guest
  thread is archived when the session ends (`archived_sessions/`); `codex resume` reads the
  owner's `~/.codex` and has no option for archived threads.
- `scripts/kiosk_sessions.py` (read-only): lists the newest sessions with their names from
  `session_index.jsonl` and how often the guest spoke; `show N|HH:MM|id` prints the timeline in
  kiosk time: guest words and Trend's speech (realtime transcript segments, joined), Codex
  replies, kiosk notices, tool calls and results (`--full` keeps long results).
- Tests first (`tests/test_kiosk_sessions.py`): 2 failed (no module), then passed; ruff clean.
- Correction of an assistant statement (2026-11-17): "no guest today" came from `ls | tail` on
  `.runtime/voice-gate/`, which sorts by name, so `gate-06…`-`gate-10…` files were cut off; 13
  gate sessions and 12 archived threads exist for 2026-11-17 (06:42-13:38).

## Audit: how often each kiosk layer around Codex fires, and what it achieved — 2026-11-17

- User question: why so many layers around Codex instead of core Codex. Read-only audit of every
  kiosk thread (`originator: trendcoffee_kiosk`, ~/.codex and .runtime/codex-home, 2026-10-17 ..
  11-17) and the API log (248 runs, 51 dated by matching their events to thread events). Scripts
  and numbers: `output/codex-layer-audit-2026-11-17/` (`audit.py`, `refine.py`, `stops.py`,
  `result.json`). Heuristics: "answer spoken" = Trend's speech in the next 40 s carries the answer
  (`claim_guard.said`); "voice delegated too" = a `<realtime_delegation>` within 15 s after.
- Since 2026-11-01: 3,174 guest utterances, 2,423 voice delegations to Codex (core). Kiosk-started
  rescue turns: promise/claim recovery 86, open turn 18, unheard relay 55 (160, ~6.6 % of
  delegations); promise takeovers stay ~3.5-4 % of delegations per day (11-13 14, 11-14 14,
  11-16 5, 11-17 1), so the voice still drops requests.
- Outcomes: recovery 77/86 ran a tool (39 checkout/payment), 70 answers spoken, the voice
  delegated late too in 17 (6 of them also checked out); open turn 16/18 answered, 15 spoken;
  relay 33/49 spoken, but the voice delegated again within 15 s in 32 (value unclear); paid
  notice 45 (43 ran kiosk_payment, 37 spoken); idle nudge 25, time warning 6.
- Log-only stops: unbacked result 29 (16 dated: 8 were the correct QR sentence, i.e. likely false
  stops; true catches include "Mình đã nhận thanh toán" with no payment tool), QR repeat 11,
  wrong card 4. "Reply audio arrived while the speaker was stopped" ~1,850 lines (noise).
  `show_spoken_items` and `say_qr` leave no trace (511 tool results carried a `qr_reply`).
- Separate Codex home: the owner's AGENTS.md reached 781 guest threads up to 11-14, none after.
- Not changed; candidates for the user: keep promise takeover, open turn, paid/idle/time notices,
  the Codex home and archiving; fix the claim guard stopping the correct QR sentence; review the
  unheard relay and the QR-repeat stop; drop the noisy reply-audio log line.

## Claim guard: a pending QR backs the QR sentence — 2026-11-17

- From the layer audit (above): of 16 dated "result with no kiosk tool" stops, 8 carried the QR
  sentence. 5 were true: a payment tool had returned the QR's `qr_reply`, the guest then spoke
  ("quét ở đâu", "xong chưa"), and Trend's QR sentence 7-16 s after the tool fell outside
  `RELAY_WINDOW` (15 s) or after an earlier read-out (2026-11-09 16:04, 19:30, 21:36; 11-14 09:56;
  11-16 19:21). 3 were real catches: "quét QR" with no order or QR in that thread.
- Cause: `ClaimGuard` treated "quét QR" as a fresh result needing a recent tool, but a QR waiting
  for payment is a lasting fact.
- Change: `ClaimGuard.qr_ready()` when a payment tool (`kiosk_checkout`, `kiosk_payment`) returns
  a `qr_reply`, `qr_paid()` when a tool result says paid; while a QR is pending the QR wording
  (`QR_SENTENCE`) no longer counts as a result, every other result wording still does. Wrong-card,
  unverified-paid and QR-repeat checks are unchanged.
- Tests first (`tests/test_qr_speech.py`): 5 failed (4 missing API, the end-to-end live 19:21 case
  stopped the reply with "Trend stated a result with no kiosk tool behind it"), then passed; QR,
  claim-guard, unspoken-answer and voice-checkout suites 117 passed; root suite 916 passed, the
  same 2 expired-fixture failures, 13 collection errors; ruff clean.
- Applied 14:07 by restarting only the owned API (PID 199114; health ok, merchant connected; kiosk
  and Visual link reattached 14:07:41; worker MossFormer2 14:07:56, no ERROR). Only `kiosk.py` and
  `claim_guard.py` changed since the 06:42 start. Not yet seen live.

## Kiosk threads readable with `codex resume` — 2026-11-17

- User request: read kiosk sessions with `codex resume`. Probe on a copy (app-server 0.169):
  an archived thread is not listed by default and `thread/resume` refuses it ("session … is
  archived. Run `codex unarchive …`"); after `thread/unarchive` it is listed and resumes.
- User decision (2026-11-17, reverses the 2026-11-04 archiving for guest threads): since
  2026-11-14 kiosk threads live in their own home (`.runtime/codex-home`), so the owner's
  `~/.codex` list stays clean; a thread that served a guest is no longer archived.
- Change (`trendcoffee/codex_voice.py`): `name_thread` remembers a thread it titled; `stop_voice`
  archives only threads never titled (unused prepared calls, or naming failed). Tests first
  (`tests/test_codex_threads.py`): kept-unarchived failed, then passed; failed-naming still
  archived; root suite 918 passed, the same 2 expired-fixture failures, 13 collection errors;
  ruff clean.
- Existing threads: `codex unarchive` on the 108 archived threads titled "Kiosk …" in the kiosk
  home (29 untitled stay archived); `sessions/` now holds 112. `thread/list` there shows
  "Kiosk HH:MM–HH:MM", newest first; greeting-only threads (no turn) are not listed by Codex.
- Use: `CODEX_HOME=$PWD/.runtime/codex-home codex resume`. A resumed thread has the CLI's tools
  (shell, files), not the kiosk tools: read it, do not order or pay from it.
- Applied 14:42 by restarting only the owned API (PID 240159; health ok, merchant connected; kiosk
  and Visual link reattached 14:42:12; worker MossFormer2 14:42:26). Only `codex_voice.py` and a
  `kiosk.py` comment changed since the 14:07 start.

## Review: unheard-answer relay and QR-repeat stop — 2026-11-17

- Read-only, kiosk threads since 2026-11-07 and dated API runs; scripts `relay.py`,
  `relay_sim.py`, `qr_repeat.py` in `output/codex-layer-audit-2026-11-17/`.
- Unheard relay (55): Trend said nothing after Codex's answer in 20 (real; 10 then spoken),
  something else in 19 (real or stale; 2 were a Codex "order not received yet" answer after the
  kiosk had already said the QR), and the same content in other words in 16 (false: 12
  paraphrases at 30-50 % word overlap, 3 with numbers spelled out, e.g. "46.000₫" vs "bốn mươi sáu
  ngàn" on 11-17 09:45, 1 split over two turns; 9 then heard twice). `said` compares one Trend
  turn with all of the answer's words at 0.5.
- Offline alternative: content words only (no fillers such as bạn/mình/ạ/nhé, no numbers), over
  all of Trend's speech since the answer, at 0.4: 10 of the 16 false cases counted as said, 0 of
  the 39 others (real max 0.33). Tuned on these same cases; not applied.
- QR-repeat stop (10 dated): 7 stopped Codex's duplicate of the QR sentence 2-3 s after the
  kiosk said it with no guest speech in between (right); 3 cut Trend's answer to a guest's new
  question 6-17 s later (wrong: 11-10 21:11, 11-14 09:56, 11-16 19:21).
- Proposed, not applied: stop a QR repeat only when the guest has not spoken since the kiosk
  said the QR; the relay comparison above; optionally no relay of an answer older than the
  kiosk's QR speech.

## Unheard-answer relay: content words over all of Trend's speech — 2026-11-17

- From the review above: 16 of 55 relays asked Codex again for an answer Trend had already said
  (in other words, with numbers spelled out, or over two turns). Real unheard cases: Trend said
  an acknowledgement and then nothing (19), another acknowledgement instead of the answer (~8),
  started the answer and was cut (~5), stayed silent (1); 3 more were a stale Codex answer after
  the kiosk had said the QR (not changed here).
- User decision (2026-11-17): compare content words only, across all of Trend's speech since the
  answer, numbers ignored, threshold 0.4.
- Change: `claim_guard.heard` (`HEARD_SHARE` 0.4, `_FILLER`, digits dropped); `kiosk.py` keeps
  Trend's finished replies since the latest answer (`since_answer`) and clears the unheard answer
  when they carry it. `said` is unchanged (still used for the kiosk's own QR sentence).
- Tests first (`tests/test_unspoken_answer.py`, real sentences): 8 failed (6 missing `heard`, the
  live 2026-11-17 09:45 Cinnamon rolls case and a two-turn Trà Bắc case relayed again), then
  passed; relay, claim-guard, QR, voice-checkout and transcript suites 126 passed; root suite 926
  passed, the same 2 expired-fixture failures, 13 collection errors; ruff clean.
- Replay of the 55 live relays through `heard`: 10 of 16 already-said no longer relayed, all 39
  real ones still relayed. Left: 6 paraphrases under 0.4 (e.g. "Dâu kem đá xay", 0.33).
- Applied 15:17 by restarting only the owned API (PID 279266; health ok, merchant connected; kiosk
  and Visual link reattached 15:17:55; worker MossFormer2 15:18:09). Only `claim_guard.py` and
  `kiosk.py` changed since the 14:42 start. Not yet seen live.

## Invite line for passers-by, and replies in the guest's language — 2026-11-18

- User request: a person 1.2-2.0 m from the kiosk should hear an invite, not open a session
  (sessions still open only under `presence_distance_m`, 0.6 m). User's sentence: "Bạn ơi, ghé Trend
  chọn món yêu thích nhé!". Also: Trend answers Vietnamese in Vietnamese and English in English.
  Spec and plan: `docs/superpowers/specs|plans/2026-11-18-kiosk-invite*.md`.
- Invite: `trendcoffee/invite.py` `InvitePolicy` reads the same Visual events as `PresencePolicy`.
  A measured FACE (never `body_m`) within 1.2-2.0 m for 1 s is invited once per track; the kiosk
  invites at most once per 60 s; never while a session is active or starting, while someone waits
  to open one, or without a connected speaker. A guest whose session ended is marked and starts the
  60 s quiet period. `kiosk.py` `_invite` plays `boundary_speech("invite", voice)` through the
  speaker and logs `Kiosk invited track N at X m`; a voice without the clip stays quiet (log
  `No invite clip for voice X`, 60 s back-off). Constants are in `invite.py`, not in Settings.
- Clip: `BOUNDARY_TEXT["invite"]`; 24 of 24 usable voices have `invite.wav` (porto and selva were
  already refused by Codex). The recipe in `docs/evals/consistent-kiosk-voice.md` (synthetic input,
  "repeat exactly") no longer repeats on Codex 0.169: greeting and goodbye came back paraphrased,
  as did espeak-ng and MMS-TTS sources. A reader thread with a developer item ("SAY: text is read
  aloud word for word") plus `appendSpeech` said the sentence word for word; each render is checked
  against the text (`SpeechRenderer`, `SPOKEN` in `scripts/prepare_voice_clips.py`; empty
  transcripts are ignored; 3 voices needed a retry). A voice is selectable with `REQUIRED_CLIPS`
  (greeting, goodbye) only: a voice without the invite stays selectable (`optional_missing` in
  `catalog.json`).
- Fixes from the whole-change review (tests first, both RED then GREEN): after an invite the band
  must also be empty for 20 s (`REARM_SECONDS`) before the next one, because Visual gives a face
  hidden for ~1 s a new track id and one person at a nearby table was invited every minute (5 in
  5 min in a probe); and the kiosk stays quiet 2 s (`INVITE_OPENING_GRACE`) after the last frame
  with a session or someone waiting to open one, because one frame at 0.62 m cleared the waiting
  candidate and the invite played, then was cut by the session start. Minors left: a corrupt
  `invite.wav` or a non-dict track entry would drop the camera link (catch `Exception` in
  `_invite`), the freshness check lacks `isfinite`/`frame_seq`, `audio_metrics["invites"]` resets
  per session, `prepare_voice_clips.py` exits "not prepared" when only the invite failed.
- Language: `VOICE_CONTEXT` and `INSTRUCTIONS` now say "Reply in the guest's language, Vietnamese
  or English, Vietnamese when unsure" (INSTRUCTIONS 1339 words, the limit of 1340 unchanged). Not
  A/B-measured for delegation. The fixed sentences (QR, paid, claim-guard texts) are still Vietnamese.
- Tests first: `tests/test_kiosk_invite.py` (16), `tests/test_voice_clips.py`; root suite 955
  passed, the same 2 expired-fixture failures, 13 collection errors; ruff clean.
- Also: `scripts/kiosk_sessions.py` `--chat` and `tui` (`scripts/kiosk_monitor.py`, curses, read-only,
  with a distance tab).
- Applied 15:35 by restarting only the owned API (PID 62939), and again 15:42 with the review
  fixes (PID 77131; health ok, merchant connected; kiosk and Visual link reattached 15:42:38;
  worker MossFormer2 15:42:51). Only `kiosk.py`, `codex_voice.py` and `invite.py` changed since
  the 14:48 start. Not yet heard live.

## The table number is never shown or said — 2026-11-18

- User decision: for "Tại quán" the guest must not see or hear a table number (the kiosk picks the
  first free table for the shop's order system; the guest sits anywhere). Live example: 11:38
  Codex said "bàn số 1 đã được chọn"; the payment card showed "TẠI QUÁN · BÀN 7".
- Screen: `frontend/src/orderPlace.ts` returns only "Tại quán"/"Mang đi" (no `tableLabel` argument;
  `PaymentQr` and `OrderDialogs` no longer pass it). The staff table picker in the cart is unchanged.
- Voice: `INSTRUCTIONS` TABLES now says "never say its number (guests sit anywhere)" instead of
  "announce the returned table briefly" (1339 words); the idle nudge (`guest_situation`) says
  "at the table" without the number. Table selection for the merchant order is unchanged.
- Tests first: `tests/test_table_number_silence.py` (2) and `frontend/src/orderPlace.test.ts` failed,
  then passed; root suite 957 passed with the same 2 expired-fixture failures; frontend 83 passed,
  typecheck, oxlint and prettier clean.
- Applied 15:57: frontend built (only these 4 frontend files changed since the 2026-11-16 14:04
  build; bundle `index-BuSPdMOI.js`), API restarted (PID 95945; health ok, kiosk and Visual link
  15:57:09, worker MossFormer2 15:57:23). The kiosk page shows it after a reload (F5).

## The greeting tells guests they can order by talking — 2026-11-18

- User request: guests did not know they could talk to Trend to order. Greeting (user's sentence)
  is now "Trend xin chào bạn! Cứ nói với mình, mình sẽ giúp bạn gọi món nhé. Hôm nay bạn muốn
  uống gì nhỉ?" (question last, so the guest answers after the clip). Design:
  `docs/superpowers/specs/2026-11-18-greeting-voice-ordering-design.md`.
- A prerecorded clip was capped at 4.69 s (450,000 PCM bytes; browser check 600,000 base64
  characters), a number from the initial commit with no recorded reason. Raised to 10 s
  (`MAX_PCM_BYTES` 960,000 in `scripts/prepare_voice_clips.py`, 1,280,000 in
  `frontend/src/voiceAudio.ts`, `tests/test_voice_clips.py`).
- The greeting is rendered by the reader thread (`SPOKEN` = greeting, invite); only goodbye still
  uses the exact-repeat recipe. 24 of 24 usable voices verified word for word, 5.98-8.74 s
  (porto and selva refused as before). `frontend/public/voice/greeting.wav` (old source) is unused.
- Applied 17:00: frontend built (bundle `index-CmfMwSSP.js`; only `voiceAudio.ts` changed since
  the 15:57 build), API restarted (PID 152591; controller and Visual link 17:00:06, MossFormer2
  17:00:20; only the greeting line in `kiosk.py` changed since 15:57). Kiosk page needs F5. Not yet
  heard by a guest.

## Menu knowledge: richer item facts, ingredient lookup, aliases — 2026-11-19

- Design `docs/superpowers/specs/2026-11-19-menu-knowledge-design.md`, plan
  `docs/superpowers/plans/2026-11-19-menu-knowledge.md` (user approved; executed inline).
- `data/menu-knowledge.json`: 52 entries drafted by Claude from the merchant data (Vietnamese
  description, ingredients, coffee/tea/milk marks, sweetness, hot/iced only where the data says,
  aliases, old names), 34 synonym groups. Alcohol is computed from the merchant text, never stored.
  Read and approved by the user 2026-11-19.
- Codex's snapshot carries vi, has and marks (aliases stay out for the token budget);
  `kiosk_menu(ingredient=…, without_ingredient=…)` finds items on the kiosk side (marks and dairy
  words count, accents kept when given, unlisted items never called free of anything); confident
  aliases resolve only as the whole spoken name, old names and drafts only suggest.
  New Codex rules: ingredients, staff-like suggestions that never end at "không có", alcohol,
  allergy (148 words; INSTRUCTIONS word caps in `tests/test_voice_checkout.py` raised to 1500/1510,
  other uncommitted rules had already reached 1,350).
- Refresh: `scripts/menu_knowledge.py refresh` (after the 6-hourly menu sync via `OnSuccess=` and at
  kiosk start, detached) drafts new/changed items with `codex exec --ephemeral` into the git-ignored
  `.runtime/menu-knowledge-auto.json`; one real draft 6.0 s, no session file left.
- Live eval (`scripts/menu_knowledge_eval.py`, 7 questions × 3, `output/menu-knowledge-eval-2026-11-19/`):
  baseline median 5.51 s, 10,844 input tokens → after median 5.38 s, 12,569 (+1,725). Whipped cream:
  baseline named 3–4 of 6 items, after 6 of 6 with `ingredient=` in 3/3; "cho bé" never names an
  alcoholic item; alcohol answered with the spirit; no answer ends at "không có"; "bạc sỉu" →
  Cà Phê Bạc Xỉu 3/3.
- Final review (fresh reviewer): 2 critical + 3 important fixed with tests (alias inside a longer
  name, without_ingredient ignoring marks/dairy, accents, reviewed entry hiding its draft, has vs
  aliases in the snapshot); 4 minors deferred (ledger `.superpowers/sdd/2026-11-19-menu-knowledge/`).
- User approved the knowledge file 2026-11-19 (`reviewed_on` set). Deployed 11:55: both systemd
  units installed (`OnSuccess=` live), one refresh run (nothing to draft; check: missing [],
  ignored [], auto []), API restarted (PID 188593; only this plan's files changed since 09:01);
  the start hook ran sync + refresh. Kiosk page needs no rebuild. Not committed. Not yet tried by
  a guest.
- 2026-11-19 12:0x, first live guest (11:57): "yogurt đá say" got the suggestions Yaourt Dâu and Dâu
  Kem (not Yaourt Xoài), because the alias sound-alike matched two loose words at once ("đá"~"dâu",
  "say"~"xay"). Fix: a sound-alike alias needs one word heard exactly
  (`test_sound_alike_alias_needs_one_exact_word`); aliases "yogurt đá xay"/"sữa chua đá xay" on both
  Yaourt items, so the guest is asked which of the two. API restarted (PID 192949).
  Same session, not from this feature: the voice promised twice without handing over (kiosk
  takeover, as 74 times before in the log) and then spoke the takeover note to the guest ("lúc nãy em
  chưa chuyển yêu cầu đó đi…", "em vẫn đang đợi phản hồi…").
- 2026-11-19 12:2x: the promise takeover note (`claim_guard.takeover_note`) is now private: it tells
  the voice never to mention the check, delegating, Codex or waiting, and gives one wait phrase
  ("Dạ, bạn chờ em một chút nhé."). Test `test_takeover_note_is_private_and_gives_a_short_wait_phrase`.
  Synthetic probe (`scripts/takeover_note_eval.py`, text items, 6 runs each,
  `output/takeover-note-eval-2026-11-19/`): old 1/6 and new 1/6 flagged (new one "để em kiểm tra
  một chút"); the live leak was not reproduced by text items, so this is "no worse", not proof.
  API restarted. Watch the next live takeovers.
- 2026-11-19 13:4x, live 13:26: "vừa có tôm vừa có rau củ" got "chưa có thông tin… hỏi nhân viên"
  with no item (Codex searched `kiosk_knowledge`; pizzas have only names). Rule added (+32 words):
  look up each of two ingredients, an item without an ingredient list is still a candidate by what
  its name says, never `kiosk_knowledge` for menu questions (`test_menu_rules_suggest_by_name_when_
  ingredients_are_unlisted`; word caps 1540/1550). Live eval (10 questions × 2,
  `output/menu-knowledge-eval-2026-11-19/after-name-rule.json`): both runs now offer Pizza Tôm sốt
  Mayo and Pizza Rau củ via `ingredient=` lookups; no `kiosk_knowledge`; 12,620 input tokens
  (+1,776 on the baseline), median 5.64 s. One run still said Pizza Hải sản "có tôm" (no data
  says so). API restarted.

## Voice: barge-in over Trend, reply start, other names, hourly menu — 2026-11-19

- Menu sync hourly (was 00/06/12/18): `scripts/systemd/trendcoffee-menu-sync.timer`, installed and
  restarted 15:59; 16:00 run fetched 52 items, knowledge refresh drafted nothing. A rename or new
  item reaches the voice's name list and Codex's menu within the hour (each guest's thread reads the
  menu when it starts).
- Speaker plays a new reply from its first words (`kiosk.py`, `tests/test_reply_resume.py`). Live
  15:32: a guest spoke while Trend was silent (speaker stopped); the next reply's first words came
  1.1 s before native's assistant-turn event (which waits for the guest's transcript), so its start
  was likely lost. Now the first assistant transcript delta of a new turn resumes the speaker, only
  when the guest turn cut no reply (the rest of a cut reply can come under a new turn id, 15:35:28,
  and stays stopped). Live check: every `resumed: first_words` in `fusion_recent` should be followed
  by `turn: assistant` within ~1.5 s, and the guest's next packets should not be `silenced_echo`.
- Other names in the voice's hearing list (`codex_voice.voice_context(catalog, knowledge)`,
  `menu_knowledge.spoken_names`): reviewed aliases and old names whose words the item's own name
  lacks (69 names, context 344 -> 551 words). Synthetic A/B (`scripts/voice_names_eval.py`,
  `output/voice-names-eval-2026-11-19/`): item words heard equal (old clips 49/60 both, alias clips
  29/48 both), Codex handoffs not lower (48/60 vs 29/60; the maple sessions broke down in both
  arms); one "bạc xỉu" heard as the alias spelling "bạc sỉu" (still resolves). No measured gain on
  clean clips; shipped as no harm. Pain Suisse heard as "bên sushi" live is not fixed by this (the
  name was already in the list); that needs Codex/`kiosk_menu` sound-alike suggestions.
  Committed: `spoken_names` and its test; the `voice_context` wiring, `tests/test_voice_names.py`
  and the eval script stay uncommitted (they build on the uncommitted 2026-11-14 `voice_context`).
- Voice gate, barge-in over Trend (user decision, direction 2; `voice_gate.py`, tests in
  `tests/test_voice_gate.py`): live 16:17:45 a ~0.8 s guest phrase under Trend was dropped
  (`silenced_guest_silent`): the held barge-in waited for its voice score, and the still face in the
  pause after it vetoed twice one packet before the score came (0.539, Trend 0.145). Now a still face
  in a pause (VAD < 0.5) is no veto while a barge-in waits for its score, and a scored guest voice
  (>= 0.45; Trend's echo scored up to 0.435 against the guest's voiceprint in 301 echo packets) lets
  packets Trend played over pass on heard words and ASD >= 0.5. Replay of 30 logs / 8023 packets
  (`output/voice-gate-counterfactual-2026-11-19.json`): 3 newly kept, all the guest's ("xóa hết đi"
  15:35:26), none newly cut. Barge-ins shorter than ~1 s (no score) are still dropped.
- Found, not fixed: a guest request said while Trend relays an answer can be ignored (16:17:23
  "Xóa hết cho tôi": the voice finished its old sentence, never delegated; the open-turn handoff
  does not fire because the voice did reply). 16:18:06 a "Thanh toán" guest turn with no gate audio
  cut the QR sentence before "thẻ số 8". Full suite: 1033 passed; failures are the known 2 + 2
  greeting tests + flaky `test_kiosk_socket`. API restarted 16:45.

## Visual: lip reading on the GPU; microphone chain — 2026-11-20

- Lip opening (MediaPipe face landmarks, feeds the gate's `others_talking`) ran on the CPU on
  purpose (11 ms/face on a laptop). On the kiosk host: 9.7 ms/face CPU vs 1.8 ms GPU; three faces
  took 29 ms of a 34 ms camera frame. `LipReader(model, device=cfg.device)` now asks for CUDA
  (with `ort.preload_dlls()`, CPU fallback) and logs `[lips] face landmarks on …`; the track timing
  now includes lip reading (it was taken before, so the console hid it). Tests:
  `tests/infrastructure/test_lips.py::test_lips_run_on_the_gpu_when_the_service_runs_on_cuda`,
  `tests/application/test_pipeline.py::test_the_track_timing_includes_reading_the_lips`. Visual
  suite (`-k "not venv"`): 491 passed; 13 fail on this venv before and after (8 `test_ports`:
  `typing.get_protocol_members` needs Python 3.13; 5 async `test_mission_control` with no async
  plugin). `tests/test_imports.py` also sweeps `Visual/.venv` (17k cases), so a plain
  `pytest tests/` runs for more than 15 minutes. Visual restarted 16:16; live: lips on CUDA.
- Microphone (system, not the repo): the kiosk Chromium records `easyeffects_source` (Generalplus
  USB mic -> Easy Effects echo canceller + RNNoise). Gain 100% -> 70% (kept speech p90 −6 dBFS at
  100%, likely clipping). RNNoise was bypassed and then turned back on: without it the noise floor
  between words rose from −76/−89 to −33/−35 dBFS (shop music) and the gate caught word starts late
  in 74–95% of onsets (16–26% with it).
- Research: `docs/evals/target-speaker-vad-options-2026-11-20.md` (no personal/AV target-speaker
  VAD replaces the gate; FireRedChat pVAD worth an offline trial). Speed on this host
  (`output/pvad-bench-2026-11-20/`): 7.5 ms per 80 ms packet on one CPU core, 12.3 ms p99 with 16
  of 20 cores busy, never over 80 ms. Accuracy untested (needs echo and barge-in captures).

## Voice: repeat of an unheard answer swallowed a request; Codex left running after the guest — 2026-11-21

- Live 12:55 (thread `01a1fcac`): the guest asked for "hai cà phê sữa" three times, nothing reached
  the cart, the guest left at 12:56:48. Three causes (rollout + `.runtime/codex-home/logs_2.sqlite`):
  1. 12:56:01 the guest began a new request; the kiosk's "say the unheard answer again, call no tool"
     (`relay_unheard`) was sent 0.9 s later. `turn/start` on a thread with a running turn joins that
     turn (schema 0.167.2: "Ignored when this request steers an already-active turn"), so Codex only
     repeated the Matcha answer. Same pattern as the known 10:07:25 / 11-19 16:17:23 cases.
  2. 12:56:14–12:57:15 Codex's model call for the second request took 61 s (1 output token, no
     reasoning, no error logged): upstream slowness, not the kiosk. The open-turn handoff was sent on
     time (12:56:38); the session viewer shows it at 12:57:15, when Codex recorded it.
  3. After the session ended, Codex's turn called `kiosk_checkout`; the thread was unsubscribed, the
     call was never answered, and Codex polled `wait` every ~32 s (still running at 13:01).
- Fix 1 (committed `37d490c`): a new guest turn (`userTurn/started`) or a new Codex turn
  (`turn/started`) drops the unheard answer. Tests `test_a_guest_turn_that_has_just_started_drops_
  the_old_answer`, `test_a_codex_turn_started_after_the_answer_drops_it` (red, then green).
- Fix 2 (NOT committed: it sits inside another session's uncommitted thread naming/archive code in
  `codex_voice.py`): `CodexVoice` tracks each thread's running turn (`turn/started` /
  `turn/completed`) and `stop_voice` sends `turn/interrupt` first (as Esc in the Codex CLI);
  `end_call` (voice drop, same guest) does not. 5 tests in `tests/test_codex_threads.py`.
- Root suite: 1043 passed, 9 skipped, 1 xfailed, 13 collection errors; 4 failed (the 2 expired-data
  tests and the 2 greeting tests). Ruff clean. Deployed 13:19: API restarted (PID 239896; only
  `codex_voice.py` and `kiosk.py` of this fix changed since the 10:48 start), log clean, no guest.
  The orphan turn of 12:55 had already stopped at 13:01:37 (last rollout line). Not yet seen live.

## Visual: Light-ASD on TensorRT; would Rust speed up the voice stack? — 2026-11-21

- Rust question (user): measured, not ported. Python logic costs microseconds per 80 ms packet (gate
  core 2.5 µs, IPC json+base64 28 µs, Rust 5.4 µs for the same); the live on-time gate delay
  (13.7 ms p50) is mostly the ASD arrival age (~11 ms), and Light-ASD on the GPU was 7.7 ms of it.
  GIL: Visual holds it ~2.6 % of the time; TSE + TitaNet busy add a few ms to the packet loop's tail
  only. The hold rules delay a phrase's first packet (112 ms p50) but its last only 14 ms. Evidence:
  `output/voice-gate-rust-bench-2026-11-21/README.md` (git-ignored, with scripts).
- Light-ASD runs on TensorRT fp32 (user decision "dùng TensorRT"): `LightASD(tensorrt_cache=...)`,
  `Config.asd_tensorrt_cache`, kiosk `visual_worker.asd_tensorrt_cache` (engine in
  `.runtime/models/light_asd_trt/`; `TREND_ASD_TENSORRT=0` keeps the CUDA EP). Without TensorRT, or
  when ONNX Runtime drops it, it prints a warning and runs on the CUDA EP as before. Dependency
  `tensorrt-cu13-libs==10.16.1.11` (NVIDIA index) in `Visual/requirements.txt`, installed in
  `Visual/.venv` (Visual's torch/ORT are CUDA 13). First engine build ~33 s, then cached.
- Measured: 3.5 ms per window against 8.6 ms (CUDA EP). On the 4 staff ASD captures (189 075 bins):
  F1/precision/recall identical, max probability diff 0.0027 (TensorRT may use TF32, which the CUDA
  EP keeps off), at most 7 bins per capture cross a gate threshold (0.3/0.5/0.7). Evidence:
  `output/asd-tensorrt-2026-11-21/` (`result-official.jsonl`).
- Tests: 5 in `Visual/tests/infrastructure/test_active_speaker.py`, 1 in `test_pipeline.py`, config
  default, `tests/test_visual_worker_asd.py` (red, then green). Visual suite: 497 passed; 13 failures
  exist on a clean `HEAD` too (`typing.get_protocol_members` needs Python 3.13; no pytest-asyncio).
  `tests/test_imports.py` walks `Visual/.venv` (17 628 tests): run with `-k 'not venv'`.
- Deployed 15:11: Visual restarted (only these Visual files changed since its 07:01 start), log
  `[asd] Light-ASD on TensorrtExecutionProvider`, 29 fps. Not yet seen with a guest: the acceptance
  check is the on-time `delay_ms` of new decision logs against 13.7 / 25 ms (p50 / p90). Not committed.
- Live checks on the first guests, in order: `.runtime/kiosk-visual.log` has no `[asd] inference failed`
  (a first-inference failure would disable ASD until a Visual restart); new decision logs carry
  non-null `guest_asd`; then compare `delay_ms`. Rollback: `TREND_ASD_TENSORRT=0` in `.runtime/kiosk.env`
  (the launcher passes it to Visual), stop and start `--service visual`.
- Later the same day (user: focus on Audio/Visual): (1) `Audio` `VisionAudioBridge.wait_for_evidence`
  wakes on a pushed ASD window (`asyncio.Event` set in `_on_asd`) instead of its next 10 ms poll
  (`_EVIDENCE_POLL_SECS` stays for v1 Vision); test `test_a_pushed_asd_window_ends_the_wait_at_once`.
  First live session on TensorRT before this (15:22, 71 on-time packets): `delay_ms` p50 13.6, p90 14.6
  (was 13.7 / 25): the p50 waited on the poll. (2) Light-ASD's MFCC: python_speech_features 0.6's own
  steps with the filterbank/DCT built once, 1.27 -> 0.43 ms per window, max diff 4.7e-10; tests hold it
  to the library (the model manifest names that library). (3) MossFormer2: already fp16;
  `torch.compile` saves 13 % for 2-3.5 min of compilation per start, not adopted
  (`output/tse-speed-2026-11-21/README.md`). Audio's venv imports `~/Projects/jarvis/Audio/src`
  (editable install): run its tests with `PYTHONPATH=src`. Audio suite 310 passed, 4 skipped.
- Deployed 15:35: Visual and API restarted (the API also loaded another session's `invite.py`
  change, accepted by the user); `[asd] Light-ASD on TensorrtExecutionProvider`, camera link open,
  MossFormer2 loaded. Not committed.

## The QR sentence only through Codex's answer — 2026-11-21

- User decision ("chế cháo thì bỏ"): remove the kiosk's own QR speech (`say_qr`, 2026-11-10:
  `thread/realtime/appendSpeech` as soon as a payment tool returned `qr_reply`) and the stop of
  its repeat (`repeats_qr`/`stop_repeated_qr`, `QR_REPEAT_WINDOW`), which existed only because
  Codex's answer then said the same sentence again (11-17 review: 7 of 10 stops right, 3 cut an
  answer to a new guest question 6-17 s later). Now the guest hears the QR sentence once, when the
  voice says Codex's answer: about 2-3 s later than with `say_qr`.
- Change: `kiosk.py` (the speech task, its state, the repeat stop, the `qr_reply_spoken` flag, the
  relay's skip for the kiosk's own QR sentence), Codex `INSTRUCTIONS` no longer mention
  `qr_reply_spoken`; `ClaimGuard`'s pending-QR rule (11-17) is unchanged.
- Tests first (`tests/test_qr_speech.py`): 3 new failed (the kiosk still spoke, the repeat was
  stopped, the instruction was there), then passed; the 5 tests of the old behaviour removed.
  Related suites 161 passed; root suite 1043 passed, 9 skipped, 1 xfailed, the 4 known failures,
  13 collection errors; ruff clean.
- Deployed 18:57 (API restart, PID 467528), then 19:02 with the relay removal (PID 481079); only `kiosk.py` and `codex_voice.py` of this change
  and `Visual/.../light_asd.py` (Visual process, not reloaded) changed since 15:35. Not yet live.
- Then (user, same evening): the unheard-answer relay removed too (`relay_unheard`, `RELAY_WAIT`,
  `unheard`/`since_answer`/`relayed`, the `item/completed` handler and its forwarding,
  `claim_guard.said`/`heard`/`relay_turn`; this includes the uncommitted 2026-11-17 `heard` change
  and today's `37d490c` drop rules). 11-17 review: 20 of 55 relays real, 16 false, 19 unclear. A
  Codex answer the voice never says now stays unsaid until the guest asks again.
  `scripts/menu_knowledge_eval.py` adds `item/completed` to its own forwarded events. Tests first
  (`tests/test_unspoken_answer.py` rewritten: 3 new failed, then passed; `test_promising_to_look_is_a
  _promise` kept); root suite 1023 passed, 9 skipped, 1 xfailed, the 4 known failures, 13
  collection errors; ruff clean. Snapshots before both removals: `.runtime/snap-2026-11-21-layers/`,
  `.runtime/snap-2026-11-21-relay/`.

## Guests not heard: the NVIDIA driver did not load after a kernel update — 2026-11-23

- Symptom (user: "check microphone, talking not activity"): every session since 07:13 shows "khách
  nói 0 lần". Microphone fine: gate logs have VAD 0.95-1.0 and -37 to -15 dBFS on speech. But
  `guest_asd` is null on almost every packet, so every phrase left as `silenced_unconfirmed` or
  `silenced_hold_limit` (logs gate-101232-31, -101614-48, -101819-54).
- Cause: the machine rebooted at 07:13 into kernel 7.3.4; akmods failed to build akmod-nvidia
  615.71.09 for it (`os-interface.c`: `dmem_cgroup_register_region` int-to-pointer error,
  `/var/cache/akmods/nvidia/615.71.09-3-for-7.3.4-300.fc45.x86_64.failed.log`). No NVIDIA driver:
  `nvidia-smi` fails, `torch.cuda.is_available()` False, Visual logs `[asd] Light-ASD on
  CPUExecutionProvider` (~150 ms per window, beyond the 0.12 s ASD wait). TitaNet and MossFormer2
  in av_worker are on CPU too. Only kernel 7.2.15 has a built `kmod-nvidia`; no newer driver in
  RPM Fusion. Not changed in code. Fix needs root (boot 7.2.15); see the user's decision below.

## ClaimGuard no longer stops a result with no kiosk tool behind it — 2026-11-23

- Measured first: 29 stops in `kiosk-api.log` since 2026-11-04 (25 dated, the last 2026-11-16;
  none after the 11-17 QR fix), about 1 % of ~3,174 guest utterances. Of 8 classified in the 11-17
  audit, 3 right (e.g. "Mình đã nhận thanh toán" with no payment tool) and 5 wrong (true QR
  sentences, fixed 11-17); 17 never classified. User decision: remove it.
- Change: `kiosk.py` no longer calls `guard.reply` (delta and done paths); `ClaimGuard` loses `reply`,
  `flagged`, `blocked`, the pending-QR rule (`qr_ready`/`qr_paid`, `QR_SENTENCE`) and
  `UNBACKED_RESULT_NOTE`. Kept: the guest request and tool record (`guest`, `tool`, `backed`,
  `done`) for the promise takeover and spoken drinks on screen; the stop of an unverified "paid"
  claim (`stop_unbacked_result(UNVERIFIED_PAID_NOTE, payment=True)`, which still runs
  `kiosk_payment` through a Codex turn) and of a wrong pickup card.
- Tests first: `test_an_unbacked_result_is_no_longer_stopped`, `test_the_guard_no_longer_judges_reply_
  wording` failed, then passed. Removed the old-behaviour tests (reply unit tests, host stops, the
  QR-pending guard tests); request/tool tests now check `backed()`; the recovery tests (history,
  once per request, refused turn, keep-delegating note) now use the paid claim. Guard and QR suites
  48 passed; root suite 995 passed, 9 skipped, 1 xfailed, the 4 known failures, 13 collection
  errors; ruff clean. Snapshot before: `.runtime/snap-2026-11-23-claimguard/`.
- Deployed 11:02 (API restart, PID 29336; only `kiosk.py` and `claim_guard.py` changed since the
  10:38 start). Not yet live. Not committed.

## Notes to the voice after a kiosk turn removed; documented methods only — 2026-11-23

- User rule ("dùng pattern Codex/OpenAI thì làm, còn chế cháo thì bỏ"): replace the undocumented
  `thread/realtime/appendText` notes with documented app-server methods. Probe first
  (`output/inject-steer-probe-2026-11-23/`): a developer note sent with `thread/inject_items` was
  never seen by the realtime voice (0/3 knew a planted name, 3/3 with `appendText`); it reaches
  only Codex's thread history, as the docs say. `turn/steer` needs the live turn id (stale: -32600
  "no active turn to steer"); a second `turn/start` while a turn runs joins that turn (same id), so
  steer adds nothing for the kiosk. Docs (learn.chatgpt.com/docs/app-server) say nothing about
  `thread/realtime/*`, `initialItems` or delegation. Codex CLI updated itself to 0.171.0 on 11-22
  (realtime params unchanged, only with `generate-json-schema --experimental`).
- Changes (tests first, each red then green):
  - `paid_note` removed: if Codex refuses the paid-order turn, only the screen tells the guest.
  - Wrong pickup card: `wrong_card_note` → `wrong_card_turn`, a Codex turn whose answer the voice
    says. Check with the real Codex instructions (`output/wrong-card-turn-check-2026-11-23/`): 5/5
    right ("thẻ lấy nước đúng là số 4"; no card: "đơn này chưa có thẻ nhận nước").
  - Option (a): after the promise takeover and the open-turn hand-over, the kiosk starts its
    Codex turn and sends the voice no note (`open_turn_note` removed; `takeover_note` now only
    for the unverified-paid recovery, see below). Eval `output/note-removal-eval-2026-11-23/` (Codex answers a marker
    "món này hôm nay tạm hết", 26 runs per variant, read blind): invented results 0 vs 0, Codex's
    answer relayed within 12 s 26 vs 24 (two text runs without the note: one said only its
    promise, one only "chọn món khác"); a second delegation of the same request was NOT measured
    (text mode never delegates, the audio voice had delegated before the kiosk in 9/10, and a
    delegation joining the kiosk's running turn is invisible). Live check: after each
    `undelegated_promises`/`open_turn_handoffs` warning, look in the rollout for a second turn or a
    duplicate cart line. Lost: the wait phrase "bạn chờ em
    một chút nhé" (11/26 with the note). A first run with a bare "Dạ." answer showed 17 vs 5
    "invented" results, an artifact (the voice voiced Codex's bare yes).
  - Unverified "paid" claim: the note is KEPT. Paid rerun (8 runs per variant, Codex answers
    "Dạ, đơn này chưa thanh toán ạ.", 20 s): without the note the voice said "đơn đã thanh toán rồi"
    in 8/8 and relayed "chưa thanh toán" in 3/8 (5/8 ended with "lấy thẻ và nhận nước tại quầy");
    with it 8/8 relayed (1 said paid first, then corrected). Deployed at 13:25 without the note,
    restored 13:39 (no guest in between).
  - Still `appendText`: that paid note, its fallback when Codex refuses the turn
    (`UNVERIFIED_PAID_NOTE`), plus every other `thread/realtime/*` method (undocumented).
- Root suite 996 passed, 9 skipped, 1 xfailed, the 4 known failures, 13 collection errors (an
  earlier run also had the flaky `test_kiosk_socket.py`, passing on rerun); ruff clean. Snapshot before:
  `.runtime/snap-2026-11-23-notes/`. Eval scripts keep a copy of the removed note texts.
- Deployed 13:25 (PID 162860) and 13:39 (PID 183841, paid note restored); only `kiosk.py`,
  `claim_guard.py`, `session_notices.py` changed since the 11:02 start; no ERROR after start.
- First live session after the deploy (13:48-13:52, rollout `…01a20729…`): one open-turn hand-over
  (13:50:27, words heard "Sữa", the guest had said "Sữa Có trà sữa không"), no note sent. Codex
  asked back "món có sữa hay … trà sữa?"; the voice said it, the guest answered, and the voice
  delegated that new answer (13:50:39): no second turn for the same words, no duplicate cart line.
  14 Codex turns in the session (13 from the voice, 1 from the kiosk). The session list shows
  "khách nói 0 lần" for it although the guest spoke many times (not investigated). Not yet live with a
  guest. Not committed.

## Codex setup: rules file, unused Codex features off, project never trusted — 2026-11-23

- Spec `docs/superpowers/specs/2026-11-23-kiosk-agent-official-setup-design.md` (Part 1), plan
  `docs/superpowers/plans/2026-11-23-kiosk-agents-md.md`, native execution. User rule refined:
  anything Codex itself provides is acceptable, even experimental or undocumented; only kiosk
  home-made layers are removed (memory `codex-own-features-ok`).
- The service rules moved byte for byte to `trendcoffee/kiosk_agents.md` (`codex_voice.INSTRUCTIONS`
  reads it), plus one RESULTS sentence: print a kiosk tool's whole result with `text(r)`, never only
  `r.content` (with the multi-agent block gone Codex printed only `r.content` text in 15 of 76 exec
  scripts; `kiosk_checkout`'s content holds only the QR image, so it answered "chưa có mã QR").
- Codex features the guest never uses, off: `-c agents.enabled=false` (documented; drops the
  collaboration tools and the 2,700-char multi-agent block, −1,784 input tokens per call),
  `--disable goals` (−616), `--disable sleep_tool`. Evidence `output/multi-agent-block-2026-11-23/`.
- Gate `output/agents-md-gate-2026-11-23/` (scratch homes; ordering flow, swap, 7 menu questions;
  69 checks, 3 repeats each): yesterday's setup 69/69, ordering turn 4.78 s, menu 5.96-6.54 s;
  **deployed setup 69/69, 4.13 s per ordering turn (−14 %), 5.96 s per menu question (−9 %)**.
  Not adopted: rules in the kiosk home's AGENTS.md (a user message: 67/69, a placed-order rule
  missed) and documented-keys-only thread/start (`config` placement, menu via
  `thread/inject_items`: 68/69, 4.52 s). Both stay selectable (`TREND_CODEX_RULES`), default
  `developer`. `thread/inject_items` does not reach the realtime voice
  (`output/inject-steer-probe-2026-11-23/`).
- Found and fixed: since 2026-11-17 the kiosk home trusted the repo (`config.toml`, likely an
  interactive `codex` run), so 302 guest threads listed the repo's `.codex` MCP server
  (`mcp__trendcoffee`: create_guest_session, checkout_order …; its process runs an invoice worker).
  No guest called it; 17 calls came from my 12:32-13:10 eval threads (5× `create_guest_session` made
  sessions in the live DB). The kiosk now forces `-c projects={"<repo>"={trust_level="untrusted"}}`
  (the dotted form had no effect). `output/kiosk-trust-2026-11-23/`.
- The menu drafter runs in `.runtime/codex-home-drafter` (no guest rules); only the kiosk API
  (`manage_home=True`) or a caller naming its own home changes a home's AGENTS.md.
- Tests first throughout (`tests/test_kiosk_agents.py` 23 tests, refresh/av/menu/prepared tests
  updated); root suite 1020 passed, 9 skipped, 1 xfailed, the 4 known failures, 13 collection
  errors; ruff clean. Final review (fresh reviewer): no Critical; 2 Important fixed; minors in the
  ledger `.superpowers/sdd/2026-11-23-kiosk-agents-md/progress.md` (git-ignored).
- Deployed 16:17 (API restart, PID 346832; `codex_voice.py`, `kiosk.py`, `kiosk_agents.md`
  changed since the 13:39 start); app-server argv carries the new flags; no ERROR after start.
  Not yet live with a guest. Not committed: `trendcoffee/kiosk_agents.md` is untracked and must be
  committed together with `codex_voice.py`.
- Seen at deploy, not changed: a `trendcoffee mcp` (pid 317844, invoice worker) started 16:03 by
  an interactive `codex` (home `~/.codex`) in the repo, beside the API's own worker (the
  2026-11-04 duplicate-worker risk).
- 16:28 live session (first guest after the deploy): long waits. Causes (API log, rollout
  `…16-28-14…`): 4 replies not played ("reply audio arrived … while the speaker was stopped";
  16 such in the 13:39-16:17 run, so not new) — the guest's "Mang đi" got no audible answer and was
  repeated 24 s later; the voice said "Dạ, em ghi nhận ạ" without delegating, and the promise
  takeover skips a 2-word request. The "+8 s" from Codex's answer to the Trend line is the line's
  end time; the voice got the answer 1 s after Codex and spoke ~2 s after.
- Rolled back the 3 flags at 16:35 (PID 360302) as a precaution; then measured
  (`output/voice-delegation-flags-2026-11-23/`): voice delegated 5/6 (before), 5/6 (deploy),
  6/6 (rollback): the flags did not cause it. Re-enabling them waits for the user.

## Speaker: hold Trend only when the guest cut it off; Codex switches back on — 2026-11-23

- Design `docs/superpowers/specs/2026-11-23-speaker-hold-only-on-barge-in-design.md` (user chose
  (b′)). Cause of the 16:28 waits: the guest spoke after Trend finished, yet every guest turn
  stopped the server speaker and muted the browser until `assistantTurn/started`, which came after
  each short reply ("Dạ, em ghi nhận mang đi ạ.") had played: 4/4 lost, 16 in the 13:39-16:17 run.
- Measured first (`output/barge-in-speaker-2026-11-23/`, native voice, 5 barge-ins): Codex keeps
  sending the cut sentence 1-3 s in 3/5, often under the same turn id as its next reply, so option
  (a) "never hold" would let Trend talk over the guest. Kept the hold for that case only.
- Change: `SpeakerTrack.flush()` (drop the queue, hold nothing); `kiosk.py` on
  `userTurn/started` holds (`interrupt`) only when Trend is playing, audio is queued or a reply is
  still streaming, else `flush`; `voice_turn` carries `hold`; the kiosk's own stops (unverified
  paid, wrong card) send `hold=True`. Frontend `voiceTurn.ts` `voiceTurnAction`: `hold: false` →
  `player.stop()` (no mute), otherwise `interrupt()` (an older server keeps today's behaviour).
- Tests first: `tests/test_speaker_hold.py` (4), `test_flush_drops_queued_speech_without_holding_
  the_next_reply`, `frontend/src/voiceTurn.test.ts` (4) red then green; `test_reply_resume` and the
  stopped-speaker log test updated to the new rule. Root suite 1025 passed (known failures only),
  ruff clean; frontend 87 tests, typecheck, lint, format, build.
- Codex switches `agents.enabled=false`, `--disable goals`, `--disable sleep_tool` back on (user),
  cleared by `output/voice-delegation-flags-2026-11-23/`.
- Deployed 16:57 (frontend build, API restart PID 391184; `speaker.py`, `kiosk.py`,
  `codex_voice.py` changed since 16:35); no ERROR after start. Not yet live with a guest. Not
  committed. Live check: no "reply audio arrived … while the speaker was stopped" after a guest
  turn that cut nothing.
- Short answers (`output/short-answer-delegation-2026-11-23/`): neither Codex's
  `delegationAckFiller: false` nor short-answer examples in VOICE_CONTEXT made the voice delegate
  more (7/12, 7/12, 6/12). No Codex setting covers it; next: the takeover for 1-2-word answers.

## A guest who only names an item orders it — 2026-11-24

- Live 08:38: "Tiramisu choco" got "… có rượu rum ạ. Bạn muốn gọi món này không?" and an empty
  cart; the drink was held only after the next turn, 11 s later. User: hold it, never ask that,
  for every item, with no item names in the rule.
- `trendcoffee/kiosk_agents.md` ORDERING: any menu item the guest just names, with or without a
  quantity, orders it (held now, never "do you want to order it"); only a question about an item
  is advice-only. User, same day: item knowledge is for choosing, filtering and finding items, so
  ingredients (alcohol included) are said only when the guest asks about them, never when
  suggesting or adding an item (replaces "say alcohol when suggesting or describing"); alcohol is
  still never suggested to a child or a guest avoiding it.
- Eval `output/bare-name-order-2026-11-24/`: before 6/12; final rules 23/24 over eight cases
  (seven items incl. a quantity, a pizza, the three with alcohol, a suggestion; no ingredient
  named; "có rượu không" still answered). Each miss is an eval artifact: its service has no menu
  knowledge, so "Tiramisu choco" is a `partial` match needing clarification (live: `alias`).
  Turns ~6-7 s. `tests/test_kiosk_agents.py` + `test_menu_reasoning.py` 28 passed.
- Deployed 09:00 (first wording) and 09:08 (final, API PID 77127; only `kiosk_agents.md` changed).
  Not committed.

## A short answer after a promise goes to Codex — 2026-11-24

- User chose option C, "based on Codex/OpenAI features". Short answers ("Có" to pay) were lost
  when the voice promised without delegating (8 since 11-14; no Codex setting helps:
  `output/short-answer-delegation-2026-11-23/`).
- `ClaimGuard.guest` also records the guest's last turn of any length (`said_text`/`said_at`);
  the request (≥3 words) is unchanged. `CodexVoice.running_turn(thread)` reports the turn Codex's
  own `turn/started`/`turn/completed` events mark as running.
- `kiosk.py` `take_over_promise`: after a promise and 3 s, a short answer newer than the request
  is handed over with Codex's `turn/start` (`recovery_turn`: the words plus the 6 recent lines),
  unless a Codex turn started or a tool ran since it (the request's tool does not count), or a
  Codex turn ran when it was said or runs now (a `turn/start` then joins that turn,
  `output/inject-steer-probe-2026-11-23/`). Turns of ≥3 words are handled as before.
- Tests first (`tests/test_claim_guard.py`, 6): 3 red then green; 3 guards passed before and fail
  when the running-turn checks are removed. Root suite 1029 passed, 6 failed: the two known, and
  4 not from this change: two greeting tests expect "Chào bạn" (the greeting now says "Trend xin
  chào bạn!"), and two `test_voice_checkout` word caps (<1540/<1550) that `kiosk_agents.md` now
  exceeds (1594 words, since this morning's ordering rule). Ruff clean. User then chose to raise
  both caps to <1650 (`tests/test_voice_checkout.py`, 26 passed).
- Deployed 09:31 (API PID 108955; only `claim_guard.py`, `codex_voice.py`, `kiosk.py` changed
  since 09:08); no ERROR after start. Not committed. Live check: "Trend promised … the kiosk runs
  the request" after a 1-2 word guest answer, and the Codex turn text quoting it.

## Face-ID: greet a consenting returning guest by name — 2026-11-25

- Design `docs/superpowers/specs/2026-11-25-face-id-design.md` (approved; approach A′), plan
  `docs/superpowers/plans/2026-11-25-face-id.md` (native execution; ledger
  `.superpowers/sdd/2026-11-25-face-id/progress.md`). User decisions: recognition only (no liveness
  gate), accuracy over licence, consent after an order (voice + screen card, asked again each
  visit), everyone treated the same, data only from the internet (no kiosk recording).
- Bake-off `output/face-id-bakeoff-2026-11-25/results.md` (LFW + CPLFW + C920-like degradation;
  1:N with 300 regulars, 5,000 strangers): today's embedder, unaligned, named 9 % of regulars at
  zero wrong names; five-point alignment alone lifted it to 81-95 %. Chosen: InsightFace
  `buffalo_l` w600k_r50 + SCRFD 10G: LFW 99.7 %, CPLFW 95.0 %, 97.5 % of regulars named at the
  user's threshold 0.50 (margin 0.03), 98-99 % under simulated distance/webcam/dark/side light;
  4.3 ms detection + 4.5 ms per face. One LFW pair (Flor_Montulo/Nora_Bendijo, 0.635) looks like a
  label error; next highest impostor: Serena/Venus Williams 0.423. In-session resume 0.45.
- Visual: `align.py` (ArcFace template), `FaceEmbedder.extract(..., landmarks)`, ByteTrack keeps a
  lost face's gallery ≤ 30 s and gives the old id back above 0.45 (`resumes` in the console),
  `face_embedding` / `face_forget` only for the socket that owns the video, C920 only.
- Kiosk: `face_id.py` (AES-GCM names/templates, ≤ 5 templates, dedupe, usual items from linked
  orders, forget, 365-day expiry), tables `face_profiles/face_templates/face_orders`;
  recognition at session open (≤ 0.3 s, never slower), a `known_guest_turn` Codex turn after the
  greeting clip; `face_id_offer` after checkout (once per session), tool `kiosk_face_id`
  (propose_name/forget), commands `face_id_consent` (same face as at open) / `face_id_forget`,
  FACE-ID rule in `kiosk_agents.md` (word cap now < 1700), `scripts/face_id.py` for staff,
  counters `face_matches/face_unknown/face_enrolled/face_forgotten`. `TREND_FACE_ID=0` turns it
  off. Screen: `FaceIdConsent` card and **Quên tôi** (`src/faceId.ts`).
- Tests: root 1068 passed (known failures only + flaky `test_kiosk_socket`), Visual face suites
  291 passed (pre-existing: `test_ports` needs Python 3.13, `test_mission_control` needs
  pytest-asyncio), frontend 95 tests, typecheck, lint, format, build.
- Deployed 13:15-13:16 (frontend build, Visual PID 319562 with the new models, API PID 319075);
  Visual link open 13:16:01, no ERROR. `Visual/models/face_recognition_w600k_r50.onnx` (174 MB)
  and `scrfd_10g.onnx` are not in git. Not committed. Not yet live with a guest. Live checks: a
  consent after an order, a named greeting on the next visit, a forget; face (`resumes`) vs
  distance (`rebind`) counts, for the user's later choice on removing the distance fallback.
- Final review (fresh reviewer): no Critical. Fixed the same day, test-first: orders placed by a
  recognised guest now link to the profile; the session's face data is dropped at `end()`;
  decrypted templates are cached and scored with `math.sumprod` (1,000 profiles < 0.1 s), late
  matches counted as `face_late`; ByteTrack `appearance_floor` 0.2 stops another face from keeping
  the guest's id inside `track_buffer` (CPLFW buffalo_l: 8 % of extreme-pose same-person pairs
  below 0.2, 97.6 % of different-person pairs); the consent card now says the name and usual items
  go to Trend's AI assistant (only the face numbers stay on the kiosk). Root 1074 passed (known
  failures only), Visual 300 passed, frontend 95. Redeployed 13:31 (Visual 343819, API 343859).
  User 2026-11-25: "Quên tôi" keeps the Codex rollouts as they are (no redaction); Codex memories are off and each guest gets a new thread, so it never reaches a later conversation; the name stays only as stored text in
  rollouts (`.runtime/codex-home`). Deferred minors in the ledger.
- Live 13:47 and 13:50: the guest was recognised and greeted by name (Kiosk notice in the
  rollout), but "Quên tôi" was invisible: it sat under `.checkout-dock` (z-index 1001). Now
  `.face-id-forget` sits above the dock (z-index 1005), the consent card too; layering tests
  first; frontend rebuilt (the kiosk page needs a reload). Then moved into the top bar as a
  member chip (yellow initial circle, grey name, red "Quên tôi" under it, before the cart bucket);
  frontend 102 tests; sized to the cart bucket (avatar 30px, name 15px, Quên tôi 10px).
- Paused by the user 15:01 (API PID 415689): greeting by name with usual items, the consent card
  and "Quên tôi" are off unless `TREND_FACE_ID=1`; only the in-session re-identification in Visual
  stays (a face that returns within 30 s keeps its id above 0.45; another face in the box below
  0.2 gets a new id; the distance rebind is the fallback). The 2 stored profiles are kept; the
  FACE-ID rule and `kiosk_face_id` tool stay but never fire without a profile store.
- Live check 15:16-15:23: Visual resumes +4, one kiosk distance rebind (51 -> 52, 15:20:39). To tell a
  missed resume from a stranger, each new id now prints one numbers-only line in the Visual log:
  `[track] HH:MM:SS new face id=.. resumed=yes|no lost=<id> cos=.. after=..s kept=<id> cos=.. unseen=..f`
  (`ByteTrack.take_new_faces`); compare with the API's `Kiosk guest found again` lines. Visual restarted
  15:56 (PID 471477). The 9 Visual `ERROR` lines since 13:31 were kiosk page reloads and the API restart.

## Merchant: the kiosk signs in as its staff account "NV kiosk" — 2026-11-26

- Owner goal: the kiosk agent (Codex) sells and serves as the shop's staff account "NV kiosk"
  (role WAITER, branch `ba9355f797`). API discovery, read-only first and then owner-approved writes,
  is in `docs/research/trendcoffee-system-api.md`. Facts that shape the code (live, 2026-11-26):
  `POST /auth/login {phonenumber, password}` gives a 1 h Bearer JWT; a staff order is `POST /orders`
  with `owner`/`approvalBy` = the staff slug (from `/auth/profile`); `/payment/initiate/public`
  refuses a staff order ("Initiate public payment denied"), while the staff `/payment/initiate` pays
  staff and guest orders alike; the public `GET /orders/{slug}` (QR, `chefOrders[].status`) and
  `/invoice/export/public` work for staff orders; an unpaid order makes no chef ticket or print.
  Every live test order was deleted again.
- `merchant.py`: `StaffLogin` signs in lazily, renews the token 120 s before its `exp`, renews once
  on a 401 and repeats the call, and falls back to the public routes for 60 s after a failed sign-in.
  The password and tokens are never logged. `create` and `initiate` use the staff routes when signed
  in. Settings: `TREND_MERCHANT_PHONE` + `TREND_MERCHANT_PASSWORD` in `.runtime/kiosk.env`; without
  them the kiosk keeps the public routes. Tests: `tests/test_merchant_staff.py` (8); the existing
  merchant/checkout tests still pass (166). The new client was checked live (create → initiate →
  QR, then deleted). API restarted 14:16 (PID 267572).
- Not yet done: Codex tools for customer lookup by phone (points), vouchers for a cart and drink
  progress. Codex must never hold the token: the account can delete orders and read every customer.
  The password was shared in chat, so the owner should change it and update `kiosk.env`.

## Kiosk: member, points and Xu payment — 2026-11-26

- Owner goal: Trend serves like the counter staff: a guest may give a Trend account phone, earn and
  spend points, and pay by VietQR or Xu; Trend can suggest best sellers. Design, live facts and live
  results: `docs/superpowers/specs/2026-11-26-kiosk-loyalty-xu-design.md`; flow:
  `docs/workflows/merchant-checkout.md` ("Member, points and Xu"). Built uncommitted in the main tree.
- Member: by spoken phone (`kiosk_customer`) or the on-screen keypad before ordering; exact 10-digit
  match; label = given name or "Thành viên ···NNN". The phone is never shown or logged (merchant error
  bodies and the Rust monitor mask it). The order is placed under the member (owner), so points (5 % of
  the subtotal) are credited on payment. No account creation.
- Points: chosen before the QR (`kiosk_points`, cart control), 1 point = 1 đ, capped at
  min(balance, total − 1,000 đ); no hidden voucher with points. Method: VietQR (default) or Xu QR
  (`method` on `kiosk_checkout`/`kiosk_payment`; the guest scans it signed in to Trend, "Quét QR trả bằng
  xu"). After a QR only Xu → VietQR is allowed, never a second VietQR.
- A merchant order that vanishes ("Order not found") becomes `cancelled` and polling stops (closes the
  open poller-never-stops item).
- Suggestions: `kiosk_menu sort=best_sellers` (POS top-sell, 7 days) and a member's usual items. Not
  built: vouchers, promotions, chef/drink status, stock.
- Agent guidance lives in the tool descriptions (new `kiosk_customer`, `kiosk_points`, `method`,
  `sort=best_sellers`); `kiosk_agents.md` stays within the 1700-word cap (1680).
- Tests (new): `tests/test_merchant_loyalty.py` (19), `tests/test_service_loyalty.py` (27),
  `tests/test_kiosk_loyalty.py` (18), frontend `MemberKeypad.test.tsx`, `PayMethodSwitch.test.tsx`,
  `PaymentQr.test.tsx` (vitest 122 pass); Rust monitor 55 pass. Not yet committed.
- Open (deferred minors in the build ledger): a lost switch can stay `switch_pending`; the loyalty
  block sits at the bottom of the Cart sidebar (visual check pending).

## Kiosk: a question how to pay never picks the method — 2026-11-27
- Live 09:10 and 09:11: the guest asked "thanh toán như thế nào"; Codex placed the order at once,
  once with Xu (no member, the guest never named Xu) and once with VietQR. Cause: the
  `kiosk_checkout`/`kiosk_payment` method text said "use method=xu when the guest asks how to pay"
  (the spec says *offer*), and the "a request to pay is itself the yes" rule counted the question as
  a yes.
- Fix: the method is only the way the guest chose. A question how to pay places nothing: hold and
  answer 'Dạ, bạn có thể quét mã VietQR bằng app ngân hàng, hoặc trả bằng Xu trong app Trend ạ.
  Bạn chọn cách nào ạ?'; a plain yes keeps VietQR. Rules file 1690 words (< 1700). Tests:
  `test_voice_checkout.py` + `test_kiosk_loyalty.py` 52 pass. API restarted (PID 65062).
- Also 2026-11-27: the printed invoice no longer carries the "AI ORDER, QUY KHACH..." line
  (`printer.py`); the POS order description keeps its AI ORDER text.
- Then (user: how does a guest know the ways to pay?): the pay question itself names both, e.g.
  'Bạn thanh toán luôn bằng VietQR qua app ngân hàng hay bằng Xu trong app Trend ạ?'; 'VietQR'/'Xu'
  count as the yes. The duplicate "Never read a phone number back" left the rules file (it stays in
  kiosk_customer) to keep it at 1696 words. API restarted (PID 70208).
- Open: live replay of "thanh toán như thế nào" (no unheld kiosk_checkout after the question).

## Kiosk vouchers: group voucher by phone, typed code, points + voucher — 2026-11-27
- Spec `docs/superpowers/specs/2026-11-27-kiosk-vouchers-design.md` (owner approved; live facts:
  POS applies voucher first then points; all live vouchers need a member-owned order), plan
  `docs/superpowers/plans/2026-11-27-kiosk-vouchers.md`, workflow `docs/workflows/merchant-checkout.md`
  "Vouchers". Owner decisions: phone alone unlocks group vouchers (A); the guest types codes; the
  guest can turn a voucher off/on or choose another; hidden voucher stays (configurable).
- Built task by task with a reviewer each (merchant.py, service.py, kiosk.py + `kiosk_voucher`,
  screen `VoucherBlock`), then a whole-change review and an owner-approved fix wave (3 rounds) that
  added the "never more than told" guard (`total_changed`), Vietnamese POS reasons, an 8 s validate
  timeout (live validate median 1.8 s, max 3.6 s), a 15 s retry pause, `TREND_GROUP_VOUCHERS`.
- Tests: root 1259 passed + the 4 known failures, 13 collection errors; frontend 147; ruff clean.
  New: `tests/test_merchant_vouchers.py`, `test_service_vouchers.py`, `test_kiosk_vouchers.py`,
  `frontend/src/components/VoucherBlock.test.tsx`. Not committed.
- Live, read-only or deleted test orders (owner's test account): private voucher + 1,000 points on
  a staff order → 35,000 → 31,500 → 30,500; a deleted unpaid order gives its voucher use back.
- Deployed: frontend built, API restarted (PID 349903), health ok, no log errors.
- Task 0 passed 13:31: the test account is in the VIP group; a staff-route order with VIP20%TC gave
  35,000 → 28,000, with 1,000 points 27,000; deleted unpaid, use and points back.
- Open: paid acceptance order; whether a POS-dropped unpaid order returns its voucher use. Pre-existing
  (phase 2): if a member/points do not attach at create, the order is placed at full price after
  Trend said the points total (Trend is told to say points were not used).
- Live 13:41–13:44 (owner, test account in VIP): VIP20%TC applied, POS 35,000 → 28,000 and 40,000 →
  32,000 matched the QR; no order paid, no points used. Found: (1) Codex had the voucher in the hold
  result but never told the guest → `kiosk_checkout` description now says to announce a new voucher
  once ('Bạn được giảm <percent> % theo ưu đãi <title>, còn <payableVnd> đồng.'), test added, API
  restarted 13:5x (PID 366258); (2) a create that timed out (5.3 s, merchant_unreachable) still
  created the order on the POS with the voucher (pre-existing uncertain-create gap, now holds a
  voucher use); (3) the 13:41 Xu order carried no voucher, cause not yet found. The 4 unpaid test
  orders were deleted at the owner's request; VIP uses back to 3,699.
- 14:15 (owner): a member who typed the phone and said "thanh toán" got the order at once (no points
  offer, no voucher sentence, no method question). Owner chose a hold: on the voice path the first
  "pay" of a member with points and no points decision returns `points_offer` (nothing placed, one
  offer per guest session; touch pay never held); Trend says the voucher, offers the points and asks
  VietQR/Xu in one reply. `tests/test_kiosk_points_offer.py` (11), reviewed. The owner's real test
  phone was found in the phase-2 tests/plan/Rust monitor (uncommitted) and replaced by fake numbers.
  API restarted 14:5x (PID 455209) at the owner's word, which also loads another session's
  uncommitted Xu-QR-token work in merchant.py/service.py; root suite 1306 passed + the 4 known.

## Kiosk camera QR: member ID QR, Xu by the guest's QR, scan dialog with live camera — 2026-11-27

Specs: [camera QR](superpowers/specs/2026-11-27-kiosk-camera-qr-design.md),
[scan dialog](superpowers/specs/2026-11-27-kiosk-qr-scan-preview-design.md). Plans in `superpowers/plans/` (same names).

- The kiosk has no reader; the C920 reads QR codes with `zxing-cpp` on Visual's 640×480 frames, only while the
  kiosk asks (`qr_scan`), and only for the kiosk's own socket. Spike: 179/184 reads at 640×480 (~1 ms); OpenCV
  `QRCodeDetector` read far fewer. 640×480 is enough at 20–40 cm; 1080p (A') stays a fallback.
- "Tích điểm" opens "Quét QR để tìm thành viên" (tabs Mã QR / Số điện thoại) with a live mirrored camera picture;
  the member ID QR ("Mã QR của tôi", the slug) attaches the member like a phone number.
- A member's Xu order on the C920 waits for the guest's own "Thanh toán bằng Xu" QR and is paid with
  `pointPaymentType:"self"`. Live: SELF works for NV kiosk only on an order owned by the token's user (else 160205
  "QR token does not belong to the order owner"); payment is final when initiate returns. A Xu order without a
  member keeps the shop Xu QR; "Không quét được? Hiện mã của quán" is the fallback.
- Money safety: one SELF attempt at a time (DB claim), a tried token is never sent again, and after a lost or
  unclear answer nothing pays again before a read shows the order unpaid (≥30 s). No slug or token in logs.
- Live 2026-11-27: two member Xu orders paid by camera (invoices printed); scan dialog checked; V4: track loop
  15.0 ms with the dialog open vs 15.2 ms closed. 21,000 đ (verification) + 11,097 đ (live) of the owner's Xu spent.
- Known limits: "Camera thiết bị này" has no camera QR; printed membership cards and RFID are not supported; far
  distances (>40 cm) untested; a used token sent to a new order (V3a) untested; the shop-QR fallback not run live.
- Not committed (shared working tree). Files of this work include `frontend/src/useKioskVoice.ts` (`code`, `jpeg`
  on `KioskEvent`), `frontend/src/qrHints.test.ts`, `frontend/src/components/KeypadPad.tsx`, `QrScanDialog.tsx`,
  `CameraPreview.tsx`, `qrPreview.ts`, `Visual/application/read_qr.py`, `Visual/infrastructure/qr/`.

## Hidden voucher: TestAI2611, and staff set the code in Settings → Kiosk — 2026-11-28

- User request: hidden voucher code `TestAI` → `TestAI2611`, and a Settings screen to set/edit it.
  Public POS read: `TestAI` inactive, 0 uses left (the hidden voucher had been giving nothing);
  `TestAI2611` active, `percent_order` 10 %, 1000 uses, 2026-11-26 to 2026-12-31, no identity
  check, VietQR and Xu allowed; all 87 menu items are among its products; `hidden_voucher()` on a
  sample cart gives 10 %. `HIDDEN_VOUCHER_CODE = "TestAI2611"` (`merchant.py`).
- Settings → Kiosk → "Voucher ẩn" (owner's choice: the code shows only after the staff code, since
  anyone with it can use the voucher in the Trend app). `trendcoffee/hidden_voucher.py`, staff-only
  `GET`/`PUT /api/kiosk/voucher`; saved in `.runtime/kiosk-voucher.json` (0600), which wins over
  `TREND_HIDDEN_VOUCHER_CODE` and the built-in code; empty = off. A save asks the POS first: unknown
  code → `voucher_not_found`, nothing saved. The POS lookup ignores case (`testai2611` answers
  `TestAI2611`) but `hidden_voucher()` needs the exact code, so the POS spelling is saved. The line
  under the field says if it applies or why not. Code never logged.
- Fixed with it: the offer cache is keyed by code (a change applies at once, never the old offer),
  and the lookup quotes the code and hides it from rejection logs.
- Tests: `tests/test_hidden_voucher_setting.py` (28), two default-code asserts updated; root 1408
  passed + the 4 known failures, 13 collection errors; frontend 197 (`hiddenVoucher.test.ts`,
  `HiddenVoucherField.test.tsx`); ruff, typecheck, oxlint, prettier clean. Headless Chromium on a
  separate API (port 18080, own DB): field disabled until the staff code, then `TestAI2611` with
  "Đang áp dụng: giảm 10 %, còn 1000 lượt, đến 31/12/2026."; an unknown code refused; `testai2611`
  saved as `TestAI2611`.
- Deployed: frontend built, API restarted (PID 156788); live `GET /api/kiosk/voucher` → 403 without
  the staff code, `TestAI2611` with it; no saved file yet (the built-in code is in use). Not committed.
- Note: the MCP server (`trendcoffee mcp`) also loads the saved code. The on-screen keyboard covers
  the Save button while a Settings field has focus (as before): tap outside it (e.g. the dialog
  title) to close it, then tap Lưu; a physical Enter in the field also saves. Pages open before
  the build keep the old bundle (no auto-reload): reload the kiosk and Katana browsers.
- Live effect: from this restart every eligible kiosk order gets the hidden 10 % (the QR amount is
  lower than the listed total), as before TestAI ran out. Acceptance still open: the first real
  order (e.g. 35,000 → 31,500 on the POS).

## Guest presence: the session holds while the camera reads a QR; leave 3 s — 2026-11-28

- User goal: optimise the presence decision ("khách đã đi") when the face is covered. Live false
  ends earlier the same day: 09:24:00 (the same track 45 re-entered 2 s later) and 09:28:30 (ended
  during a guest turn, re-greeted 3 s later).
- Evidence (passive recorder of Visual's 5 Hz presence stream, 11:34–14:33; replaying the real
  `PresencePolicy` reproduced every live enter, rebind and leave to the second): the closest calls
  had the face gone and under 0.5 s left: 11:40:35 and 12:33:34/37 during a Xu QR at the camera
  (absent 1.6 s, 2.0 s, 1.8 s of 2.0 s; the phone hid face and body, the body read 4.5–6 m), and
  12:47:07 in a staff motion test (leaning, absent 2.0 s of 2.0 s; the body read 0.67–0.74 m).
  Staff motion test 12:46–12:48 (turn, lean, bow, phone, phone on the lens, step back, walk off): no
  false end; Face-ID resumed 6 of 10 returns (misses at cos 0.23–0.42).
- Variants replayed (spec table): leave 2.5/3 s, body or rebind up to 1.0 m, a longer hold unless
  the body is far (fooled by the phone), Face-ID resume at 0.35–0.40 (no change: the risky moments
  have no face at all). Owner's pick: hold while scanning, and leave 3 s.
- Change: `PresencePolicy.set_scanning(on, now)`, `scanning`, `SCAN_LEAVE_SECONDS` 10 s (never
  shorter than `leave_seconds`); scanning off while the guest is hidden restarts the absence clock;
  `diagnostics()["scanning"]`; log line `Kiosk guest kept during a QR scan (absent N s) at
  HH:MM:SS` once per absence. `InteractionHost._sync_qr_scan` sets it from `_qr_purpose()` before
  its early returns. `leave_seconds` 2.0 -> 3.0 through `PUT /api/kiosk/timing` (applied 15:06).
  Spec `docs/superpowers/specs/2026-11-28-kiosk-presence-qr-hold-design.md`, plan
  `docs/superpowers/plans/2026-11-28-kiosk-presence-qr-hold.md`.
- Tests first: `tests/test_presence_scan.py` (11: 9 policy, 2 host; each failed, then passed). Root
  suite 1434 passed, 9 skipped, 1 xfailed, the 4 known failures, 13 collection errors; ruff clean.
  Replay of the day with the new code: the closest call has 0.99 s left (was -0.01 s); every real
  departure ends 1.0 s later; the QR absences count against 10 s.
- Final review (fresh reviewer): no Critical or Important. Fixed: a scan that blinks off and on
  (a Visual reconnect, a C920 that comes and goes) restarted the absence clock each time, so a
  guest who left during a Xu wait could hold the session until `session_limit_seconds`; now one
  restart per absence. Deferred minors in the plan's ledger (`.superpowers/sdd/`, git-ignored).
- Applied 15:06 and, with the fix, 15:17 by restarting only the API (PID 370845; kiosk
  controller re-attached 15:17:17; `leave_seconds` 3.0 kept).
- Live 15:18:33-15:19:09 (staff, presence recorder): Xu paid by the guest's own QR at the camera
  (15:18:59) with the face seen the whole time, so the hold was not needed and no log line came;
  the guest then walked off (body 6-8 m) and the session ended 3.0 s after the face left
  (15:19:06.4 -> 15:19:09.4): leave 3 s seen live. The hold itself is not yet seen live (a
  phone that hides the face for over 3 s).

## Trend opens the Tích điểm sign-in by voice (`kiosk_scan`) — 2026-11-30

- Owner goal: Trend serves like counter staff; on "tôi là thành viên / tích điểm / đăng nhập" it
  opens the ĐĂNG NHẬP dialog (camera QR + phone keypad) itself and guides points, voucher and
  VietQR/Xu. Spec `docs/superpowers/specs/2026-11-30-kiosk-agent-member-scan-design.md`, plan
  `docs/superpowers/plans/2026-11-30-kiosk-agent-member-scan.md` (part 1 of 3; kiosk-only skills
  and offline-learned, filtered Codex memories follow, each after a probe).
- New tool `kiosk_scan(open|close)`; the host owns `member_dialog` (snapshot `memberDialog`),
  shared with the touch `member_scan`. Owner: open only when the guest mentions membership; the
  dialog stays open until bỏ / tap close / member attached / order placed / guest gone (the 60 s
  timeout is gone). No camera: it still opens for the keypad (`camera=false`). `already_member`
  returns the snapshot (label, points). `kiosk_customer` now points to `kiosk_scan`.
  Screen: the cart view is shown when the host opens it (the keypad lives in the cart) and the
  loyalty block shows on an empty cart while the dialog is open or a member is attached; a host
  change is never sent back (no echo loop). A member lookup that is down is retried only after
  15 s (`VOUCHER_RETRY_SECONDS`), as the dialog no longer times out.
- Tests: `tests/test_kiosk_scan.py` (13), `test_kiosk_qr.py` updated to the no-timeout rule;
  frontend `MemberKeypad`/`Cart`/`memberDialog` tests. Root 1447 passed + the 4 known failures,
  13 collection errors; frontend 258; ruff, typecheck, oxlint, prettier clean (touched files).
- Gate `output/kiosk-scan-gate-2026-11-30/`: 69/69 of the 11-23 checks + 9/9 member checks, no
  unasked `kiosk_scan`; median ordering turn 5.09 s vs 4.70 s same-day without the tool (+8 %).
  Today's tree is slower than 11-23 (4.13 s) with or without it.
- Fresh review: no Critical; I1 echo loop, I2 empty-cart read hold, I3 already_member text,
  M2 outage lookups fixed test-first. Deferred minors and rulings in the git-ignored ledger
  `.superpowers/sdd/2026-11-30-kiosk-agent-member-scan/progress.md`.
- Deployed 15:5x: frontend built, API restarted (PID 328810); this restart also loaded another
  session's uncommitted kiosk.py hunks (payment view switches). Not committed (shared tree;
  `MemberOffers.tsx` is that session's untracked file). Reload the kiosk and Katana browsers.
- Open: live check (dialog opens on voice, bỏ closes it, a member QR attaches); Trend is not told
  when the QR it asked for is read (owner decision: a host turn would be a home-made layer).

## Voice gate: ASD lag no longer cuts word starts; Xu and member words for the voice — 2026-11-30

- User question: does the voice gate distort or drop the guest's voice, and why does Codex mishear?
  Evidence: the gate decision logs of 69 utterances today (`.runtime/voice-gate/gate-*.jsonl`).
  Kept audio is the raw microphone samples (no separation ran today; speech -17..-30 dBFS, no
  clipping); everything else is digital silence. Loss: 22 utterances (31 %) lost 80-800 ms of
  their start (median 160 ms), mostly `silenced_guest_silent`: the guest ASD lags the words
  (median 0.41 at the first packet, 46 % <= asd_reject 0.3; 0.92 at 160 ms). Live 16:10:52:
  "Thanh toán bằng Xu" reached Codex as "Toán bằng số". The ASD is matched to the packet's own
  time span (`gate_session._face_signals`): the lag is in the score itself.
- Not the gate: "thanh toán bằng Xu" heard as "bằng số" (5+ times, three sessions) had every
  packet kept with a clean tail: the voice's word list lacked Xu and member words. "Là thành
  viên" at 16:35:22 was kept whole (the native voice did not hand it to Codex). The 21 lost
  packets at 16:32:46 had no speech behind them: the native input to Codex stopped draining
  for over 2.56 s (`native_input_backlog`).
- A (owner, cách 1): `voice_gate.ASD_LAG_PACKETS = 2`. In an onset and its word start, a silent
  face that Trend did not play over is no veto while one of the next two packets shows moving
  lips; an onset drops after `_VETO_PACKETS + ASD_LAG_PACKETS` vetoes. While Trend plays, each
  packet keeps its own ASD (echo safety); released packets are still checked one by one.
  Replay of today's logs (`output/voice-gate-asd-lag-2026-11-30/replay_logs.py`, 99.45 %
  agreement with the live decisions at lag 0): clipped starts 22 -> 10, +28 loud packets kept,
  0 packets lost, 0 fully silenced utterances opened (all 36 new packets extend utterances the
  live gate already kept). Lag 1: 12 clipped; lag 3: 6 clipped but 4 kept packets lost.
- B: `voice_context` adds "Xu, trả bằng Xu, VietQR, tích điểm, dùng điểm, thành viên, voucher,
  mã QR, Trend" to the words guests say.
- Tests: 6 new gate tests, 3 updated to the new rule (two-veto drop, word start over a silent
  face, long unconfirmed utterance), the strict xfail stale-ASD test now keeps packets 1-5;
  `test_voice_names` (+1). Root 1454 passed + the 4 known failures, 13 collection errors; ruff
  clean. API (and its av_worker) restarted 17:15 (PID 388563).
- Open: live check of word starts; the 16:10:52 case (ASD 0.56-0.67, under asd_accept 0.7, cut
  when Trend's playback ended the held onset) is not changed.

## Mic: compressor preset for quiet guests; a member may sign in beside an unpaid order — 2026-12-01

- Mic (user approved): Easy Effects preset `Generalplus-Giam-nhac-Nen` = echo canceller -> RNNoise
  -> LSP compressor (threshold -32 dBFS, ratio 4, makeup +12 dB) -> limiter (-2 dBFS), set as the
  autoload fallback (`easyeffectsrc`, backup `easyeffectsrc.bak-2026-12-01`; not yet proven across
  an Easy Effects restart). Measured with manual PipeWire taps: +12.0 dB below the threshold; loud
  speech reached +2.2 dBFS after the compressor and the limiter held it at -2.00 dBFS. Live test
  13:58-14:04 (staff speaking softly): 19/19 guest turns kept by the gate and transcribed, kept
  speech at RMS max -15…-19 dBFS. Gotcha: `processAllInputs=true` moves every recording stream,
  even `pw-record --target <mic>`, onto `easyeffects_source`; tap raw audio with
  `node.autoconnect=false` and `pw-link`.
- Sign-in beside an unpaid order (owner choice A, live 13:58: "Tôi đã thành viên" after a VietQR
  order got `order_locked` twice, and Trend promised "the next order", which the lock also
  refused): `kiosk_scan` open and `kiosk_customer` find (voice and keypad) no longer refuse while a
  placed order waits for payment; their result carries `applies_from_next_order`. The placed order
  keeps its owner, points and voucher. The C920 reads a member ID QR beside such an order, except
  while an order waits for the guest's own Xu QR (`_waits_for_xu`; `kiosk_scan` then says
  camera=false). Owner also chose: with drinks in a new cart, `kiosk_points` and the voucher
  actions apply to that cart; with no cart they still answer `order_locked`.
- Tests: `tests/test_member_after_order.py` (6, written failing first); old-rule assertions in
  `test_kiosk_scan.py` (1) and `test_kiosk_loyalty.py` (3) now expect the sign-in. Root 1460
  passed + the 4 known failures, 13 collection errors; ruff clean.
- API restarted 14:33 through the launcher (PID 245320; only kiosk.py changed since 07:05).
- Live 14:42-14:46 (staff replay): order 1 (VietQR, no member) placed; "Tôi là thành viên" ->
  `kiosk_scan` opened with `applies_from_next_order`, Trend said the member counts from the next
  order; member Vu attached; the new cart got VIP20% and the points offer. Order 1 kept no member.
  The idle nudge fired at 14:44:34 (dialog open) and Trend repeated the QR sentence; the guest
  asked to sign in again at 14:45:33. Order 2 was not placed (guest left 14:46:24).
- Open: order 2 carrying the member, live;
  what the screen shows when the dialog opens over an unpaid order's QR (the cart view may hide
  the QR; `App.tsx`/`Cart.tsx` view hunks belong to another session). The 15 s idle nudge is
  not held back while the dialog is open: beside an unpaid order it makes Codex call
  `kiosk_payment`, whose payment view may pull the screen off the dialog (not decided).

## Robot Noel (3D Santa robot character) removed — 2026-12-01/02

- Built 12-01 from the user's Trend AI Santa mascot picture (Meshy free plan refused the API with
  HTTP 402; Qwen-Image-Edit + Hunyuan3D-2.1 on free Hugging Face instead, rigged in the browser).
  The user judged the AI mesh "very bad, ugly" (deformed glove, stretched wave, garbled chest
  text) and on 12-02 asked to remove it entirely, not to replace it.
- Removed: `components/santa/`, `SantaAssistant.tsx`, `public/santa/`, `static/santa/`, the
  'santa' character and its Settings option, and `speakerLevels()` in `useKioskVoice`. A stored
  'santa' choice falls back to the Pet default. The asset pipeline scripts and the Hunyuan outputs
  are kept only in the git-ignored `output/meshy-trend-santa/`.
- Checks: 259 frontend tests, typecheck, lint, Prettier; rebuilt (old assets kept for open pages;
  the new bundle has no Santa code).

## Merchant note ends "(AI ORDER)", without the kiosk order id — 2026-12-02

- Owner (photo of a printed note "… Cảm Ơn Bạn! (AI ORDER - Kiosk 582c1f5f…)"): drop the id,
  "(AI ORDER)" is enough. `merchant.order_description` now ends "(AI ORDER)"; `validate` still
  accepts the old "(AI ORDER - Kiosk <id>)" paragraph (`kiosk_id=True`) for orders placed before.
  The order slug check is unchanged; the description check for branch-less echoes no longer
  carries the kiosk id.
- Tests first (4 failed, then passed): `test_vibrating_card.py` (3 forms + the old form in the
  earlier-wordings test), `test_merchant.py` (echo). Root 1460 passed + the 4 known failures,
  13 collection errors; ruff clean. Needs an API restart to apply.

## Voucher QR scan on the C920; vouchers for guests without a member — 2026-12-02

- Owner decisions: the C920 reads the voucher QR, as the member ID QR (no hardware reader);
  (B) a guest without a member may use a voucher with `isVerificationIdentity: false`, typed or
  scanned (an identity voucher still asks for the phone); (1) the voucher the guest scanned or
  typed always applies, even when the hidden voucher would give more.
- Evidence (Task 0, live): the POS voucher QR holds the voucher slug (`ffc6043e7a` for
  TestAI2611), not its code; `/voucher/specific/public?slug=` finds it. `/voucher/validate/public`
  with `user: ""` validates without spending a use and refuses an identity voucher (143416); 8
  live POS orders without a member carried a voucher discount.
- Screen: a scan button (ScanLine) beside Áp dụng, shown while `memberQrReady`, opens "Quét mã
  QR voucher" (camera preview, "Đang chờ quét mã QR…" / "Đang kiểm tra mã…", the reason in red,
  Đóng). A guest without a member sees a "Ví voucher" block under the keypad.
- Host (`kiosk.py`): action `voucher_scan`; snapshot `voucherDialog`, `voucherChecking`; QR
  purpose `voucher` after Xu and member. A scan is looked up under the host lock and dropped
  when the dialog closed or the session ended first; a refused QR is looked up once per opening;
  the dialog closes on success, on an empty cart, on an awaited Xu QR (`voucher_scan_busy`) and
  when code entry is off. `voucher_qr.py` takes the id from a bare slug or a `…/voucher/<id>` URL.
  The QR text, slug and code stay out of Codex, events, the page and logs. The voucher tool says
  "some codes need the guest's phone first" (`kiosk_agents.md` unchanged).
- Tests first: `test_voucher_qr.py` (4), `test_merchant_vouchers.py` (+9),
  `test_service_vouchers.py` (+11), `test_kiosk_vouchers.py` (+7), `test_kiosk_voucher_scan.py`
  (11); frontend `VoucherScanDialog.test.tsx`, `VoucherBlock`, `MemberOffers`, `state`.
- Final review (fresh reviewer), fixed test-first: a second scanned voucher closes the dialog
  (no false "no longer applies"); a refused QR is remembered per guest and cart, so it is looked
  up again after sign-in or a cart change; the Tích điểm dialog closes the voucher one; a voucher
  check that is down pauses scanned lookups; the voucher's own code is masked in a refusal; the
  button shows only with drinks in the cart, and a dialog that cannot open says why; another
  view shown by the host closes the dialog. Deferred: Đóng pressed while a check already runs
  still applies the voucher found (Bỏ removes it); "Đang kiểm tra mã…" may stay after an
  unexpected error until the next state.
- Root 1507 passed, the 4 known failures, 13 collection errors; frontend 284 passed; ruff,
  typecheck, lint clean.
- Owner (same day, after the restart): the dialog is laid out like ĐĂNG NHẬP — "QUÉT MÃ QR
  VOUCHER", the camera with the 20 cm guide picture, HOẶC, a code field, "Một số mã cần đăng nhập
  trước khi dùng" for a guest without a member, Trở lại / Xác nhận. Xác nhận sends the typed code
  and closes the dialog; a refusal shows in the voucher block. Frontend 289 passed; rebuilt (no API
  change). Live voucher for the check: "Voucher 2%" (no identity check, 8 uses).
- Owner follow-ups: the scan button is the icon only (no ring); no "Đang chờ quét mã QR…" line;
  the code field boxed like the phone field; the code part takes the keypad's place so the dialog
  is as large as ĐĂNG NHẬP. On-screen keyboard: a key touched no longer closes the dialog
  (`onInteractOutside`, as SettingsDialog). While the field has focus the dialog moves to the top
  and keeps the whole layout, camera included (owner: the QR scan part is never hidden; a first
  try that hid it was rejected), dropping only the spare room around the field so it fits above
  the keyboard; the buttons keep the field focused on touch
  so the layout does not move under the finger. Frontend tests green; rebuilt.
- Rebuilt `trendcoffee/static`. API restart needed; not deployed. Until the restart a reloaded
  kiosk page shows the scan button, but the running API refuses `voucher_scan`.

## Voucher popup: opened by voice, no auto keyboard, layout checked in a browser — 2026-12-03

- Owner: saying "Mình muốn sử dụng voucher" opens the "Quét mã QR voucher" popup. `kiosk_voucher`
  `enter` now opens it when the C920 can read (it closes the member popup), and still emits
  `voucher_entry` so the page shows the cart; without the camera only the cart's field shows. The
  tool text asks the guest to show the QR or tap the field, never to say or read a code
  (`kiosk_agents.md` unchanged). Needs an API restart.
- The popup opened with the keyboard because Radix focused the code field: it now focuses the
  popup (and returns no focus on close); the voice path scrolls the cart's field into view
  without focusing it. The keyboard comes only on a tap.
- Layout: the empty 260 px band is gone, the camera and the guide picture are larger, the popup is
  about as tall as ĐĂNG NHẬP, the sign-in note is bold. While typing, the keyboard goes to the screen's edge,
  the popup to the top and the camera beside the guide (nothing hidden). No divider above
  "Ví voucher" in the cart; no beige circle behind the close X of any popup or sheet.
- Checked in Chromium on a temporary harness (removed): with touch at 908x645, 908x700,
  1280x720, 1280x930 and 1280x1024 (the kiosk display) no keyboard on open, typing fits above it
  and Xác nhận sends the code; with the mouse Trở lại / X / a host close remove popup and
  keyboard. Under 760 px tall the typing layout is tighter (908x645 first hid Xác nhận). The earlier CSS-only rounds were not looked at.
- Root 1511 passed, the 4 known failures, 13 collection errors; frontend 301 passed; rebuilt.

## Guest "Ví voucher" shortcut; frosted guide card in the voucher popup — 2026-12-03

- Owner: a guest who has not signed in sees "Ví voucher" beside "Tôi là thành viên" (never "Tích
  điểm"). It shows when the guest wallet shows (code entry allowed, or a voucher / its error); it
  is a picture heading, not a tab, so a tap does nothing (the wallet is already open below).
- The voucher popup's guide follows the owner's reference picture: a larger drawing with a
  frosted white card over its right half, "20 cm" in red (no grey panel: owner removed it). Only `.voucher-scan-dialog`;
  ĐĂNG NHẬP and the payment QR guides are unchanged.
- Checked in Chromium on a temporary harness (removed): guest row, popup open and typing, touch at
  908x645, 908x700, 1280x720, 1280x930, 1280x1024 (fits above the keyboard).
- Frontend only: rebuilt, no API restart.

## Trend Coffee logo on the guest popups — 2026-12-03

- Owner: `/logo-trend.png` tops the popups (as the KFC kiosk's mark): ĐĂNG NHẬP, Quét mã QR
  voucher and the drink popup (`PopupLogo`). The member card already had it. Not added: Settings
  and the staff code box (staff), the paused Face-ID consent.
- Short windows (under 760 / 680 px tall) shrink the pictures, keys and login title so no popup
  scrolls; ĐĂNG NHẬP scrolled 5 px at 908x645 before this change.
- Checked in Chromium on a temporary harness (removed): three popups at 908x645, 908x700,
  1280x720, 1280x930, 1280x1024 (no inner scroll, logo clear of the X, voucher typing above the
  keyboard). Frontend only: rebuilt, no API restart.

## Topbar shortcuts "Ví voucher" and "Tôi là thành viên" — 2026-12-03

- Owner: both as icons only in the topbar, left of the cart cup (`HeaderShortcuts`); the cart's
  own row stays. Shown only in a voice session (member and voucher live on the kiosk host).
- Voucher tap (`voucherTap`): scan popup when the C920 can read, else the cart's code field; a
  message with an empty cart or while no code can be typed. Member tap: opens ĐĂNG NHẬP (guest)
  or shows the cart, where the account icon is (member).
- Checked in Chromium on a temporary topbar harness (removed) at 1280, 908 (also with the staff
  button) and 390 px; the taps are covered by unit tests only, not tried on the live kiosk.
- Frontend only: rebuilt, no API restart.

## Codex guest reasoning back to low — 2026-12-03

- Owner decision: `model_reasoning_effort` `low` (was `medium` since 2026-11-12), in `thread/start`
  and in the `config` rules placement. Model, tools and rules unchanged. Needs an API restart.
- No new A/B was run. The 2026-11-10 probe found no measurable speed-up (9.9 s vs 9.8 s) and that
  low guessed takeaway and placed the order 2 of 2 times for "Cho mình một latte". The rules now say
  "Never guess the fulfillment" and to order only after a yes; low is not measured against them.

## The voice went deaf after a touch checkout: screen commands left the socket's receive loop — 2026-12-03

- Live 15:45 (session `gate-154255-156`): after a touch order (Ép Cam, 15:45:49) the guest spoke until
  15:46:55 and nothing reached Codex; `guest_asd` was None for 267 of 267 speech packets with the
  face visible in 266, so the gate silenced every word.
- Cause: `api.py` awaited `kiosk_host.command` inside the socket's receive loop, so the checkout's
  3.3 s at the merchant held the microphone packets (gate log gap 15:45:48.78 -> 15:45:52.40) and
  they came in one burst. `VisionAudioBridge.offer` restarted and anchored its sample clock on the
  burst, about 171 ms ahead of real time (healthy sessions: within 20 ms). That is under its 0.25 s
  limit, so it never corrected, and Visual found no crop for the newest audio. The voice checkout at
  15:45:21 (4.8 s) caused no gap: a Codex tool call is not in that loop. Reproduced with the real
  bridge and `AVBuffer`: 1 of 11 reconnect timings gave 189 ms ahead and 0 lip windows.
- Fix: screen commands run one by one on a worker task per socket; `playback`, `activity` and the
  stats are answered at once (`PROMPT_COMMANDS`). Commands sent before the browser leaves still
  finish before the detach (a cancelled checkout would leave an unknown merchant order). Needs an
  API restart. Not yet checked live.
- Not changed: the bridge can still anchor on a burst from elsewhere. Three sessions (10:20:38,
  10:20:54, 10:37:37) ended about 230 ms ahead; their cause was not looked into.
- Same session, not fixed: the voice order 15:45:21 (Yaourt Xoài + Latte) timed out at the merchant
  (create 4.43 s, limit 4 s) and is `uncertain`, so the POS may hold it; on `points_offer` Codex
  (effort low) spent all 2,747 points without asking the guest.

## A member's points are used by default and said, never asked about; effort back to medium — 2026-12-03

- Owner, after the 15:45 session: Trend no longer asks whether to use points. A found member's points
  all apply (1,000 đ stays to pay). Replaces `points_offer` (2026-11-27) and the design of 2026-11-28
  ("the switch starts off").
- Voice: a spoken pay is held with `points_applied` until Trend's own finished words said the points
  (`POINTS_SAID`, "đã dùng … điểm") or one stop was made; the Codex turn that got the stop cannot
  place (`_points_turn`), as at 15:45 stop, `kiosk_points` and order ran in one turn with Trend silent.
  After the stop the next turn places: the host cannot check that Trend really said it. Screen: Thanh toán shows "Đã dùng N điểm" and "Bỏ đổi điểm"; the
  pay button is never held.
- A refusal or an amount the guest names stays for that member in the session (also when found
  again). After an order with a QR the points left apply to the next one; after one without a QR
  (merchant unreachable) none do, as the merchant may hold them.
- Consequence: an unpaid member order now reserves points at the merchant until it is deleted.
- Codex effort is `medium` again (owner; low was live 15:22 to the restart below).
- Tests: `tests/test_kiosk_points_offer.py` rewritten; the voucher tests' member has no points unless
  asked.

## Tool results carry the next sentence (`say`); shorter replies; an agent eval — 2026-12-03

- Owner approved `docs/superpowers/specs/2026-12-03-kiosk-agent-say-design.md`. In the tree; live only
  after an API restart.
- `scripts/kiosk_agent_eval.py`: 21 cases, real Codex text turns on the real host tools, a copy of the
  database, a fake merchant, scratch Codex homes. Arms run interleaved from folders holding
  `trendcoffee/`.
- `trendcoffee/next_say.py`: the sentences (the owner's table). Held carts, `points_applied`,
  `total_changed`, `voucher_dropped`, the voucher popup and the member sign-in carry `say`; the stops
  also `next`. A voucher and points are in `say` once, again when they change; only Trend's finished
  words count as told (`_trend_said`, which now also takes "dùng N điểm, còn …"). The note question is
  asked once, and only together with the fulfillment question: a guest who said "mang đi" first is
  asked how to pay (the owner's table; replaces the 2026-11-12 rule of always asking for a note).
- `kiosk_payment(method=…)` with drinks waiting and an older order returns the cart and `next`, not the
  older order's QR (live 16:35, "xài xu để thanh toán").
- Rules: about 15 words after a tool and 25 in conversation (were 25 and 40); any other drink named
  after a placed order starts a new order. 1,645 words.
- Result (old / new, 3 repeats, interleaved, `output/agent-eval-2026-12-03/compare`): passes 53 / 60 of
  63; orders without a yes 0 / 0; median words of ordering replies 27 / 12; Codex turn 4.7 / 4.7 s; no
  case lost a run. The gain is in the speech, not in Codex. `english` fails 0/3 in both: Codex answers
  in Vietnamese; whether the voice translates it was not checked. All eval runs: about 8.8 credits.
- Not checked live: Trend's voice with the new sentences.

## Separation offline: AV-MossFormer2 (lips) beats the live MossFormer2 pick; scored by the realtime voice — 2026-12-04

- Owner decisions: separation and AV-TSE models are chosen by quality and speed only (no licence or
  data-language criterion); video goes in at the model's own frame rate (25 fps); score with the
  kiosk's realtime voice, not PhoWhisper. Offline only: no kiosk code changed, nothing restarted.
- Live gate logs (12-03/04, 42 kept logs): 1,364 packets with another voice in 16 logs. Before the
  guest's voiceprint exists the separator cannot pick (88 packets left as the raw mix, 255 silenced);
  with it, 170 separated packets, delay median 0.67 s, p90 1.09 s.
- Arms on the 164 ViCocktail cases of `output/vicocktail-2026-11-14/` (82 utterances at 0 / −5 dB);
  scripts and results in `output/av-tse-2026-12-04/` (git-ignored). `AV_MossFormer2_TSE_16K`
  (ClearVoice, weights from Hugging Face): Light-ASD-style face input (grey 224, centre 112, 25 fps),
  no voice enrolment. Sanity: lips frozen to the first frame drop it from +12.4 to −3.3 dB SI-SDR;
  clean audio in comes out intact (52 dB), so the lips are used and clean speech is not harmed.
- SI-SDR to the clean speech, median dB (0 / −5 dB): mix 5.0 / −4.5; live gate (MossFormer2, 2 s
  windows, voiceprint pick; an offline replica: wespeaker not TitaNet, separates every hop, no 0.25
  floor) 4.7 / 3.4; same with a perfect per-hop pick 11.1 / 10.1; AV-MossFormer2
  whole utterance 12.4 / 11.1; AV-MossFormer2 in gate windows (2 s, 0.96 s hop) 8.1 / 5.1; with a 4 s
  past window 8.5 / 4.0 (no gain); with 0.48 s look-ahead (3 s window) 10.1 / 8.0; MossFormer2 streams
  picked by agreement with AV-MossFormer2 7.6 / 5.2; Falcon-Big 2.6 / −4.0 (withdrawn: its 0.38 of
  2026-11-13 came from 34 cases of one speaker).
- Realtime voice scoring (`realtime_score.py`: each clip sent as 80 ms packets in real time to the
  kiosk's voice start on a scratch Codex home; its user transcript scored against ViCocktail's hand
  label; clean audio CER 0.149). The voice emits no user transcript unless it replies, and some
  sessions stop transcribing for a whole thread: an empty result is retried once in a fresh thread
  and arms are compared on the cases every arm heard. Final run, all 164 clips per arm (the last
  ones after the account switch below), paired on 75 / 70 cases (`realtime_paired_main.json`,
  `paired_all_final`), "understood" (≥ 80 % of label words, ≤ 20 % extra) and CER at 0 / −5 dB;
  clean audio 0.69: mix 0.43 / 0.29, CER 0.28 / 0.41; live-gate replica 0.37 / 0.46, 0.26 / 0.25;
  perfect pick 0.71 / 0.70, 0.17 / 0.13; AV-MossFormer2 whole utterance 0.63 / 0.67, 0.19 / 0.18;
  AV-MossFormer2 gate windows 0.44 / 0.49, 0.24 / 0.25; with 0.48 s look-ahead 0.48 / 0.56,
  0.24 / 0.22; AV pick of MossFormer2 streams 0.47 / 0.41 (dropped). Against the replica, both SNRs
  (145 cases): gate windows 35 wins / 28 losses (McNemar p 0.45, CER −0.009 ± 0.045); look-ahead
  38 / 23 (p 0.07, CER −0.021 ± 0.047); whole utterance 50 / 16 (p < 0.001, CER −0.066 ± 0.045).
  So the deployable AV variants are not clearly better than the replica in what the voice
  understands, although their SI-SDR is far higher; the replica always had an ideal 3 s
  enrolment from another clean utterance, which the live gate lacks at a session's start (not
  measured here). The interim tables of the morning (n 22–58) overstated the deployable gain.
- Cost on the RTX 3060 (fp32, kiosk running): AV-MossFormer2 365 ms per 2 s window, 503 ms per 3 s
  window with look-ahead, 657 ms per 4 s window; 650 MB GPU. fp16 autocast hits a CUDA device assert.
- **The realtime scoring used up the Codex account the kiosk shares** (11:13, "You have reached your
  usage limit"; `account/rateLimits/read`: 5-hour window 100 %, resets 12:18; workspace credits
  depleted; one free full reset available until 12-26). No guest session ran between 09:20 and then.
  Runs stopped at 142–164 of 164 clips per arm (look-ahead 78). The owner switched the login to
  another account (11:19); the API alone was restarted on it at 11:21:58 (no source newer than its
  07:17 start; health ok, merchant connected), then the runs were finished. Owner: evals need not
  hold back on usage.
- Follow-up offline (`av_stitch.py`, `sisdr.py`): 1.56 s past context, constant input gain, three
  stitchings of the same calls; SI-SDR median 0 / −5 dB. Look-ahead 0 s 9.3 / 5.7, 0.48 s 10.1 / 8.0,
  0.96 s 10.3 / 9.1 (calls 341 / 402 / 459 ms). Seams are not the gap: the model's own scale (raw)
  and a 0.16 s cross-fade from the previous window's look-ahead give the same or less than per-hop
  least squares. Most of the gap to the whole utterance is the utterances' start, where gate windows
  see zeros before the speech: after the first 1.56 s the live-gate replica reaches 11.2 / 10.1,
  look-ahead 0.48 s 11.9 / 10.3, 0.96 s 12.2 / 10.9, whole utterance 13.2 / 12.0. With an ideal
  voiceprint and real past audio the AV gain is small; its clear gain is where no voiceprint exists
  (live 12-03/04: about a third of the overlapped packets came before the TSE enrolment), where the
  gate leaves the mix (realtime "understood" 0.43 / 0.29 against 0.48 / 0.56 with AV look-ahead).
- Open: the deployable AV variant (gate windows ± look-ahead) sits between the live gate and the
  whole-utterance upper bound; the gate's face views are ~15 fps (C920 delivers ~30) and would need
  25 fps Light-ASD crops; a guest without a visible face needs the current path. Nothing deployed.

## AV-MossFormer2 in the voice gate: built and tested, not deployed — 2026-12-04

- Plan `docs/superpowers/plans/2026-12-04-av-mossformer2-gate.md`, spec beside it, ledger
  `.superpowers/sdd/2026-12-04-av-mossformer2-gate/progress.md` (rulings R1–R14, task reports). Nothing
  committed, nothing restarted: the API and Visual still run the old code (MossFormer2, 15 fps).
- Built (T1–T8):
  - T1 `Audio/.../tse/av_mossformer2_separator.py` + vendored `av_mossformer2/`: `separate(mix, lips, enroll,
    skip, n)`; 3 s window (48000 samples, 75 lip frames of 112×112 uint8, 25 fps), 1.56 s context, 0.96 s
    stretch, look-ahead 6 packets (0.48 s); fp32; with an enrolment only the 0.96 s stretch is embedded
    (TitaNet cosine > 0.25, else zeros; since C1 the gate never passes an enrolment).
  - T3 `LipCrops` (3 s of crops of the owner track, memory only; `coverage`, `window`).
  - T4 `Visual`: `track_max_fps` 15 → 30; the selected track's crop goes to the owner over the ASD socket
    (`asd_crops` command, binary `<4sid` header `LIP1` + 12,544 B, 16 + 12,544 per crop, queue of 8).
  - T5 `VisionAudioBridge(..., crops=)` asks for crops after every v2 ready and fills `LipCrops`.
  - T6 `voice_gate.py`: `LOOKAHEAD_PACKETS = 6`, `TSE_MAX_WAIT_PACKETS` 14 → 18 (12 + 18 < 32 pending),
    `Signals.lips`, `TseRequest.lookahead`, `separated(id, pcm, kind, asd)`, `Out.tse_kind`.
  - T7 `gate_session.py`: path per request AV / voiceprint / none; `TSE_TIMEOUT_S` 0.8; lips = 90 % crop
    coverage of the last second; clock check (median of 25 offsets beyond 0.08 s turns AV off for the guest);
    `FaceTrackBuffer.active_speaker_after` in `Audio/.../evidence.py`. Decision records gain `tse_kind`,
    `lips`, `av_off`, `crops_coverage`; the TSE report line gains `kinds: [...]` and one AV line per guest.
  - T8 `av_worker.py`: `TREND_TSE=av_mossformer2|mossformer2|bsrnn`, default `av_mossformer2` (no value in
    `.runtime/kiosk.env`); `TREND_AV_TSE_MODEL`; checkpoint
    `.runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt` (sha256 `0e60209a…`, manifest `.pt.json`);
    the AV call is warmed on the TSE thread; an AV load failure logs `gate separator: AV-MossFormer2 from …
    failed to load (…); MossFormer2 …` and MossFormer2 serves; Fusion keeps BSRNN.
- Rulings that changed the plan:
  - R7 the AV window is always 3 s ending at the look-ahead's end; before the session's first sample it is
    zeros and the first crop repeated, the 90 % rule only on the part with audio.
  - R10/R12 the lag-0 ASD (window ending at the packet) lets a still face through (p90 −4.6 dB, 91.6 % silenced); from a window
    ending 1–3 packets later it is blocked 100 %. So the session re-reads packet k's ASD from the window ending
    2 packets after k (+0.16 s, none earlier than +0.08 s, else the newest covering) and `separated(..., asd=)`
    applies the existing lagged veto to those scores. R9 (reading packets k+1..k+3 at lag 0) was withdrawn:
    it measured p90 −5.5 dB (91.7 % silenced), not "fully stopped".
  - R13 only a stretch with lips waits the 6 look-ahead packets (since C1 only before the TSE enrolment); the
    others are requested at close and use the voiceprint path as today. R14 (enrolled AV audio left unchecked)
    is superseded by C1: AV never gets the enrolment and every AV answer is checked. R11 timeout 0.8 s (the core
    gives up at 18 waiting). F1 kept the stretch-only cosine check (below; moot since C1).
- Final review fixes (`.superpowers/sdd/2026-12-04-av-mossformer2-gate/final-fix-report.md`):
  - C1: once the TSE enrolment exists (3 s of solo speech), every stretch goes to MossFormer2 + voiceprint as
    before AV, requested at its close; AV-MossFormer2 serves only before it. Why: with the enrolment AV's
    TitaNet check ran on the stretch alone (3–12 packets live, half the separated runs ≤ 4) and silenced the
    guest's own clean speech 60 / 33 / 25 / 15 / 0 % at 0.24 / 0.40 / 0.64 / 0.96 / 2.0 s (final-review
    measurement on staff speech), as accepted "separated" zeros. An enrolment completing during the look-ahead
    also sends the stretch to MossFormer2. The core checks every answer of any `kind` but `voiceprint` (M4).
  - I1: an ASD re-read that cannot be made (bridge stream gone, lookup error) discards the AV answer; the stretch
    takes today's failure path (the mix on high ASD, else silence), never the packets' own lag-0 scores.
  - I2: each request records why AV did not serve (`av_skip`: enrolled, av_off, no_lookahead, coverage,
    input_error; None when it served) in `tse_calls`, the decision records and the TSE line of av-worker.log
    (`requests without a call`, `AV skipped: {...}`). `LipCrops` keeps 3.0 s.
- Offline acceptance (`output/av-tse-2026-12-04/acceptance.md`, §1–5; real `separate()`, call median 410 ms):
  - equivalence on 164 ViCocktail cases: SI-SDR median 10.1 / 8.0 dB (0 / −5 dB), max difference to the raw
    model 0.012 dB; first frame repeated −1.3 / −4.2.
  - kiosk Light-ASD crops (12 staff runs, 36 clips per level): AV 6.0 / 4.8 dB, MossFormer2 4.7 / 4.4, mix
    0.0 / −5.0. The captures' crops come at 12 Hz; 65 % of 3 s windows meet the 90 % rule (that 30 fps live
    meets it is an untested hypothesis).
  - leak, only another voice, no enrolment, the built rule at lag 0 (§5 L0; R9's figures were −5.5 dB, 91.7 %): still face p90 −4.6 dB, 91.6 % silenced,
    all passes in a clip's first 12 packets (zeros before the clip; 100 % with room audio before it);
    moving lips over another voice ~0 dB (ASD 0.99; today's gate passes the raw mix there too).
    With the lag-2 re-read the still face is silenced 100 % offline; a live `guest_asd` trace of another
    voice's onset is still needed.
  - own-speech cost: lag 0 2.4 % of 410 guest speech packets (pooled, per-clip p90 8.6 %; R9's was 1.5 %, p90 5.2 %), lag 2 4.9 % pooled, p90 3.9 % per clip;
    the newest covering window (L 6–11) would cost 7–18 %.
  - enrolled check, guest speech packets silenced of 410: stretch-only cosine (T1) 71 (17.3 %), whole-window
    54 (13.2 %), MossFormer2 54 (13.2 %); per-clip p90 34.9 % vs 0 % vs 0 %; leak hops passing 8 vs 37 vs 22
    of 120. F1 kept the stretch check (4.1 points more guest speech lost, the last words of utterances, for
    less leak than the whole window); since C1 MossFormer2 serves enrolled stretches.
- Tests (final run, before the final-review fixes): root 1583 passed, 13 collection errors, the 4 known
  failures; Audio 353 passed; AV real weights 18 passed in `Visual/.venv` (CUDA); Visual 573 passed, 13 known
  failures (`test_ports.py` 8, `test_mission_control.py` 5). After the fixes the seven voice-gate files
  (`test_voice_gate.py` 120 + 1 xfailed, `test_gate_session.py` 47, `test_av_worker_tse.py`,
  `test_av_worker_ready.py`, `test_voice_gate_{replay,counterfactual,trace}.py`) 215 passed, 1 xfailed; the
  root suite was not rerun. Ruff clean on touched files; `Audio/` files `evidence.py`, `test_speaker.py`
  were not format-clean before (not reformatted).
- Known limits: moving lips over another voice leak as today (without enrolment AV does not reject an absent
  target, ASD cannot tell); lips need 23 of 25 bins in the last second, so crops more than ~0.1 s behind the
  audio block AV; the clock check judges only after 25 packets (AV may serve misaligned lips in the first 2 s);
  `asd_audio_offset_secs` is ignored by AV (0.0 today); before the TSE enrolment, solo speech right after an
  overlap stretch with lips waits behind it for the look-ahead and the call (≈0.9 s; today none before the
  enrolment, rule 6 at once, and ≈0.3 s for MossFormer2 after it, unchanged), and a lips packet makes a
  stretch wait 6 packets even if its window then fails coverage; the vendored model needs CUDA;
  the `../OpenJarvis` parity check after the `Audio/` domain change cannot run (directory absent).
- Waits for the owner: (1) restart API and Visual with `scripts/kiosk.py` only when the one-person 30 fps
  Light-ASD staff check (2) can run right after, before real guests: `track_max_fps` 30 changes the solo-speech
  decisions of every guest and `TREND_TSE=mossformer2` does not undo it. Restart after
  `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'` lists only these files; check
  av-worker.log (AV loaded, sha256 verified, warm-up), `nvidia-smi` (+650 MB), Visual `timing_ms.track` p90 at
  30 fps with a face in view (lower `track_max_fps` if it does not hold), and the AV call time live at 30 fps
  (`run ms` of the `av` calls in the TSE line) against the 0.8 s timeout; (2) staff Light-ASD check at 30 fps
  (speaking, silent, word starts) against the 15 fps logs, thresholds unchanged until reported; (3) decide the
  pass level (proposed: other voice p90 ≤ −20 dB, own speech ≤ 5 % pooled and ≤ 10 % p90). Built rule,
  offline: own speech 4.9 % pooled, p90 3.9 % (met); still face silenced at lag 2 (met offline only); moving
  lips over another voice ~0 dB (not met); enrolled stretches now MossFormer2 as today (13.2 %, 22 of 120 leak
  hops pass). Enrolled AV stays off until a ~2 s cosine window is measured; (4) read real sessions
  (`tse_kind=av`, `av_skip`, AV calls and failures, crop latency against `span.end`) and add the findings here.
- Rollback needs both: `TREND_TSE=mossformer2` in `.runtime/kiosk.env`, restart the API; `track_max_fps` back to
  15 in `Visual/config.py`, restart Visual.

## AV-MossFormer2 live since the 06:38 reboot; owner keeps it; TSE timeout 0.9 s — 2026-12-05

- The machine rebooted at 06:38:45 and the autostart started API and Visual at 06:39:02 with the whole
  working tree, so the 2026-12-04 AV-MossFormer2 work (entry above) and Visual's 30 fps went live without
  a planned restart and before the staff check. av-worker.log: AV-MossFormer2 loaded (sha256 verified),
  TSE thread warmed for both separators (298 / 586 ms); crops 10-28/s per guest; API log no traceback.
- Live calls 06:39-08:47 (17 sessions): AV 6 calls, all ok, 673 / 681 / 704 / 728 / 741 / 795 ms (offline
  410 ms; GPU shared with Visual at 30 fps); voiceprint 3 calls, 228-318 ms; 0 failed. One guest had AV
  turned off by the clock check (largest offset 248 ms). Two worker tracebacks were begin_gate's 10 s
  media wait (no usable face), not the separator.
- Owner (2026-12-05): keep AV; accept the 0.67-0.80 s for AV's benefit. `gate_session.TSE_TIMEOUT_S`
  0.8 -> 0.9 s (still inside the core's ≈0.96 s give-up after an AV request; test updated first, gate and
  session tests 167 passed, 1 xfailed). API alone restarted 08:59:06 on the owner's word (only
  gate_session.py newer than 06:39; health ok, merchant connected; worker 08:59:25 AV-MossFormer2
  sha256 verified, TSE thread warmed 206 / 476 ms; Visual kept). The 08:56 guest session was cut.
- Owner rule (memory): tell the owner before any restart, and report a reboot/autostart restart at once.
- Still open: the one-person staff check of Light-ASD at 30 fps; the pass level; C1's narrowing of
  decision 5 (MossFormer2 once enrolled) awaits the owner's confirmation. Nothing committed.

## Walk-in guests are asked to place, not "VietQR hay Xu?" — 2026-12-05

- Owner (2026-12-05): a khách lẻ (no member attached) is not asked how to pay; VietQR (the default)
  unless the guest names Xu. Spec `docs/superpowers/specs/2026-12-05-kiosk-walk-in-vietqr-design.md`
  (owner chose sentence A), plan `docs/superpowers/plans/2026-12-05-kiosk-walk-in-vietqr.md`.
- `next_say.held_say` / `stop_say` take `member`; a walk-in guest with a known fulfillment hears
  "Dạ, tại quán ạ. Mình đặt đơn luôn nhé?"; a member still hears "Bạn trả bằng VietQR hay Xu ạ?".
  A walk-in guest who said Xu keeps `method=xu` and gets a Xu order. Unchanged: the screen's method
  step, the "thanh toán như thế nào" answer, `kiosk_agents.md`, the tool texts.
- Tests: `tests/test_next_say.py` 17 passed (2 new host tests, walk-in sentences); neighbouring kiosk,
  loyalty, voucher, checkout and voice-checkout suites 188 passed; wider kiosk set 554 passed, the
  8 failures are browser tests run outside their harness and the known greeting failure. Ruff clean.
- API alone restarted 09:45:06 on the owner's word (only kiosk.py and next_say.py newer than the
  08:59 start; Visual kept): health ok, merchant connected, no traceback. Not checked live with a
  guest yet. Not committed.

## Live AV timeouts 09:19-10:00 came from an offline GPU run; owner picks ③ for AV after the enrolment — 2026-12-05

- Since the 08:59 restart (timeout 0.9 s) 9 AV calls timed out: 1 at 09:43:43 (gate-094332-138) and 8 at
  09:58:00-09:59:58 (gate-095745-152, before the enrolment; with 13 `coverage` skips, 54 packets left as
  `kept_mix_tse_failed`). Every live AV call outside 09:19-10:00 served (9: 673-795 ms by 08:47, 683 at
  08:57, 686 / 734 at 09:06).
- Cause: this work's own offline measurement (`output/av-tse-2026-12-04/enrolled_checks.py`, acceptance.md
  §6) ran Light-ASD, TitaNet, AV-MossFormer2 and MossFormer2 on the kiosk's RTX 3060 from 09:19:03 to
  10:00:26. A voiceprint call at 09:26:45 (gate-092541-121) also took 638 ms (normally 228-368); the next
  voiceprint calls started at 10:00:26, the second the run ended (329-365 ms). Not reproduced; inferred
  from timing. Whether the many `coverage` skips of the 09:57 session (crops 18.9/s) had the same cause
  (Visual shares the GPU) is unconfirmed. No code defect found; a timed-out stretch takes the failure
  path (the mix on high ASD, else silence).
- Owner (2026-12-05): B with ③ — AV-MossFormer2 also after the TSE enrolment, its answer silenced when the
  TitaNet cosine of the 2.0 s of AV output ending at the stretch's end is ≤ 0.25, and the per-packet ASD
  rule kept (acceptance.md §6 check 5: own speech lost 22.2 / 22.0 / 16.8 / 13.9 % at 3 / 4 / 6 / 12-packet
  stretches against MossFormer2's 22.0 / 20.7 / 17.3 / 13.2 %; a still face's other voice 0 % passing,
  moving lips 14-17 % against 18-24 %; one person, 12 runs). Investigate the timeouts first (above), then
  build ③. Live stays on C1 until it is built, reviewed and restarted on the owner's word.
- Built (not live; the API still runs C1 from 09:45): `AvMossFormer2Separator.separate` embeds the model's own output
  over `check_s` 2.0 s ending at the stretch's end (from the first sample with audio; non-finite there raises).
  `gate_session._request_tse` sends every request with look-ahead and covering crops to AV, with the newest 3 s of
  the enrolment once `tse_ready`; once enrolled a request AV cannot take (`no_lookahead`, `coverage`, `av_off`,
  `input_error`, including an error inside `_av_input`) goes to MossFormer2 + voiceprint as before; a failed or
  timed-out AV call takes the failure path. `av_skip` "enrolled" is gone (AV not loaded now reads `av_off`).
  `voice_gate._close_stretch` waits for the look-ahead whenever the stretch has lips. `tse_calls` gain
  `voice_reject` (an all-zero AV answer given the enrolment: the voice check's rejection, rarely a near-zero
  scale) and `enrolled`; the av-worker.log AV line adds "with the enrolment N (voice check silenced k)", since a
  rejected answer leaves as accepted `separated` silence (not marked in the decision records yet). Stale
  comments of the 12-04 ledger fixed.
- Tests: separator 21 passed (Audio 357 passed, 5 skipped); the seven voice-gate files 218 passed, 1 xfailed; root
  1594 passed, the 4 known failures, 13 known collection errors; ruff clean on the touched files. A random
  queue probe (400 sessions x 200 packets, bursty overlap, many requests never answered): worst release 21 / 18
  packets before / after the enrolment, native backlog ≤ 21 (the tests' limit 30; the native input holds 32), none
  lost, order kept (a gentler probe than the 12-04 reviewer's, which reached 29). GPU, 10:27, no guest:
  an AV call 607 ms median (p90 618) without the enrolment, 613 (p90 626) with it.
- Costs to know before the restart: (1) after the enrolment a stretch over usable lips now waits its 0.48 s
  look-ahead plus the AV call (≈ 0.67-0.80 s live), ≈ 1.2 s, instead of MossFormer2 at its close (≈ 0.3 s); the
  guest's solo speech right after it waits behind it, and a stretch whose crops then fail coverage pays the
  0.48 s and still goes to MossFormer2. (2) An enrolled guest loses the MossFormer2 floor when an AV call fails or
  times out (no time is left for a second call): in the 09:57 session under GPU contention AV served 0 of 8 while
  voiceprint served 13 of 13. A timed-out call keeps the single TSE thread busy, so the next request can also
  wait in its queue and fail in a long overlap (not seen at 09:57: queue wait 0 ms). (3) Rollback is coarse: `TREND_TSE=mossformer2` also turns AV off before the
  enrolment; going back to C1 alone means reverting these four files and restarting the API. (4) The +6 ms used a
  dedicated TitaNet; live the embed goes through `SerialEmbedder` on the shared `EMBEDDING_EXECUTOR` (queue wait
  unmeasured): read the enrolled AV `run ms` against 0.9 s first after a restart. With `TREND_TSE=mossformer2`
  the voiceprint requests' `av_skip` now reads `av_off` (was `enrolled`). The `-m nvidia` test was not run
  (the latency script ran the real weights with an enrolment). Restart needs the owner's word (only the four
  files above are newer than 09:45).
- Independent review (subagent, read-only, CPU only): no Critical. Important, fixed with tests first: (1) the core
  also silenced enrolled AV packets whose mix scored as another voice (`_other_voice`, guest_voice ≤ 0.25), a
  term the measured check 5 lacks (live 12-03..05: 35 of 115 scored enrolled lips packets, all in gate-095745-152);
  `separated(..., voice_checked=True)` now skips it for AV given the enrolment, the still-face rule stays, and AV
  before the enrolment keeps it. (2) An all-zero enrolled AV answer went through the ASD re-read, and a failed
  re-read turned the rejection into the failure path (the raw mix on high ASD); zeros now skip the re-read. Added
  tests: the driver's `voice_checked`, the rejection with a failing re-read, a failed enrolled AV call taking the
  failure path without MossFormer2. Gate files 222 passed, 1 xfailed; root 1598 passed, the 4 known failures, 13
  known collection errors. Parked: marking voice-check rejections in
  the decision records (MossFormer2's have the same gap).
- API alone restarted 14:21:40 on the owner's word (only the four files above newer than 09:45; Visual kept): health
  ok (`merchant_api`, POS connected), no traceback; worker 14:22:00 AV-MossFormer2 sha256 verified, TSE thread
  warmed 259 / 613 ms (MossFormer2 / AV). Pick ③ is live from then. Not committed.

## Voice-stack latency check; SCRFD's ONNX shape warnings silenced (Visual restart pending) — 2026-12-05

- Gate delay today (3331 accepted packets 06:00-14:45): `kept_confirmed` p50 8 / p90 124 ms, `kept_asd` 95 / 402,
  `separated` 1058 / 1783, `kept_mix_tse_failed` 1657 / 2193; 29 % left late (behind a held onset or a pending
  request). The overlap path is the slow one: an AV call takes 0.6-0.8 s live against 0.41 s offline at Visual 15 fps;
  the GPU sits at 25-52 % with no guest (Visual at 30 fps: SCRFD, face embedder, landmarks, Light-ASD, YOLO11n,
  SyncNet, Metric3D every 1 s, MiniFASNet every 0.5 s). Per-stage GPU time not measured yet. Not a problem: no
  Sortformer or BSRNN in gate mode, one TitaNet, voice scores every 4 packets. Unmeasured: queue wait on the one
  TitaNet thread (voice scores, MossFormer2's two embeds, AV's one, enrolment).
- `.runtime/kiosk-visual.log` was 13.3 GB, growing ~52 KB/s, all ONNX Runtime `VerifyOutputSizes` warnings from
  SCRFD (the model declares 640x640 outputs, the kiosk runs 320x320). `Visual/infrastructure/faces/scrfd.py` sets
  `log_severity_level = 3` (test first: `test_detect_writes_no_onnxruntime_shape_warnings`). Visual suite 574 passed;
  the known `test_ports.py` (8) and `test_mission_control.py` (5) failures; `tests/test_imports.py` also walks
  `Visual/.venv` (17,630 failures, all `Visual..venv.*` modules; pre-existing, not touched). Live after a Visual
  restart (owner's word; only scrfd.py is newer than Visual's 06:39 start). The old log is not deleted.
- Visual alone restarted 15:24:28 on the owner's word (no guest since 13:21; API kept): ready 15:24:33, C920 640x480,
  Light-ASD on TensorRT, SyncNet, depth vit_small 308x532 fp16, YOLO11n; no traceback since; the log grew 62 bytes in
  the next ~40 s (was ~52 KB/s). GPU 8 % with nobody in view right after; Visual 1060 MiB (1966 before the restart).

## Root causes of voice latency and of the guest's words being cut (measured, nothing changed) — 2026-12-05

- AV call speed (GPU, no guest, Visual just restarted): fp32 442 ms (607 ms at 10:27 under the old Visual
  process); TF32 matmul 399 ms (output SNR 73 dB against fp32); torch.compile + TF32 358 ms (≈110 s compile
  per worker start); bf16 308 ms but wrong output (SNR −1.6 dB); CUDA graphs blocked by a CPU tensor copy
  in the vendored `overlap_and_add`. The forward is GPU-bound (472 ms CUDA kernels: fp32 GEMMs ~160 ms,
  PyTorch's native depthwise conv 71 ms, element-wise ops ~150 ms; the visual encoder 13 ms).
- Latency causes: the overlap path (0.48 s look-ahead + the AV call + queue: `separated` p50 1.06 s), the
  onset hold until the guest's lips confirm (`kept_asd` p50 95 / p90 402 ms), packets behind a hold or a
  request (29 % left late).
- Cut words: 826 loud solo speech packets today (VAD ≥ 0.8, > −35 dBFS, nobody else talking, Trend silent,
  guest visible) left as `silenced_guest_silent` with guest ASD p50 0.04. Per phiên phục vụ the share of
  loud solo speech with ASD < 0.3 ranged 1-68 %; the 11:13 guest (68 %, 85 % cut, no voiceprint ever, so no
  rescue) was asked "tại quán hay mang đi" four times. Low ASD also blocks enrolment, so such a guest never
  gets a voiceprint. Second: 114 packets of `silenced_other_voice` over the guest's moving lips (voice score
  ≤ 0.25 on the guest's own voice) in three sessions.
- Not the cause: the audio-video offset. On the 11-11 staff captures Light-ASD scored speech 0.87 mean (91 %
  of windows ≥ 0.5 at the packet) and the score is flat for offsets −0.40..+0.08 s. 30 fps does not misalign
  the window (crops are picked by timestamp). Likely guest-specific (face angle when looking down at the
  screen, distance, crop quality): not confirmed, crops are not stored. The one session after the 15:24
  Visual restart had 1 % low ASD (one guest).
- The machine rebooted at 16:55:03; the autostart started API and Visual at 16:55:21 with the whole tree (pick ③,
  the review fixes and the SCRFD log fix; no other session's files). 21 AV calls since, all served, 655-770 ms,
  none with the enrolment yet. The 17:38 guest still had 61-64 % of loud solo speech cut (ASD median 0.18), so the
  Visual restart did not fix the low ASD.
- TF32 matmuls on once AV-MossFormer2 loads (`av_worker.load_av_mossformer2`; test first,
  `test_tf32_matmuls_are_on_only_once_av_mossformer2_loaded`; TitaNet embeddings unchanged, cosine 1.000000).
  API alone restarted 18:05:12 on the owner's word (only av_worker.py newer than 16:55:21): health ok, POS
  connected, no traceback; the AV warm-up 523 ms (608-613 before). Live AV call times to be read next.
- Staff ASD check prepared (owner chose it): at the guest's place, 10 s looking at the camera, 10 s looking down
  at the screen, 10 s one step back, 3 s pauses between; read with
  `/tmp/claude-1000/s/160375023208/scratchpad/staff_asd_check.py` (ASD and cut share per phase). Waiting for a
  staff member.
- Root cause of the low guest ASD (no staff available; cross-check on today's logs, nothing changed): on loud
  solo speech (VAD ≥ 0.8, > −35 dBFS, no other face talking, Trend silent, guest visible) three independent
  signals agree. Light-ASD < 0.3 (1248 packets): SyncNet confidence p50 0.29 (2.55 when ASD ≥ 0.7), the guest
  voice score clearly the guest (≥ 0.45) in 10 of 237 scored packets and clearly not (≤ 0.25) in 111 (ASD ≥ 0.7:
  243 / 118 of 566); Trend's voice score low (p50 0.07, not echo); crop coverage full (p10 0.92). So most of
  that speech is another person's voice that the camera does not see talking (a companion beside or behind the
  guest, a child below the frame, staff, other customers), not a Light-ASD failure; the crop path is unchanged
  since the 11-11 captures except 30 Hz crops picked by timestamp. 11:13 transcript fits: "Chị lấy nước cam đi",
  "Không má" (someone talking to the guest). The gate cuts those voices by design (kiosk rules: only the khách
  hiện tại passes). At most a few percent look like real ASD misses (low ASD with the guest's own voice).
- Latest session 18:20-18:23 (first after the TF32 restart): order placed and paid; 4 AV calls 576-640 ms (655-770
  before TF32), none with the enrolment; no voiceprint all session. Today's loud speech (5038 packets, VAD ≥ 0.8,
  > −35 dBFS, Trend silent): 49 % cut; of the cut, 34 % had another visible face talking, 66 % nobody visible
  talking, 1.4 % carried the guest's own voice (≥ 0.45; needs a voiceprint, which formed 10-132 s into a session,
  median ≈ 50 s, never in 3 of 17). Of 318 phrases (≥ 0.48 s), 76 mixed kept and cut packets: 47 lost their
  start (p50 320 ms, p90 1.12 s before the first kept packet), 37 their end, 17 a middle part.
- Owner (2026-12-05): fix C first (keep the start of the guest's phrases), then D (a voiceprint sooner); each with
  investigation, tests first, review and the owner's word before a restart. Findings so far (offline, nothing
  changed): the held onset is dropped after 4 consecutive silent-face vetoes (`_VETO_PACKETS` 2 +
  `ASD_LAG_PACKETS` 2) and a released packet is a veto unless one of the next 2 shows moving lips. Unbiased lag
  on all 208 live phrases that reach ASD ≥ 0.5: 57 % at the first packet, 80 % within 2, 90 % within 4; so the
  current allowance covers most phrases and the head-cut ones are the slow tail or a speaker change (a companion,
  then the guest). Replay of today's logs (no pauses in the logs, TSE always failing): lag 6 / hold 9 keeps 150
  more packets (90 followed by moving lips, 60 not), cuts 15 more, kept-delay p90 80 → 160 ms; its leak risk is
  not measurable from the logs. Second cause: 97 `silenced_other_voice` rejects within the first 12 speech packets
  of a phrase, where no fresh voice score can exist (MIN_SCORE_PACKETS 12): the score came from audio before the
  phrase (a pause ≤ 0.32 s does not end the session's phrase, `_recent` survives it).
- C step 1 built (not live): `Signals.voice_fresh` — the voice score was taken in the current speech run (runs end
  at any non-speech packet) with at least half its 1 s window on that run. A stale score still releases an onset
  on a match but no longer drops a held onset (`_decide_onset`, `_lips_moved`) or cuts a released run
  (`_decide_released`) as another voice; the silent-face vetoes still apply. Decision records gain `voice_fresh`.
  Tests first (voice gate 124, session 53; the seven gate files 226 passed, 1 xfailed). Replay of today's logs with
  freshness approximated (from the 8th packet of a run): 75 more packets kept (56 were `silenced_other_voice`), 50
  of them over moving lips (ASD ≥ 0.7), 3 over a visible still face; 2 more cut.
- The machine rebooted again at 18:59:11; the autostart started API and Visual at 18:59:43 with the whole tree, so C
  step 1 (`voice_fresh`) went live before its review and without the owner's word (no other session's files newer
  than 18:05; health ok, POS connected, AV warm-up 510 ms; the worker tracebacks since are begin_gate's 10 s media
  wait, as before). Review resumed. Visual's log stays flat (0 B/s); a second ONNX shape warning (the face
  embedder, {1,512} vs {2,512}) appears only while two faces are tracked.
- Review of C step 1 (subagent): no Critical; I1 Important — a stale reject was ignored even when it had been scored
  over the guest's moving lips, so a companion over the guest's lips, chopped by the VAD into runs too short for a
  fresh score, could pass (synthetic 25 of 25 packets; old core 0). Owner: fix now, then ask to restart. Built,
  tests first: `Signals.voice_silent_face` (every packet of the score's window had ASD ≤ asd_reject); a stale reject
  is ignored only when it was taken over that silent face; `contradicts_voiceprint` needs a fresh score (M2);
  `_matches` unchanged; the counterfactual maps both fields (I4); tests for `_lips_moved` (I2) and the half-window
  and spawn-time share (I3). 235 passed, 1 xfailed. Replay of the 30 kept logs: no decision changes (the morning
  logs behind the 97 have rotated away). Follow-up review running.
- C step 2 synthetic test (CPU, 72 cases: another voice 1.2 s over the staff's still face, gap 0/0.16/0.32 s, then the
  staff's speech run; Light-ASD lag 0, Silero, no voiceprint): other voice passed / first 0.8 s of own speech kept —
  lag 2 hold 6 (today) 1.7 % / 88.4 %; lag 4 hold 6 3.6 % / 88.7 %; lag 6 hold 6 0.5 % / 91.2 %; lag 6 hold 9
  10.5 % / 93.3 %. One person, one still crop repeated; not yet decided.
- Re-review of the refinement: ready to restart, no Critical. Added its session guards (one packet of moving lips or
  a missing ASD in the window is not a silent face; a new silent phrase does not inherit the previous phrase's
  lips); an all() → any() mutation fails two of them. 238 passed, 1 xfailed. Notes: the 30-log replay cannot measure
  the refinement until logs carry `voice_silent_face` (older logs replay as "over moving lips"); a barge-in over
  Trend's playback still honours a stale silent-face reject (it waits for a score, echo safety first); residual
  risk accepted by design: a companion over the guest's silent face, then over a face whose ASD jumps ≥ 0.7 within
  0.32 s, passes until a fresh score.
- API alone restarted 19:31:10 on the owner's word, after the 19:29 guest left (only voice_gate.py and
  gate_session.py newer than the 18:59:43 start; Visual kept): health ok, POS connected, no traceback; AV warm-up
  402 ms. C step 1 with the silent-face refinement is live. Not committed. Next: watch `voice_fresh` /
  `voice_silent_face` in the decision logs; C step 2 (onset ASD allowance) waits for more evidence; then D.
- C step 2 on the kept logs with the pauses put back (gaps > 80 ms → speech=False packets): lag 4 / hold 6 keeps 44
  more packets (all followed by moving lips within 0.8 s), cuts 9; lag 6 / hold 6 keeps 50 (all followed by moving
  lips), cuts 14 (mostly quiet, ASD 0.04-0.70, in the 19:45 joking group); lag 6 / hold 9 keeps 90 (4 over a still
  face with no lips after), cuts 18. With the synthetic test (lag 6 / hold 6: other voice 0.5 % vs 1.7 % today,
  first 0.8 s of own speech 91.2 % vs 88.4 %) lag 6 / hold 6 is the candidate, as an onset-only constant (the AV
  per-packet check keeps ASD_LAG_PACKETS 2).
- D (a voiceprint sooner): enrolment needs 19 packets (1.5 s) of solo speech over the guest's moving lips (ASD ≥
  0.7) and, once lip sync runs in the session, a SyncNet score ≥ 2.5 on each packet; SyncNet is unknown on most
  short phrases, so a missing score blocks enrolment. A replica of today's rule reproduces the live voiceprint times
  (47.3 vs 47.4 s, 48.3 vs 48.4 s, …) and gives a voiceprint in 7 of 19 sessions; letting only a known low SyncNet
  score block (a missing one no longer) gives 12 of 19 and earlier (47 → 22 s, 48 → 33 s, 56 → 53 s); ASD alone
  also 12 of 19.

## Owner picks (2) and D: a longer onset ASD allowance and enrolment without a lip-sync score (built, not live) — 2026-12-05

- `voice_gate.ONSET_ASD_LAG_PACKETS = 6` for the held onset (`_decide_onset`'s veto drop, `_lagged_veto` on release,
  lead-in and `_lips_moved`); `ASD_LAG_PACKETS` stays 2 for AV's per-packet check and for the onset drop while another
  face talks (with 6 there the reviewer's companion-around-"dạ" case lost 2 of the guest's 5 packets). Owner accepted
  the worst case: up to 6 packets (0.48 s) of a companion right before the guest's lips, with no pause and no
  voiceprint, leave with the guest's words. Replay of the kept logs with the pauses restored: 50 more packets kept,
  all followed by moving lips within 0.8 s; 14 more cut (quiet, ASD 0.04-0.70). Synthetic (CPU, 72 cases): other
  voice passing 0.5 % (1.7 %), first 0.8 s of own speech 91.2 % (88.4 %).
- `may_enroll`: once lip sync runs, only a known SyncNet score below `sync_accept` blocks a packet; a missing score
  (short phrases) enrols on ASD. Replica of the rule on the kept logs: a voiceprint in 12 of 19 sessions instead of
  7, earlier (47 → 22 s, 48 → 33 s). The voiceprint's own resets (two voices among its chunks, a fresh enrolled
  voice over a silent face) remain.
- Tests first (onset at the 6th packet keeps its start; the hold limit drops a silent face's onset; the bounded
  companion-then-guest case; the 2026-11-30 xfail now passes; enrolment with a missing vs low score). The seven gate
  files 240 passed; queue probe 400×200: worst release 21 / 20, pending ≤ 21, none lost, order kept. Review next,
  then the owner's word before restarting the API.
- Review of (2) and D (subagent): no Critical. Fixed with tests first, owner's picks: (I2) a carried match scored over
  the guest's silent face counts as a contradiction again (`voice_fresh or voice_silent_face`); (I1) a packet without
  a SyncNet score enrols only when Vision's fresh window was mostly pause (`Signals.sync_short_phrase` from
  `_lip_sync`), a stale result or failed read still blocks; (I3) a visible guest's unscored packet (no ASD, no voice
  match) leaves with a released onset only when its next scored packet shows moving lips or moving lips follow within
  6 packets (`_unscored_alone`), so an unscored prefix before a companion over the silent face is held to the 0.48 s
  allowance (not a hard bound, see the re-review below); an unscored session start followed by the guest's lips still
  waits and leaves (ruling 2026-11-16; a first version that cut it broke three older tests and was narrowed). The seven
  gate files 243 passed; replay unchanged (+50 / −14). Not live; the owner's word before restarting.
- Re-review of those fixes (fresh subagent, read-only, CPU only; trees 14bbfd3..83691a1): no Critical. Important I-A, a
  regression reproduced here: an onset released on a voice match cut the guest's own unscored words before the lips
  (11 unscored packets, 2 at ASD 0.1, a match, then lips: 3 of 16 kept, 14 of 16 on 14bbfd3). Owner (2026-12-05): exempt
  an onset with a voice match (`_release`: a held fresh match with a voiceprint; a match carried from before the speech
  run is no evidence, so a companion right after the guest's phrase is still cut); and only speech packets
  decide whether the face after unscored words is silent, so a short pause's low ASD before the guest's lips no longer
  cuts them (6 → 10 of 12 kept; the cost: a companion's short phrase right before such a pause also passes). I-B (not
  a regression, documented): the allowance is no hard bound, because a first ASD between 0.3 and 0.7 counts as moving
  lips (`[None]*20 + [0.35] + [0.1]*5 + lips` keeps all 28 on both cores); requiring ≥ 0.7 cut the guest in the
  2026-11-16 case and was rejected. Defence: a fresh lip-sync window over audio the session never heard is no short
  phrase (not seen live). The prefix cut is now `silenced_unscored` (was the onset drop's `silenced_unconfirmed`);
  decision records carry `sync_short_phrase`. Not changed: two unscored lead-in packets can add 0.16 s (VAD < 0.5).
  Tests first (8 new; mutations of the window, visible-guest guard, speech-only lookup, voice-match exemption, its
  threshold and freshness, the three `_lip_sync` branches and the log field each fail a test). The seven gate files
  251 passed; ruff clean. Replay of the 30 kept logs against live (04b300b): +49 kept (all followed by moving lips
  within 0.8 s), −14 cut (onset drops), the same as before these fixes. Root suite 1627 passed, the 4 known failures,
  13 known collection errors.
- API alone restarted 21:03:42 on the owner's word, while the reviewer's second pass on these fixes (trees
  83691a1..897c156) was still running (only voice_gate.py and gate_session.py newer than 19:31:10; no guest since
  20:57; Visual kept): health ok, POS connected, no traceback; AV warm-up 0.49 s. (2), D and the re-review fixes are
  live. Not committed. Next: read `silenced_unscored`, `sync_short_phrase`, voiceprint time per session and
  `enrol_resets` in the first sessions.
- Second re-review (same reviewer, trees 83691a1..897c156): ready, no Critical or Important; the `_matches` removal is
  behaviour-neutral. Open, for the owner: a fresh voice match vouches for every unscored packet of the held onset, also
  those older than the second it was scored on (synthetic: 8 unscored packets, 5 at ASD 0.1, then a fresh match: all 15
  kept, 0.56 s beyond the allowance; needs a voiceprint match ≥ 0.65 on a window half another voice). Owner: bound it
  (way 1). `Signals.voice_from` (also in the decision records and the replay) is the `t` of the oldest packet the
  score's window heard (the phrase's newest second of speech when the embedding started); `_release` exempts only
  unscored packets from there to the fresh match; a score without it vouches for nothing. That case: 4 of 15 cut
  (`silenced_unscored`), the I-A case keeps 14 of 16. Tests first (4 new, 2 updated; mutations of the bound, its
  freshness and the recorded start each fail a test; the window's upper end is unreachable). Gate files 255 passed,
  ruff clean. Replay of the 30 kept logs: the same decisions as 897c156 (+42 / −14 against 04b300b, rotated logs).
  Root suite 1631 passed, the 4 known failures, 13 known collection errors. API alone restarted 21:30:55 on the
  owner's word, without a review of this step (only voice_gate.py and gate_session.py newer than 21:03:42; no guest
  since 21:14; Visual kept): health ok, POS connected, no traceback; AV warm-up 0.51 s. Live. Not committed.

## First live morning of (2), D and the bounded voice-match exemption; a voiceprint kept across owners cuts a new guest — 2026-12-06

- The machine shut down at 21:50:06 on 12-05 and booted at 06:41 and 07:01 on 12-06; the autostart started API and
  Visual at 07:02 with the tree of the 21:30:55 restart (no `.py` newer than it). Read on 22 gate logs 07:09-11:07.
- D works: a voiceprint in 11 of the 15 sessions with ≥ 100 speech packets, median 11 s after the start (2-26 s;
  12-05: 7 of 19, median ≈ 50 s); `enrol_resets` 0 everywhere. `silenced_unscored` 7 packets (one session).
  Loud solo speech cut 41 % (1136 / 2788; 12-05: 49 %). Kept delay: `kept_confirmed` p50 7 / p90 37 ms, `kept_asd`
  92 / 488, `separated` 1523 / 1935. TSE calls 26, none failed; AV 23 calls, p50 701 / p90 721 ms (20 with the
  enrolment, voice check silenced 2). Worker tracebacks: begin_gate's 10 s media wait only.
- Finding (not changed): `GateSession.set_owner` keeps the enrolment when the guest's track changes ("enrolment
  stays"). In the 11:00 session (gate-110018-249, a group) the owner moved 249 → 250 → 251 → 252; the voiceprint
  learnt from 249 at 6 s (ASD ≈ 1, SyncNet 5-7: a correct enrolment) then cut 250's own words: 99 packets
  `silenced_other_voice` over 250's moving lips with SyncNet ≥ 2.5 (voice score p50 0.19), 68-100 s, the transcript
  fragmented. No other session today shows it. With D the voiceprint forms early, so a later owner change meets it
  more often. Owner to decide (e.g. reset the enrolment when the new owner's voice is rejected over in-sync lips, or
  on an owner change that is not a resumed track).

## GPU stack measured: AV-MossFormer2 compiled in fp16, Visual's face models on TensorRT fp16 (nothing changed) — 2026-12-06

- Owner (2026-12-06): pick the stack that fits accuracy and latency and uses the GPU. Inventory: every model runs on
  the RTX 3060; only Light-ASD (TensorRT fp32), Metric3D (fp16) and MossFormer2 (fp16 autocast) use the fast paths.
  SCRFD-10g, the ArcFace R50 embedder (every face, every frame) and the landmark model run on the ONNX Runtime CUDA EP
  in fp32; AV-MossFormer2 in TF32. The separated path is 74 % of today's kept-packet delay (separated p50 1.52 s:
  overlap run + 2 joined packets, 0.48 s look-ahead, the AV call), for 12 % of kept packets.
- AV-MossFormer2 per call, through the live separator code, 24 ViCocktail cases (scripts and results:
  `output/gpu-stack-2026-12-06/`, git-ignored): fp32 475 ms, TF32 (live) 417 ms; CUDA graph 528 ms (no gain: the
  forward is compute-bound); fp16 autocast fails with a device-side assert: the vendored `overlap_and_add` builds its
  frame indices with `signal.new_tensor` (fp16 cannot hold integers above 2048), and with that fixed the FLASH
  attention (`relu(q.k)^2` and sums over the 6000-frame sequence) overflows to NaN. fp16 with `cal_attention` in fp32
  and the index fix: 422 ms (no gain alone). torch.compile + that fp16: paired with TF32 in one process, 355 vs 552 ms
  (−36 %), output 64 dB SNR against fp32, SI-SDR per case unchanged (24 of 24). Compile takes 125-134 s per worker
  start with a cold cache (`/tmp/torchinductor_metek`, lost on reboot).
- Under a stand-in for Visual with two faces at 30 fps (CUDA EP fp32, own process): AV TF32 732 ms (live today
  701 ms), compiled fp16 486 ms. Visual's face models on TensorRT fp16 (SCRFD 2.85 → 0.93 ms, ArcFace x2 5.26 →
  1.38 ms, landmarks 1.76 → 1.04 ms; 57 / 41 / 47 dB against fp32; engine builds 36-66 s once): frame work p50
  15.4 → 7.4 ms, and AV TF32 519 ms, compiled fp16 340 ms (−54 % against live).
- Window shape (TF32, paired per case against the live 1.56 s past + 0.48 s look-ahead): look-ahead 0.24 s −0.20 dB
  mean SI-SDR (6 better, 13 worse of 24), 0.24 s less wait; past 0.76 s −1.49 dB (rejected); both −1.55 dB.
  MossFormer2 (fallback, 14 of 76 calls since 12-05 18:05) 186 ms per network call.
- Proposed to the owner, not built: compiled fp16 AV (fallback to TF32 while compiling; the inductor cache under
  `.runtime/`), Visual's SCRFD / ArcFace / landmarks on TensorRT fp16 with the engine cache under `.runtime/`;
  optionally look-ahead 0.24 s. Expected separated delay ≈ 1.2 s (≈ 1.0 s with the shorter look-ahead) from 1.5 s.
- Owner (2026-12-06): build both GPU changes; keep MossFormer2 (goal: separation accuracy and low latency without
  cutting the guest's words). Built tests-first, not live:
  - AV: `overlap_and_add` indices int64 on the signal's device; FLASH `cal_attention` in fp32 under autocast (a no-op
    in fp32); `CompiledModel` in `av_mossformer2_separator.py`: TF32 serves at once, a deep copy is compiled in fp16
    on its own thread and swaps in only when finite and ≥ 30 dB from TF32 on a fixed window (measured 68 dB); a
    failed build or call leaves TF32 for good. `TREND_AV_COMPILE=0` keeps TF32; the inductor cache is
    `.runtime/torchinductor` (39 s warm), 4 compile processes. Real-weights test on a ViCocktail window: agrees
    (> 30 dB) and is faster, paired.
  - Visual: `infrastructure/trt_session.py`; SCRFD, the embedder (batches of at most 8) and the landmark model on
    TensorRT fp16 with engines under `.runtime/models/face_trt16/<model>/` (built once, 178 s, already built), the
    CUDA EP when TensorRT cannot; `TREND_FACE_TENSORRT=0` keeps the CUDA EP. On 500 LFW images against fp32:
    every face found by both, box IoU ≥ 0.983, landmarks ≤ 1.73 px, embedding cosine median 0.99989 (min 0.971),
    0 of 300 pair decisions flipped at the resume threshold 0.45, lip opening diff median 0.004.
  - Tests: Audio infrastructure 80 passed (CPU), Audio suite 366 passed (1 known: test_speaker_console needs
    pytest-asyncio); gate and worker files 257 passed; Visual 535 passed (13 known: test_ports, test_mission_control).
    Independent review next, then the owner's word to restart the API and Visual.
- Review (subagent, read-only, CPU): no Critical; Visual on TensorRT ready as is. AV: (1) TF32 is set after the
  separator starts its build thread, and dynamo restores the matmul precision when its trace ends (TF32 may end up
  off); (2) the build holds the GIL, so TF32 calls during it may pass the 0.9 s timeout. Measured on the GPU (no
  guest) for (2): not slow but a deadlock. With eager AV calls on one thread and the compiled build on another, both
  hung for 3 min (`output/gpu-stack-2026-12-06/gil_during_build_hang.log`): the build thread inside dynamo's fake
  tensor tracing, the caller in `autocast.__exit__` -> `clear_autocast_cache()` (a lock taken in the opposite order
  to the GIL). MossFormer2 (fp16 autocast) and TitaNet (NeMo's preprocessor) also enter and leave autocast on other
  threads, so a background build in the worker can freeze it. Not deployable as built; options to the owner.
- Owner (2026-12-06): Visual on TensorRT, and AV compiled while the worker loads. Rebuilt tests-first: the separator
  builds its compiled copy right after its warm-up, inside the worker's load (no other thread uses torch yet; about
  40 s more before the voice is ready with the warm cache); at run time `torch.compiler.set_stance("fail_on_recompile")`
  wraps every compiled call, so another shape or state raises and TF32 serves for good (GPU test: a 2 s window is
  answered by TF32, state failed); a non-finite compiled answer is replaced by TF32's, three in a row end it. Review
  fixes: TF32 is set before the separator is built (and reset when AV fails); AV is refused without CUDA (MossFormer2
  serves); vendored changes recorded in `av_mossformer2/SOURCE.md`; non-square SCRFD profile and embedder warning
  tests. 60 s with the live thread layout (AV then MossFormer2 on one thread, an autocast-off STFT loop on another):
  no hang, no error, 127 AV+MossFormer2 pairs against 98 on TF32 (`output/gpu-stack-2026-12-06/runtime_threads.py`).
  Re-review: ready, no Critical or Important; `fail_on_recompile` confirmed for shape, TF32, autocast cache, threads
  and grad mode. The two-thread error is `rotary_embedding_torch`'s shared `autocast` object (AV and MossFormer2 stay
  on the one TSE thread). With the real TitaNet on the second thread: 60 s, no hang, no error (104 pairs, 914 embeds).
  Counter-reset test added.
- Visual restarted 16:23:30 and the API 16:23:34 on the owner's word, no guest present (the API restart also loaded
  another session's kiosk.py, service.py, mcp_server.py and menu_matching.py changes, which the owner accepted).
  Visual: SCRFD and the landmark model on TensorRT, no embedder warning, Light-ASD TensorRT. Worker: "AV-MossFormer2
  compiled fp16 serves (built in 39 s, 68 dB from TF32)", the TSE warm-up AV call 256 ms (483-582 ms TF32 before),
  health ok, POS connected. Live. Not committed. Next: AV run ms and separated delay in the first sessions.

## Voice gate: a reject heard before the guest's lips waits, 5 ms fades, the monitor on headphones only (built, not live) — 2026-12-07

- Context: Visual captures at 864x480 MJPG 30 fps (fx=fy=500, cx=432), live since the 12-06 20:39 Visual restart.
  ASD capture is on since 10:05 (`VISION_ASD_CAPTURE_DIR=.runtime/asd-capture` in `.runtime/kiosk.env`, ~50 MB per
  minute of session, guests' faces and voices): remove the line, restart Visual and delete the npz after the tests.
- Owner test alone: the target-audio monitor sounded cut and unclear. `TargetAudioMonitor` played on the default sink,
  the kiosk speaker (`TREND_TARGET_AUDIO_SINK` unset): the guest heard their own voice 0.1-0.9 s late while talking.
  Mission Control's "Listen to target audio" uses the same `pacat`; muting the kiosk tab muted only Trend.
- Captures (face sheets, audio) showed two gate defects. (1) Onset cut: a voice score's 1 s window heard mostly the
  sound before the guest's lips moved (10:08:54: voice 0.24, window over a still face; 10:11:53: voice 0.195, 2 of 13
  packets with moving lips); its reject dropped 0.3-0.4 s of the guest at ASD 0.86-0.999 (4 of 70 utterances).
  (2) Hard switches: in the 10:07 session 10 of 16 accept/silence switches happened while loud, 9 where the gate
  opened. The audio silenced over a still face was 15 dB quieter, voice 0.22 against 0.58 (not checked by ear).
- Built tests-first, not live:
  - `voice_gate.py`: `Signals.voice_lips`, the share of the score's window heard over moving lips (ASD above
    `asd_reject`). `_reject_off_lips`: a reject with `voice_lips` under 0.5 (`VOICE_LIPS_MIN`) on a packet whose lips
    move, Trend silent, nobody else talking, the guest visible, neither drops the onset nor lets ASD release it; the
    onset waits for the next score, up to 5 packets past the hold limit (`OFF_LIPS_WAIT_PACKETS`); still unanswered,
    the reject counts and the onset is dropped. A released packet whose lips move is not cut by such a reject. A reject
    heard over moving lips still drops (the companion over the guest's lips, 12-05). Releasing at the hold limit
    instead leaked 0.8 s in a synthetic case (a companion talking on while the guest's lips begin to move: every score
    a reject, its share over moving lips growing); waiting leaks nothing there and recovers the same packets.
  - `gate_session.py`: computes `voice_lips` over the score's window (the 13 packets `voice_silent_face` uses) and
    logs it in the decision records.
  - `gate_fade.py` (new, pure Python): `EdgeFader` fades a kept packet in over 5 ms after silence or a gap, and lets
    the real audio fade out over the first 5 ms of a silence packet right after kept audio; packets stay 2560 bytes.
    `GateSession._forward` hands the same bytes to the native voice and to the monitor.
  - `gate_console.py`: `TargetAudioMonitor` refuses to play without `TREND_TARGET_AUDIO_SINK` (`NO_HEADPHONES`);
    Mission Control shows that note (EN/VI). The console JS was checked for syntax only: its node test points to old
    paths and jsdom is not installed.
- Replay of 17 logs (all of 12-07 and 12-06 `gate-190851-23`), old core against new, `voice_lips` rebuilt from the
  logged rows: 14 packets kept in four onsets (10:08:54, 10:11:53, 09:44:46, 09:00:08), none newly cut. 4 still-face
  packets (10:11:53.39-.63, 0.32 s) now leave with the onset under the onset ASD lag rule. 09:43:47 (a barge-in over
  Trend) stays cut by rule 1. Variants compared: release at the hold limit 14 kept / 0.8 s synthetic leak; strict
  (no wait) 11 / 0; wait 5 packets (built) 14 / 0.
- Tests: core 148, session 65, console 10, fade 8 passed; root suite 1691 passed with the known 4 failures and 13
  collection errors. Five session tests that compared forwarded bytes now expect the 5 ms fade-in (two of them are
  another session's uncommitted tests).
- Next: the owner's word to restart the API (the av_worker loads the code and the env on spawn). The monitor plays
  only once `TREND_TARGET_AUDIO_SINK` names the Bluetooth earphone. Not committed.

## Voice gate afternoon: an RDP laptop replaying the mic, one AEC, barge-in words begun over Trend wait for their score (AEC live, gate built, not live) — 2026-12-07

- Method: the speaker's sink monitor (`alsa_output…analog-stereo.monitor`, what Trend really played) was recorded with
  wall-clock stamps during owner tests and compared with the gate logs, the ASD captures and the API log. Words in
  doubtful stretches were checked by feeding the captured mic, and the gate's output, to the realtime voice through an
  isolated Codex home (owner: no offline ASR). Scratch scripts only; nothing in the repo.
- RDP: the owner watched the kiosk over GNOME Remote Desktop (port 3390) from a laptop beside it with its sound on.
  GRD's `AUDIO_PLAYBACK` streams read `easyeffects_source`, so the room may have heard the kiosk mic again 1.5-2.8 s
  late. A time-shifted null made the envelope evidence not significant, so it is unproven; the owner muted it.
  Check `ss -tnp | grep 3390` before voice tests.
- `trend_voice` is useless as built: Trend's voiceprint is learnt from 3 s of clean TTS, the mic hears Trend after two
  AECs, RNNoise and +12 dB: echo scored 0.03 (median) against it, against `trend_match` 0.70, so `_trend()` never fires.
- Silero (0.5) rejects some fast syllables even at -16 dBFS ("sáu bảy tám chín", 14:17:57, VAD 0.03-0.48); such packets
  are cut and never logged (`_decided` logs speech packets only). The playing flag stays ~0.75-0.85 s after Trend's last
  sound (STOP_AFTER 0.4 + SPEAKER_STOP_DELAY 0.15 + PLAYBACK_TAIL 0.3) and is set ~0.1-0.17 s before it is heard.
- One AEC (owner's pick "hai lớp AEC → just one", live 14:46 after a frontend build and an F5 on the kiosk tab):
  Chromium `echoCancellation: false` (`frontend/src/useKioskVoice.ts`; browser test expects false). Easy Effects'
  canceller stays first in the chain (raw mic, reference = the analog sink monitor), RNNoise, compressor and limiter
  unchanged. Chromium's AEC3 had the signal after the compressor and muted the mic while Trend spoke (median
  -83 dBFS). First session (14:47): the gate kept 88 % of speech while Trend was silent (46 % at 14:32 with two AECs;
  the owner's test speech differed), the realtime heard "1, 2, …, 9" and a long barge-in whole; echo leak with lips
  still about the same (p90 -19.5 against -20.8 dBFS). To revert: `true`, rebuild, F5.
- Gate, first try (live 15:01-now, replaced below): a held onset with words begun over Trend waited for its voice score
  instead of an ASD release. Live 15:04:22 still lost "thêm đi": the hold limit released it 3 packets before the score.
- Gate, owner's four layers (Easy Effects cleans; the gate only answers "is it the current guest?" from the camera, opens
  fast and keeps the turn whole, no per-syllable trimming, no ~1 s wait on a barge-in; ChatGPT Realtime runs the VAD,
  the barge-in and the words; Codex the cart). Built tests-first, not live: while Trend plays rule 1 is the camera
  alone, with or without a voiceprint: high guest ASD passes, Trend's own voice (`_trend`) and a still face do not,
  a voice reject no longer cuts and no score is waited for (`_echo` is Trend's voice only, `_awaiting_score` and its
  pause exemption are gone). An utterance the camera opened goes on over Trend while the lips are not still
  (`_open_lips`: ASD >= 0.5, VAD >= 0.5, not more like Trend). A playing packet dropped unconfirmed is still logged
  `silenced_echo`. The first try was removed (its tests too).
- Replay of 30 logs (old core against this one, silent gaps refilled): 16.5 s newly kept, 1.1 s newly cut (single
  80 ms packets, ASD 0.5-0.65 at an onset). TitaNet on the captures: 2.5 s the guest, 7.0 s closer to the session's
  echo than to the guest, 7.0 s unclear. All echo-like stretches are from sessions before 14:30 (RDP still replaying):
  14:17:22-26 (3.1 s, 0.63-0.69 to echo), 12:28:31 (1.2 s), 10:13:22, 10:15:22, 10:46:46, 12:31:27, 12:42:03. In the
  clean sessions (14:32, 14:47, 15:03) every newly kept stretch is a guest barge-in: 14:33:19, 14:34:12, 14:50:38
  ("Alo, 1"), 15:04:22 ("thêm đi"). Risk: echo with high ASD (Light-ASD hears the audio) now reaches the realtime
  voice, which may cut Trend; watch "A guest turn cut Trend off" with no guest words.
- Tests: core 151 (12 old barge-in tests rewritten to the owner's rule, 3 new); root suite 1702 passed with the known
  4 failures and 13 collection errors (one earlier run had a fifth, uncaptured failure); session 65; frontend 313.
- Live since the API restart at 15:23 (owner's go-ahead). Owner test 15:26-15:30: barge-ins over Trend heard whole
  ("cho mình một trà đào nhãn", "cho mình ép dưa hấu", "Dừng lại" stopped a 40 s story at once); the 4 "A guest turn
  cut Trend off" were all the guest's; no self-interruption during the 40 s story; 16.3 s kept over Trend, 0.2 s with
  moving lips cut. Still cut while Trend was silent: a second "1, 2, 3" said with small lips (15:28:11, voice 0.588,
  ASD 0.00). The other long cuts (15:27:30, 15:28:36-51) held no words the realtime voice could hear.
- Next: small lips while Trend is silent (a fresh voice score near the guest's with ASD near 0), and keeping a released
  turn open through short VAD dips. ASD capture still on (several GB, guests' faces and voices). Not committed.

## Staff dashboard at /dashboard: built tests-first, live — 2026-12-08

- Spec `docs/superpowers/specs/2026-12-04-kiosk-dashboard-design.md`, plan `…/plans/2026-12-04-kiosk-dashboard.md`.
  `trendcoffee/dashboard.py` (read-only totals), two staff routes, `/dashboard` as a second Vite entry
  (`frontend/src/dashboard/`). `Service.new_session` now copies paid orders into `sales_history` before the
  30-day purge; a session whose order cannot be copied is kept. A paid payment keeps the shop's `shop_method`.
- Tests: `tests/test_dashboard.py` 33 passed in a scratch copy with the page built (in the checkout the one
  page test fails until the build); root suite 1744 passed with the 4 known failures and 13 collection errors;
  frontend 330 passed. On a copy of the live database the backfill added the 11 purged paid orders (0 on a
  second run) and three days' totals matched a plain SQL sum. Headless Chromium: gate, three tabs, a save,
  360 px, `/` and its Settings → Kiosk popup as before.
- Live (owner's choice): dashboard-only build (`vite build` with the `dashboard` input alone into a scratch dir,
  then `dashboard.html` and its JS/CSS copied into `trendcoffee/static/`; `/` and its bundle untouched), pid 9545
  stopped, API restarted with the old process's environment (pid 113078). The next full `npm run build` also
  ships the guest page's new chunking. Backfill on the live database: 11 added, 0 on a second run. Totals then:
  170 paid orders, 9,386,906 VND (bank 139, Xu 31), first on 2026-11-04. The 12-04 backup is kept. Not committed.
- Go-live: every process that can call `new_session` on the live database must run the new code, not only the
  API — a developer's `trendcoffee mcp --db .runtime/trendcoffee.db` (running 10:23 today, from `codex resume`)
  purges without copying. It belongs to a managed Codex daemon (terminal pts/3), which may outlive
  that window: check the process is gone. Close or restart it, and run the backfill once more just before the 12-04 backup is
  deleted (owner's yes needed). Paid orders newer than that backup start expiring 2027-01-03 17:58 (+07).

## /dashboard rebuilt on the shadcn `dashboard-01` layout, live — 2026-12-08

- Owner: the first GUI was bad and must follow a template. Spec
  `docs/superpowers/specs/2026-12-08-kiosk-dashboard-redesign-design.md`, plan of the same date.
- Sidebar and header frame, section cards, area chart, figures only for hours/days that sold, orders table of
  six columns with a side panel. Template components are copied into `frontend/src/dashboard/ui/`; no new npm
  package. `dashboard.css` is the page's Tailwind entry and undoes the kiosk's 48 px touch rules with
  `revert-layer`; `index.css`, `package.json` and `src/components/` are unchanged.
- Checked in Chromium with made-up orders at 1280 and 390 px, light and dark: no console errors, no sideways
  scroll, idle lock with the panel and the phone menu open, kiosk settings save.
- The next full `npm run build` also adds the dashboard's unused utility classes to the guest CSS.
- Independent review: no critical fault; fixed large amounts clipped in cards and tables hiding status/revenue
  on tablets (checked 360–1280 px with up to 1.2 billion).
- Live since about 16:10 after the owner's yes: `dashboard.html` replaced and two `dashboard-*` assets added;
  no other static file changed, no API restart. Previous page: `.runtime/dashboard-rollback-2026-12-08/`
  (copy it back to `trendcoffee/static/dashboard.html`). Live gate loads without console errors; the owner
  has not yet tried it with the staff code. Not committed. The host had rebooted at 15:28.


## Voice gate: a turn's last syllable is kept while the mouth closes (`kept_tail`); open lips before the voiceprint; debt silence logged (live 14:46) — 2026-12-08

- Owner on the target-audio monitor (12:50 session, then live 13:29:34 "Dạ nho xanh trà lê"): the last
  syllable is cut. Not the monitor: `TargetAudioMonitor`/`pacat` played every packet, also the last before a
  gap (null-sink test). The gate cut it: on a word's held last vowel Light-ASD falls under `asd_reject`
  while the word is loud (13:29:31.76-32.00 ASD 0.16/0.045/0.06, VAD 1.00, -21..-32 dBFS) and
  `_decide_released` silenced it as `silenced_guest_silent`; the guest repeated "trà lê" at 13:29:41. Since
  10:24: 4 such cuts with Trend silent; 3 of 4 barge-in ends before the voiceprint cut at ASD 0.53-0.69
  (13:02:05, 13:06:49) because every playing packet ended the turn before `_open_lips` was checked.
- `voice_gate.py` (owner's go-ahead, built tests-first): `TAIL_PACKETS` 4: a silent-face packet of a released
  turn still leaves (`kept_tail`) right after kept audio while VAD >= 0.5, nobody else talks and there is no
  voice reject; four still end the turn as before, a pause stops the tail. Before the voiceprint a barge-in the
  camera opened goes on over Trend while `_open_lips` (the 2026-12-07 rule, as with a voiceprint). On-time
  silence not sent while the native input still plays a late onset (`_debt`) now comes back with
  `forward=False`, so it is logged (it was invisible to logs and replays); `gate_session._forward` still counts
  it in `dropped`.
- Risk: up to 0.32 s of a companion who starts right after the guest stops; a still face over Trend stays echo
  (the 12:51:17 barge-in, ASD 0.24-0.03, is unchanged).
- Replay of the logs since 10:24 (live core against this one): 52 packets newly kept (47 `kept_tail`, 5
  `kept_barge_in`), none newly cut; a lower bound, the old logs lack the debt-dropped packets. Tests: core 164,
  gate/worker suite 305 passed; ruff check clean (format left as it was: older unformatted lines).
- Live since the API restart at 14:46 (owner's go-ahead). Not committed (shared tree). Patch and worktree:
  `.claude/worktrees/gate-tail-grace/gate-tail-grace.patch`.
- Mic: Generalplus gain back at 0.90 (ALSA step 28/30) and saved by WirePlumber; the owner was asked about
  50 %. Generalplus is now the system default source.

## Voice gate: a barge-in before the voiceprint keeps its 160 ms ASD ramp (live 16:00) — 2026-12-08

- Owner after the 15:28 reboot test: the first word is still cut. Of 60 turn starts since the reboot, 15 lost
  80-480 ms of loud speech before the first kept packet. Two causes: (1) Trend silent: the onset hold
  (`HOLD_MAX_PACKETS` 6) ends one packet before Light-ASD's slow rise reaches 0.7 (15:34:41 ASD 0.10 ->
  0.56, then 0.91), so the first word is dropped `silenced_unconfirmed`; (2) a barge-in before the voiceprint:
  every playing packet needed high ASD at once, so the ramp was echo (15:39:38 "cho", ASD 0.36/0.62).
- Owner picked (2) only. `voice_gate.py`: before the voiceprint, up to `ASD_LAG_PACKETS` (2, 160 ms) playing
  packets with VAD >= 0.5 wait (`_ramp`) and leave as `kept_barge_in` with the next high-ASD packet over Trend,
  otherwise as `silenced_echo` (as `_barge_in_passes` with a voiceprint): no ramp over a pause, none before a
  reply once Trend is silent (15:37:23 stays cut), an owner change silences it. Still-face echo is now decided
  160 ms later (two older tests changed accordingly).
- Tests: 5 new (3 red then green, 2 guards), core 169, gate/worker suite 310 passed, ruff clean. Replay of the
  logs since 10:24: 15 packets newly kept (1.2 s), none newly cut. Risk: up to 160 ms of Trend's echo right
  before the guest's first word, as already accepted with a voiceprint.
- (1) is not built (owner did not pick it). Live since the API restart at 16:00 (owner's go-ahead). Not
  committed; patch `.claude/worktrees/gate-tail-grace/gate-asd-ramp.patch`.
- Mic: the owner lowered the Generalplus gain to 0.73 (ALSA step 24/30) at 15:33.

## /dashboard: Vietnamese / English switch, live — 2026-12-08

- Owner asked for an en/vi mode. Switch on the staff-code screen and at the foot of the menu
  (`dashboard/LanguageSwitch.tsx`, `dashboard/language.tsx`). The choice is kept under
  `trendcoffee.dashboard.language`, apart from the guest kiosk's; with none chosen the page follows the kiosk.
- English wording for staff: "Orders", "Payment", "Order at …", singular "1 order"; menu and close-button names
  translated. Product names, options and notes stay as the shop writes them.
- Frontend 347 tests, typecheck pass; Chromium at 1280/768/390/360 px with made-up orders: no Vietnamese
  interface text left in English (including a wrong code, a cleared or impossible date range and saving the
  Kiosk form), choice survives a reload, kiosk key not written; earlier layout checks pass.
- Live since 16:49 after the owner's yes: `dashboard.html` replaced, two `dashboard-*` assets added, no other
  static file changed, no restart. The page before it: `.runtime/dashboard-rollback-2026-12-08-redesign/`.
  Live login screen switches to English without console errors. Not committed.

## Gift on the receipt ("100% trúng quà trên bill"): built in the lab, not live — 2026-12-09

- Spec `docs/superpowers/specs/2026-12-09-kiosk-receipt-gift-design.md`, plan of the same date. Built tests-first, in
  five tasks with a review each. `trendcoffee/receipt_gift.py` picks the gift by `total_vnd` (≥ 200,000 đ a cup,
  ≥ 100,000 đ a keychain, else the sentence `Quà Trend AI 1 voucher 15% cho đơn.`); `MerchantClient.gift_items` reads
  the staff menu (3 s per httpx phase, not a total; cached 60 s); `create` adds a 0 đ line or the sentence and `validate` accepts the order with or
  without the line; `Service` chooses and saves `order["gift"]` before the POST, falls back to the sentence on a
  missing item, a failed menu read or a refused create (one resend), and turns the hidden voucher off while the
  campaign is on. Codex does not see `gift` (stripped in `kiosk.py` `codex_result`); the guest page shows it after
  payment in a pop-up (`GiftReveal`, `giftReveal.ts`, `gift-reveal.css`, WebP art in `frontend/public/gift/`).
  Off unless `TREND_GIFTS=1`; "unchanged when off" rests on reading the code plus the existing payload pins
  (`test_merchant.py` orderItems and the description literal, `test_receipt_gift.py` campaign-off test), not on a
  live comparison.
- Live check 2026-12-09 11:54 (owner's yes): two staff-route POS orders (1 × Khúc Bạch + a gift item, "TEST AI KIOSK -
  XOA NGAY"), read back and deleted unpaid, both then "Order not found". The POS accepts a 0 đ gift line as its own
  `orderItems` line (cup: subtotal 7,000 unchanged) and still honours the hidden voucher with it (keychain: 6,300 of
  7,000; the voucher's uses back at 928 after the delete). Details: spec, "Verification".
- Tests: `tests/test_receipt_gift.py` 43 new; full suite 1807 passed, 9 skipped, 4 failed, 13 errors (the four are the
  known ones: expired public bundle in `test_api.py` / `test_runtime.py`, outdated greeting in
  `test_kiosk_runtime.py` / `test_speaker.py`; the errors are the avatar/ditto collection errors). Frontend 13 new
  tests, 363 passed; lint only its known `VoucherScanDialog.tsx` warning. `ruff check` clean; `ruff format --check`
  lists `kiosk.py` (two older spots), `voice_gate.py`, `tests/test_voice_gate.py`, not this feature's lines.
  `format:check` and `typecheck` fail only in other sessions' files.
- Not live, not committed. To ship the pop-up: a full `npm run build`, which replaces the guest page (ask first). The
  three source PNGs in `frontend/public/` (`Festive Red and White Gift Box.png`, `Open Gift Box Celebration.png`,
  `ChatGPT Image Dec 9, 2026, 11_39_34 AM.png`) are copied into `trendcoffee/static` by the next build unless moved or
  deleted first. Look once at the ticket text on the real kiosk (tight at the right edge for "Móc khóa TrendAI"; no
  browser was available).
- **Owner gates before `TREND_GIFTS=1` in `.runtime/kiosk.env` and an API restart (ask first); setting the flag alone
  is not enough:**
  - (a) The paid path of a POS order with a gift line was never run live (the 11:54 check created and deleted unpaid
    orders). Take one real gift order of 100,000 đ or more through VietQR payment (and Xu if offered); check that the
    printed invoice shows the gift line at 0 đ and how it appears on the chef ticket. At minimum initiate a QR on a gift
    order and delete it unpaid. If `/payment/initiate` refuses after the create there is no fallback: the POS order
    exists, `service.py` gives `review_required` and no QR.
  - (b) The shop's 15 % voucher must exist BEFORE the first card is handed out with it: percent type, NO cap (the kiosk's
    `payable` accepts only the exact percentage, so a capped voucher gives `merchant_order_mismatch` / `review_required`,
    no QR and a use consumed; spec part 2 is not built), every drink variant listed, both payment methods, uses and
    dates set.
  - (c) One timed read-only `gift_items()` on the live POS (answer size, pagination, latency); the kiosk logs the step in
    the "Merchant checkout … took" line as "gift menu X.XX", and the gift kind as "gift cup|keychain|voucher" (with
    "(create_refused)" after a resend), so an always-voucher fallback is visible.
  - (d) Tell staff that the hidden voucher is suspended while the campaign is on (Settings → Kiosk still shows it as in
    use).
  - (e) The best-seller badge can be taken by the gift products if they enter the branch's weekly top 5
    (`_rank_best_sellers` ranks all POS products). Owner decision; not changed.
- Deferred: the capped 15 % voucher (spec part 2, after the shop creates it and its record is read);
  `campaign_on()` read twice per order (only differs at midnight of a dated campaign); a failed menu read is not
  cached (up to 3 s per order if the POS is slow); `mcp_server.py` still returns `gift` to MCP clients.

Superseded by the campaigns entry below: the gift is now chosen from a campaign, `TREND_GIFTS*` is retired.

## Reward / Marketing campaigns on the dashboard: built in the lab, not live (one side effect in the live database) — 2026-12-09

- **Nothing is committed** (no commit, nothing staged; shared dirty tree on `feat/kiosk-loyalty-qr`) and the feature is
  not live: no restart, no build, no live POS call. **One side effect did reach the live database** (final review I-1):
  the hourly `trendcoffee-menu-sync` timer runs `python -m trendcoffee sync-public`, which builds `Service()`, whose
  `__init__` calls `Campaigns.seed()`. So the 3 campaign tables (`campaigns`, `campaign_stock`, `campaign_log`), the
  one-live index and one seeded DRAFT ("ORDER TREND AI – 100% TRÚNG QUÀ", campaign `f05edead3303`, log line `seeded`)
  exist in the live database since 2026-12-09 15:00 shop time, with no owner yes. Harmless (a draft only; nothing runs
  until Chạy, and the old code ignores the tables); the live draft was left alone. The timers `trendcoffee-menu-sync`
  and `trendcoffee-menu-knowledge` run whatever code is on disk, so any uncommitted schema or seed change reaches the live
  database within the hour. `seed()` now also skips when `campaign_log` holds a `seeded` line, so a deleted seed draft
  does not come back. Spec `docs/superpowers/specs/2026-12-09-kiosk-reward-campaigns-design.md`
  (approved and played back by the owner 2026-12-09), built tests-first in seven tasks with a review each and fix
  rounds for Tasks 4, 5 and 7; this entry is Task 8. Workflow and rules: `docs/workflows/merchant-checkout.md`
  "Reward campaigns (receipt gift)".
- **What was built.** Managers create, edit, run, pause, end and copy campaigns in `/dashboard` → Reward / Marketing
  (`RewardView.tsx`, `CampaignSheet.tsx`, `CampaignForm.tsx`, `CampaignHistory.tsx`, `campaigns.ts`: list, right-side
  sheet with Cài đặt / Báo cáo / Nhật ký, confirm dialog with the go-live gates before Chạy). One campaign at a time
  (a partial unique index in SQLite). Tiers by order total reward a 0 đ POS gift item or a voucher X %, with stock per
  gift item counted when the order is paid, and a fallback voucher. `trendcoffee/campaigns.py` (pure rules),
  `campaign_store.py` (`Campaigns`; tables `campaigns`, `campaign_stock`, `campaign_log` added to `store.py`, no
  existing table changed), `Service._choose_gift` (replaces `campaign_on`/`choose_gift`; `receipt_gift.py` keeps only
  `gift_menu`, `voucher_sentence`, `gift_note`), `MerchantClient.gift_menu_items`, `dashboard.campaign_report` and
  `sales_record` keeping `gift`, nine staff routes in `api.py`, the hidden voucher off exactly when the saved order has
  a gift (`gift_campaign` in Settings → Kiosk), and the guest pop-up reading `item | voucher` + percent
  (`giftReveal.ts`). The saved gift is self-contained, so an edit never changes a placed order. `TREND_GIFTS`,
  `TREND_GIFTS_FROM/UNTIL`, `TREND_GIFT_*_PRODUCT` are retired (one warning logged at start if set); the owner's master
  switch is `TREND_CAMPAIGNS=1` (exactly `1`): without it Chạy is refused (`campaigns_disabled`) and nothing is given.
  The first `Service()` on an empty database (live: the menu-sync timer, 2026-12-09 15:00) seeds one draft (voucher
  15 % / Móc khóa 100,000 đ / Ly 200,000 đ, fallback 15 %), once: a `seeded` log line stops it returning after a
  delete; nothing runs until Chạy.
- **Tests (2026-12-09, Task 8 run).** Backend full run: **1908 passed, 9 skipped, 7 failed, 13 errors** (146 s). All 7
  failures and the 13 errors are outside this feature (each re-run once, same result): the four in CLAUDE.md
  (`test_api::test_real_faq_routing_…`, `test_runtime::test_actual_public_bundle_import`,
  `test_kiosk_runtime::test_greeting_waits_…`, `test_speaker::test_webrtc_speaker_…`), three av-worker/TSE model-load
  tests of another session (`test_av_worker_ready` ×2, `test_av_worker_tse::test_an_av_load_failure_keeps_mossformer2`:
  an extra "CAM++ … failed to load" warning from the local models), and the 13 avatar/ditto collection errors. None of
  them mentions campaign, gift, receipt or dashboard. Feature files: `test_campaigns.py` 23, `test_campaign_store.py`
  15, `test_campaign_api.py` 34, `test_receipt_gift.py` 61 (rewritten for campaigns), plus `test_dashboard.py` 33 and
  `test_hidden_voucher_setting.py` 30; those six files together 196 passed. `ruff check trendcoffee tests` clean;
  `ruff format --check` lists `kiosk.py`, `voice_gate.py`, `tests/test_voice_gate.py` (other sessions' spots, as
  before), nothing of this feature. Frontend: **60 files, 407 passed** (was 363 before the campaigns); lint only the
  known `VoucherScanDialog.tsx` warning; `typecheck` 12 errors and `format:check` 5 files, all in other sessions'
  files (node types in five `*.test.ts(x)`, `member-loyalty.css`, `PaymentQr*`, `QrScanDialog.tsx`,
  `voiceCapture.test.ts`), none in `dashboard/`, `giftReveal*`, `hiddenVoucher*`, `api.ts` or `translations.ts` lines of
  this work.
- **Rulings made during the build** (ledger `.superpowers/sdd/2026-12-09-kiosk-reward-campaigns/progress.md`):
  - No commits; in place, snapshot diffs per task (same as the receipt-gift run); cost if wrong: the owner commits by hand.
  - Models: Tasks 1, 3, 5, 6, 7 sonnet; Tasks 2, 4 opus (database state machine, order/payment path); reviewers sonnet,
    opus for Tasks 2, 4, 7.
  - Pre-flight: Task 3 must not break the service before Task 4, so it ADDED `MerchantClient.gift_menu_items()`
    (product-keyed, None when unreadable) and left the old names; Task 4 switched to it and deleted them. The final name
    is `gift_menu_items` (the plan text says `gift_items`).
  - Pre-flight: import cycle: `campaigns.py` / `campaign_store.py` import `.service` at module level; `service.py`
    imports them lazily, like it does `merchant`.
  - Pre-flight: Task 4's file list also includes `hidden_voucher.py` and the `api.py` wiring of `campaign_running`;
    Task 5 adds the routes.
  - Task 1 carry: callers pass an aware `now`; stored data may be corrupt, so `Campaigns.running()` and `_choose_gift`
    treat an error from `in_schedule`/`pick_tier`/`choose` as "no campaign" and log once.
  - Task 4 review: a campaign order whose gift line the POS refused, with no fallback voucher, is resent with no gift and
    no hidden voucher (option b; the spec says so in two places). Reason: the resend must not change a discount or
    points already saved on the order, and applying the hidden voucher mid-flow re-runs the points clamp on the live
    path for a rare case. Cost if wrong: that guest pays list price, not a silent 10 % off. A test pins it.
  - Task 4 departure kept: `refund_pending` → `paid` is not counted again (`_first_paid` is the one rule for both
    writers, `_save_order` and `staff_update`).
- **Parked minors worth knowing.**
  - Stock: `set_stock` with a huge integer gives an `OverflowError` 500 (cap it, return 400 `campaign_reward`); `start`'s
    UPDATE does not also match `updated_at`, so a save during the POS read could activate an unchecked item; the
    `IntegrityError` → `campaign_conflict` mapping and a raising `gift_items` have no test; delete writes no log line
    (the seeded draft no longer returns after a delete: fixed in the final wave, tests added).
  - Stock editor: a saved overshoot (negative) shown as "-2" sends -1 when only the box is toggled (a rare spurious
    refusal); the log reuses button words in English ("Run", "Resume") instead of past tense; a dead `label` field in
    `actionsFor`.
  - `GET /api/staff/campaigns` scans all orders once per campaign for `given` (fine for a handful); a kept
    `sales_history` row with a malformed shape other than `created_at` (for example no `total_vnd`) could still fail
    aggregation (hand-damaged rows only); a gift item missing from a readable POS menu has no marker in the editor; a
    null POS name makes the slug the reward name; half-typed date/time inputs mean no end / all day; the hint "Trừ khi
    đơn đã trả." reads oddly; a stale notice stays; the `active` fallback badge when `shown_state` raises.
  - Every `Service()` (CLI subcommands, the timers, eval scripts that open a copy of the database) creates the tables
    and seeds once into an empty database, taking a write lock (the live database got this on 2026-12-09 15:00); `list_orders` rows carry `gift` null or absent; `mcp_server.py` still returns `gift` to MCP clients.
  - The old `Voucher 15%` translation key is dead; no component test for the percent/English ticket path; the spec still
    names `MerchantClient.gift_items` in its "Choosing the gift" bullet (the code has `gift_menu_items`).
- **Not done; the owner must decide or do** (nothing here happens by itself):
  0. The live database already holds the 3 tables, the index and the seeded draft (see the first bullet); nothing to
     do, nothing to undo (a draft only).
  1. `TREND_CAMPAIGNS=1` in `.runtime/kiosk.env` and an API restart (ask first, tell the owner before restarting;
     `find trendcoffee Audio/src Visual -name '*.py' -newermt '<last start>'` must list only your files: this work
     touches `service.py`, `merchant.py`, `api.py`, `store.py`, `dashboard.py`, `hidden_voucher.py` which other sessions
     also edit). Until then the live kiosk gives no gift (`.runtime/kiosk.env` sets none of `TREND_GIFTS*` /
     `TREND_CAMPAIGNS`) and the page shows the switch-off sentence.
  2. Ship the dashboard with the dashboard-only build (CLAUDE.md dashboard bullet: `build.mjs` to a scratch folder, then
     after the owner's yes back up the live `dashboard.html` to `.runtime/dashboard-rollback-<name>/`, `cp -n` the
     assets, `cp` the page). Keep the 12-04 sales backup.
  3. The full `npm run build` for the guest pop-up AND the Settings → Kiosk line (it replaces the guest page; owner's
     yes). The shipped bundle (built from HEAD) has no text for the problem `gift_campaign`, so until then staff see a
     blank status line in Settings → Kiosk while a campaign runs, and guests see no on-screen reveal (the gift still
     prints on the POS ticket). Tell staff verbally, or ship the full build before the first Chạy: the owner's call. The three source PNGs in
     `frontend/public/` are copied into `trendcoffee/static` by the next build unless moved or deleted first.
  4. A browser check of the Sheet, Dialog, Select and Tabs portals: only `renderToString` of the pure parts and the form
     was tested; no dev server or build was run, so the whole page has not been seen in a browser (and the ticket text
     is still unseen on the real kiosk).
  5. The receipt-gift go-live gates, now before the first Chạy (the confirm dialog lists (a) and (b)): (a) one real paid
     gift order through VietQR (and Xu), invoice and chef ticket checked; (b) the voucher(s) the shop must create first
     (percent type, NO cap, every drink variant, both payment methods, uses and dates: the 15 % one for the seeded
     draft, and any other percent a manager types); (c) one timed read-only `gift_menu_items()` on the live POS (it
     times ONE read: time it on the live POS before the first Chạy, see the staff-menu note below); (d)
     tell staff the hidden voucher is suspended while a campaign runs (the Settings line needs the full build, item 3); (e) the best-seller badge decision
     (`_rank_best_sellers` ranks gift products too).
  6. The capped-voucher part 2 (spec of the receipt gift), still not built: `payable` accepts only an exact percentage.
  7. Whether an expired `active` campaign should be archived automatically (today it holds the one slot until a manager
     presses Kết thúc; the dashboard now labels it "Hết hạn" and the conflict message names it).
  8. Go-live notes (full text in `docs/workflows/merchant-checkout.md` "Reward campaigns"):
     (a) rolling back with gift orders in flight is unsafe: old code's `validate` requires the exact expected description,
     so after a restart on old code an unpaid or not-yet-printed gift order fails with `merchant_order_mismatch`; first
     press Tạm dừng/Kết thúc (or remove `TREND_CAMPAIGNS` and restart), wait until no unpaid gift order and no waiting
     print job remain, then roll back (old code reading the new tables is safe).
     (b) Ship order: the dashboard build before the API restart only shows an error; the API restart before the dashboard
     build leaves managers unable to press Chạy (safe); the pop-up and the Settings line need the full guest build.
     (c) An expired `active` campaign keeps the one-live slot until a manager presses Kết thúc.
     (d) A refunded gift order keeps its stock count but leaves the report and `given` (the report counts
     `payment_status == "paid"`), so "còn N" can fall one more than "đã tặng" explains.
     (e) Each item-tier checkout adds one staff-menu read (cached 60 s; failures not cached): while the staff menu is
     slow but `POST /orders` works, a checkout of 100,000 đ or more can wait up to 3 s (`GIFT_MENU_TIMEOUT`) before the
     fallback voucher; gate (c) times one read only.

## Dine-in is the default; Trend still asks (live) — 2026-12-10

- Owner request (option 1 of two offered): "Tại quán" lit before the guest answers, Trend still asks
  "tại quán hay mang đi", and a yes with no answer is placed as dine-in.
- Host (`kiosk.py`, `kiosk_checkout`): a checkout without `hold` and no fulfillment now selects
  `at_table` through `kiosk_fulfillment` (first free table) instead of `fulfillment_required`; only with
  the merchant connection. `fulfillment` stays "" until then, so `held_say` still asks. No free table:
  `no_available_tables`, nothing placed, the cart stays. Rules in `kiosk_agents.md` (1685 words) and the
  tool description say so; "Fulfillment must be explicit" is gone.
- Screen: `shownFulfillment` / `fulfillmentReady` (`checkoutSteps.ts`); Cart lights Tại quán, the dock
  pays an unanswered cart, a touch order sends `at_table` with no table label.
- Tests: `tests/test_dine_in_default.py` (5), `checkoutSteps.test.ts` (+3); frontend 411 passed. Backend
  full run 1946 passed, 9 failed, 13 collection errors: the 4 known failures, 4 av-worker/TSE ones and
  `test_open_turn::test_the_kiosk_does_not_act_while_trend_is_speaking` (fails with HEAD `kiosk.py`
  too, so not from this change); another session was editing `voice_gate.py` during the run.
- Browser: the Playwright suite fails on its own fixtures (menu items without `category`; the page
  crashes the same way on the HEAD frontend), so the two assertions updated in `test_browser.py` /
  `test_navigation_browser.py` are unverified. A throwaway check on a scratch build confirmed Tại quán
  lit by default, an unanswered touch checkout sending `at_table` with no label, Mang đi sending
  `takeaway` (checkout intercepted, no order).
- Side effect: a yes that ends in `points_applied` / `total_changed` / `voucher_dropped` has already
  chosen dine-in, so Trend does not ask again for that guest.
- Live: the API restarted at 11:05 (after `db71d26`) with this code; the page was built with
  `npx vite build` at about 11:10 (previous pages in `.runtime/static-rollback-2026-12-10-dine-in/`).
  The open kiosk screen shows it only after a reload. `npm run build` would delete the assets and then
  fail type checks in other tests.

## VoiceGate mid-word CAM++ recheck — 2026-12-13

- Implemented locally. No kiosk restart. CAM++ still rejects at 0.20. Inside a confirmed
  turn, with visible speaking lips (ASD ≥ 0.70), VAD ≥ 0.50, no playback and no other
  talking face, a full fresh score in [0.15, 0.20] can wait up to two 80 ms packets.
  Only a newer window covering the held audio and scoring above 0.20 can release it
  (`kept_soft_voice`). The 0.15 floor is provisional, based on the short dip to 0.161
  in gate-195228-41. Onset and enrolment still use the original checks.
- When the strict path can separate, a fresh CAM++ reject during confirmed speech
  can continue to TSE through ASD 0.50–0.70 with VAD ≥ 0.50 (gate-192330-29).
  A failed separation still silences rejected audio. Solo fast mode keeps its own path.
- Offline replay against d38c5aa on 25 logs (6,621 rows, estimated pauses) recovered
  two packets and routed six more to separation, with no newly rejected packets.
  Simulated both success and failure. The logs contain neither target labels nor
  separated audio, so this measures decisions only. See `tests/test_voice_gate.py`
  (`-k test_cam`). Verify recovered speech and bystander leakage on labelled audio.

## VoiceGate distance and nearby speakers — 2026-12-13

- The kiosk sends the session's `presence_stay_m` to the AV worker at startup.
  A live track qualifies at a positive distance strictly below that value
  (currently 1.0 m). The entry distance and leave timer are unchanged.
- Light-ASD identifies speaking tracks where available. Other tracks can use
  mouth activity. Nearby companions can speak during an owned session
  (`kept_nearby`). They neither replace the owner nor train the owner's CAM++ profile.
- Missing or stale visual evidence, an out-of-range speaker alone, or a mixed
  near/far scene without an identifiable nearby speaker results in silence.
  During detected near/far overlap, only successfully separated owner audio may
  pass. Failed separation never releases that mix. Logs and replays use `voice_scope`.
- Distance comes from tracked faces. Off-camera talkers and incorrect visual
  attribution remain possible. Verify speech retention and leakage with labelled
  recordings at the kiosk. Local tests use simulated tracks and separator output.

## VoiceGate without Silero decisions — 2026-12-13

- The gate worker no longer loads Silero, and neither live gating nor PCM replay
  runs a speech classifier. Nonzero microphone audio is a candidate even for a
  short or quiet word. The session distance, speaking tracks, CAM++ checks and
  separation rules still apply. This supersedes the Silero probability conditions
  in the earlier mid-word recheck. Native Realtime turn detection is unchanged.
- During playback, levels below −38 dBFS cannot start a local interruption.
  Quiet word starts may travel with a confirmed onset. With closed lips, the
  short tail allowance requires at least −38 dBFS. Below −50 dBFS, solo fast
  mode still forwards the original ambient audio without opening a turn.
  The normal enrolment and matching windows exclude levels below −50 dBFS.
- Decision logs now carry `vad: null`. The `speech` field records packet eligibility.
  The log comparison tool can still interpret records predating that field.
  Captured PCM replays use the same activity rule as the worker.
- No device restart. Packet size remains 80 ms. Check ambient noise, barge-in
  and guest retention on labelled kiosk recordings before drawing conclusions
  about real-world speech accuracy or latency.
