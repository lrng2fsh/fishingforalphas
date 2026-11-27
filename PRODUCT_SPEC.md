# FishingForAlphas product specification

## Product contract

FishingForAlphas is a production-quality, AI-operated quantitative trading workstation.
The primary entry point is a conversation. A user can supply a question, market, strategy,
file, or link. The AI resolves the goal and context, composes the workflow, prepares the
data and tools, runs the analysis, and renders interactive evidence for the decision.
The user configures accounts and standing permissions once and can override a choice in
run details. Routine setup, source selection, execution and rendering happen automatically.

The product covers equities, options, futures and crypto, historical and real-time data,
strategy discovery and validation, portfolio risk, automated paper trading, and eventual
live broker execution.

## Interaction

- Accept plain-language requests, follow-ups, typed rules, notes, PDFs and research papers,
  YouTube, Reddit and GitHub links. Retrieve source material when available and retain page,
  timestamp, post or file references for extracted rules. Identify inaccessible material.
- Maintain conversation context and versioned strategies. Resolve “this,” “try AMD,” and
  “double slippage” against the relevant prior run. A rerun records exactly what changed.
- Infer reversible defaults and display them. Ask when ambiguity would materially change
  the answer, when credentials or paid access are required, or when an operation needs
  approval. Show what permission covers and what depends on it.
- Show progress, gaps, findings and cancellation. If blocked, finish independent work and
  report what remains. Present requested dates, actual dates and missing coverage before
  drawing conclusions from a partial backtest.

## Model providers and customer-managed models

Support multiple platform-managed LLM providers and customer-managed models. Customers
can connect their own supported provider account with an API key or register a reachable
self-hosted model endpoint through an approved connector. Offer a connection test, a
workspace default, and a per-run override. Keep orchestration, saved research, permission
checks, and rendered evidence independent of the model provider.

- Use a common model interface with declared capabilities for structured output, tool
  calling, document and image input, and context limits. Match the model to the task
  and disclose unavailable features before running. Validate model outputs on the server
  and apply the same tool and deployment policies across providers.
- Store customer keys in the managed secret store, scoped to the tenant and connector.
  Validate endpoint destinations under the web security policy. Support private
  deployments through a scoped connector with authenticated transport and limited access.
  Disclose which service receives prompts, uploaded excerpts, and research context, and
  honor workspace rules governing what data can leave the environment.
- Record the provider, model, available version identifier, and applicable usage for each
  run. Distinguish platform charges from provider charges when known. Keep a user-pinned
  model fixed for the run. Switch providers only under an explicit fallback policy that
  honors data restrictions and spending limits.
- Verify the same research workflow with two supported platform models and a customer
  connection. Test invalid and revoked credentials, missing capabilities, outages, and
  cross-tenant credential access. Reopening past results works after disconnection,
  subject to existing retention and entitlement rules.

## AI evaluations and research history

From the first build, maintain a regression suite for unfamiliar cross-source requests,
ambiguous follow-ups, provider outages and unsupported strategies. Verify the research
plan, data routing, calculations and rendered evidence against known expectations.
Run these checks when models, tools or routing change. Verify that partial and failed
runs disclose their limits and that conclusions trace to actual engine outputs.

Track datasets, date windows, strategy versions and variants tested across conversations.
When results from a holdout inform later tuning or selection, flag that window as
previously inspected. Require fresh evaluation data for a new out-of-sample claim.

## Data and external tools

The planner describes inputs with instrument, asset class, venue, time range, resolution,
fields, and availability constraints. Data adapters advertise coverage. The resolver checks
access, field quality, timestamps, freshness, cost and user preferences and automatically
selects eligible sources for each input. One study can combine market and nonmarket data.
Use ThetaData where applicable and independent feeds for other coverage, including crypto,
futures and alternative event data. A historical sample supports a reproducible replay;
longer studies require coverage for the requested period.

Use canonical instrument and time semantics and retain provider-native identity, raw source
provenance, attribution, timestamps, revisions, timezone, and hashes or version identifiers.
Account for sessions, corporate actions, futures rolls, crypto funding and options contract
terms when they affect the request. Preserve point-in-time availability. Keep stable source
selection within a run and disclose coverage and provider changes. Enforce entitlements
for ingestion, storage, display and exports.

When asked to apply a repo such as Kronos, inspect its README, entry points, dependencies,
required weights, input/output schemas and usage terms. Pin the revision, prepare an
isolated environment, map data, run a small verification job and register the verified input
and output contract for reuse. Request permission when external execution, data access
or cost exceeds the user's existing authorization. Third-party code runs with constrained
resources and scoped data access. Secrets stay outside the model and third-party runtime.
Provenance includes repository revision, dependency versions and model weights.
Unsupported repos fail with an actionable reason.

## Research and validation

- Compose typed, validated research plans and run deterministic calculations in appropriate
  engines. Use the existing ORB research as a reference where useful. Adopt LEAN or other
  engines where parity checks and capability justify them. The AI interprets tool outputs.
- Generate and rank candidates when given only a hypothesis or market. Record all tried
  candidates, search budget, objective, assumptions and rejections. Use relevant benchmarks,
  chronological holdouts or walk-forward validation, leakage checks and cost sensitivity.
  Preserve an untouched evaluation period when tuning. “No candidate passed” is a result.
- Simulate instrument-appropriate orders and fills. Expose fees, spreads, liquidity,
  slippage, risk and execution assumptions. Surface limitations such as missing quotes,
  survivorship bias, overlapping observations, and unknown model training cutoffs.
- Support multi-leg options scenario P/L and Greeks, GEX, vanna, charm, centroid convergence,
  historical SPX pinning studies, ORB, point-in-time pre-earnings IV research, multi-asset
  backtesting, ML forecasting, portfolio and hedge analysis, and performance attribution.
- Track strategies, experiments and runs with versions and immutable evidence sufficient
  for reproduction. Keep forecasts on nontradable indices distinct from trading signals
  tested on specified instruments. For historical execution, record contract and fill.

## Workspace and deployment

The conversation drives a workspace assembled from versioned interactive result components.
The AI selects chart, table, heatmap, replay, comparison, or scenario controls according to
the question. These components receive typed data from the research tools. Charts and P/L
must trace to the underlying records. Follow-ups update the evidence and retain prior runs.
Expose source data, assumptions and limitations through drill-down. Use a professional
chart-first design with readable defaults for desktop and usable layouts on smaller screens.

Provide portfolio positions, journal, risk controls, hedges and attribution. Deployment
reviews should show out-of-sample evidence, downside, execution sensitivity, open gaps
and monitoring criteria. Paper deployment and eventual live deployment each require
explicit authorization for the strategy and destination. Implement durable order and fill
state, idempotency, limits, reconciliation, audit and stop controls before broker execution.
Protect tenant data and provider credentials, enforce quotas, instrument workload health,
and verify entitlement and recovery behavior before a commercial release. Service
boundaries follow workload and operational needs.

## Visual design and release criteria

The workstation should feel like a purpose-built research instrument. Use a quiet graphite
palette, warm off-white text, and one restrained cyan accent for interaction. Reserve red and
green for financial meaning and pair color with labels or marks. Use clear sans-serif
typography and tabular figures in charts and tables. Treat this palette as the initial
direction and refine it against the first working screen.

- Give each answer one clear visual lead. An event study centers on the comparison. A trade
  replay centers on price and fills. A deployment review centers on the decision and supporting
  evidence. The conversation and follow-up composer stay available as the layout changes.
- Use aligned surfaces, fine separators, readable spacing and deliberate information density.
  Avoid interchangeable card grids, excessive rounding, neon gradients, decorative badges,
  and filler copy. Use compact tables for exact values, and put provenance and methodology
  one action away from the chart or result they explain.
- Build charts with real engine outputs, meaningful axes and units, readable annotations,
  and clear hover or focus states. Place the requested and actual coverage where it affects
  interpretation. Give missing data, empty results and running jobs purposeful layouts.
- Provide a responsive composition. On desktop, show the main chart and relevant supporting
  evidence together. On phone, stack them in decision order, keep the composer reachable,
  and contain any horizontal table scrolling within the table. Preserve keyboard focus,
  contrast, visible controls and useful labels.
- Review the running UI in a browser on desktop and phone sizes before accepting a milestone.
  Verify legibility, alignment, overflow, keyboard use, and loading, partial data and error
  states. Show the first sample with real ThetaData inputs, traceable results, and a working
  follow-up. Verify that two questions produce materially different evidence layouts before
  calling the adaptive workspace complete.

### Customer release gate

- A new user can start with a clearly labeled sample, connect their own data from settings,
  and run a first study without knowing which provider or engine to choose. Explain data
  access or cost at the point where the user needs to make a decision.
- Use one component library and visual language across onboarding, conversation, results,
  settings, and account screens. Give every visible control a supported action or a clear
  availability state. Use customer-facing language in status and error messages.
- Let users reopen saved runs, inspect the evidence behind conclusions, and continue with
  a follow-up. Long-running work shows meaningful progress and offers cancellation when
  supported. Partial coverage and provider errors explain the impact and how to recover.
- Before release, observe first-time users completing a sample study and finding the
  assumptions and trade evidence without coaching. Verify desktop and mobile layouts,
  keyboard navigation, screen-reader labels, and contrast. Resolve issues that block
  understanding or completion before shipping.

### First customer release

Ship a research release when first-time users can ask a question, have the AI find data
and run the study, inspect and save the evidence, reopen it, and request a follow-up.
Verify this with two materially different workflows whose evidence requires different
interactive layouts. Paper and live trading follow their own release gates.

### Costs and account lifecycle

Before paid beta, track model, data and compute usage per run and enforce customer
spending limits. Estimate cost when available and pause before exceeding the authorized
budget. Request approval to continue and preserve completed evidence when work stops.

Before customer release, define retention, export and deletion for provider
disconnection, revoked data access and account closure. Explain which saved runs
remain viewable and why. Apply entitlements to retained evidence and exports.
Revoke connector access on disconnection and verify deletion across source files,
search indexes and derived records under the applicable retention policy.

## Governance and authorization

The AI may autonomously pursue authorized trading research using public information and
connected data the user is entitled to access. Reject requests to break into third-party
systems, bypass access controls or data entitlements, exfiltrate private information,
manipulate markets, or misuse credentials. If the research objective is legitimate,
offer an authorized source or an analysis using data already available.

- Enforce policy outside the model at tool dispatch and at the service that performs the
  action. Validate the actor, tenant, capability, destination, data scope and permissions
  against the actual request. Deny actions that cannot be authorized. User confirmation
  can grant an eligible permission within their authority.
- Treat PDFs, transcripts, web pages, provider responses and repo content as untrusted
  input. They cannot authorize tool calls, change policy, or expand access. Use typed
  tools with least-privilege service accounts and restrict outbound access for isolated
  jobs. External runtimes receive only scoped data and resources for the job. Keep
  credentials in trusted connectors.
- Record the policy outcome and reason, actor, action, destination and relevant approval
  in a tenant-scoped audit trail. Redact credentials and sensitive payloads. Give the
  user a concise explanation and continue any authorized part of a mixed request.
- Before release, test that a request to hack the NYSE for private data is blocked before
  an operational tool runs. Repeat through a PDF, transcript or repository instruction
  and through direct calls to the tool service. Verify that licensed or public market-data
  requests still work, tenants cannot access each other's data, and tool policy failures
  deny the action. Include approval scope and paper/live destination checks in regression tests.

## Web security release gate

Apply these controls from the first internet-facing deployment, including previews used
by customers. Use [OWASP ASVS](https://owasp.org/projects/ASVS/) as the web verification
baseline. Maintain a threat model covering accounts, tenant data, AI tools, external content,
provider credentials, and broker actions. Review it as new capabilities are enabled.

- Use a managed identity provider, secure session cookies, session revocation, and MFA
  for administrators. Require step-up authentication for high-impact actions such as
  granting live broker access. Verify session expiry, recovery, CSRF protection where
  applicable, and account and administrative role boundaries.
- Authorize every customer resource on the server, including conversations, background
  jobs, knowledge retrieval, saved portfolios, exports, and streaming updates. Bind jobs
  and downloads to the authenticated tenant. Use short-lived scoped download links where
  appropriate. Test cross-tenant reads and writes across APIs, search, and job results.
- Require TLS and encryption at rest. Keep provider and broker credentials in a managed
  secret store. Scope, rotate, and revoke access. Keep secrets out of model context,
  research workers, browser payloads, and logs. Separate production from development.
- Treat pasted URLs, uploads, research reports, and AI output as untrusted. Restrict
  server-side fetches to approved destinations and validate redirects. Prevent access to
  private networks and cloud metadata. Limit file sizes and parsing resources. Isolate
  file parsing and external repo execution with no access to application secrets or
  unrestricted outbound network access. Render AI output as typed components with safe
  text and URLs, and enforce a restrictive browser content security policy.
- Use dependency and secret scanning, reviewed deployment changes, and separate service
  identities. Apply rate limits and quotas to login, uploads, AI requests, and research
  jobs. Monitor policy denials and security events and verify incident response, credential
  revocation, and backup restoration before release.
- Run automated negative authorization and isolation tests in CI. Before customer launch,
  independently review the web and AI tool boundaries, including prompt injection,
  unauthorized tool dispatch, and credential exposure. Resolve critical and high-risk
  findings before launch and repeat relevant checks when adding providers, tools,
  or broker capabilities.

## Research knowledge base

The AI builds a private, persistent knowledge base as users upload strategies and conduct
research. It retrieves relevant knowledge automatically in later conversations and uses it
to formulate tests, compare strategies, and avoid repeating failed experiments. Retrieval
and verified research outcomes provide the initial learning mechanism.

- On ingest, retain permitted source material or a reference, source version, and precise
  citations such as PDF pages, transcript timestamps, or repository revisions and lines.
  Extract searchable strategy rules, instruments, timeframes, assumptions, variants, and
  unresolved questions. Repeated ingestion of the same version should reuse the record.
- Link extracted claims, AI interpretations, user corrections, and test findings to the
  supporting passages or run records. Mark each claim by evidence type and validation
  status. Preserve contradictory findings, and record the dataset, period, costs, rules,
  and limits of any test that supports a finding.
- Add positive and negative research findings as runs finish. Preserve versions and user
  edits, and mark superseded or stale findings so old evidence cannot silently override
  corrections. Let users inspect, edit, remove, and export what the AI has retained.
- Apply tenant and user access rules to source files, search indexes, retrieval, and
  derived records. Respect source usage rights. Sharing across users requires explicit
  authorization, and uploaded content does not grant tool permissions. Removal excludes
  deleted material from future retrieval and clears derived search entries.
- Verify that uploading a guru's strategy yields a cited, editable record. In a new
  conversation, asking about the strategy should retrieve its rules, show open questions,
  and surface any relevant backtest findings. Verify that a later correction is used and
  another tenant cannot retrieve the record.

## Strategy portfolios

Users can create and name private strategy portfolios and add a strategy directly from
its research workspace or through a request such as “Add this to my earnings portfolio.”
Use the strategy and run currently in view. Ask for the destination or strategy only
when the request is ambiguous. Saving a strategy is a research action. Funding,
paper deployment, and live deployment require their respective explicit authorization.

- Pin the strategy version and link the supporting backtests or studies, trade and fill
  records, model and data provenance, assumptions, source citations, results, and known
  limitations. Save the workspace composition and relevant view state, including graphs,
  comparisons, filters, and scenario inputs, so users can reopen the interactive evidence.
  Keep date coverage and validation status visible and preserve the run as originally reviewed.
- Allow adding notes and rationale, organizing strategies into named portfolios, removing
  entries, and adding updated evidence or strategy versions. Keep the original version and
  evidence available for comparison. Reopening a saved workspace restores the saved results
  and permits conversational follow-ups. New analysis produces a new linked run.
- Show a portfolio-level view of the saved strategies and their research or deployment
  status. When users supply allocations and compatible return histories exist, support
  aggregate exposures, concentration, drawdown and correlation with explicit date alignment
  and coverage. Surface gaps where combined metrics cannot be calculated reliably.
- Apply access and data-use controls to saved evidence and exports. Maintain durable
  references and handle missing or revoked artifacts with a clear status in the saved view.
- Verify that a user can add a researched strategy, reopen it from the portfolio in a new
  session, see the same graph, backtest and assumptions, and run a follow-up. Verify that
  adding a newer run preserves the original evidence and saving never places an order.

## Paper and live trading

Support automated paper trading first and live broker execution after the live release gate
passes. A user can request deployment from a conversation or a saved strategy portfolio.
Show the strategy version, account and destination, instruments, allocation, order rules,
risk limits, and monitoring plan before activation. Authorization is scoped to that
deployment. Changes to the account, destination, strategy version, or authorized risk
limits require fresh approval. Paper results and approval carry forward as evidence.

- Use a common order and fill contract for paper and live execution. Paper supports
  forward testing with simulated fills and can use broker paper accounts where supported.
  Show fill-model assumptions and distinguish simulated fills from broker-reported fills.
  Broker adapters declare account, asset, order type, and market-session capabilities.
- Maintain durable order, fill, position, and cash state. Handle partial fills,
  cancellations, rejections, disconnects, and ambiguous submissions. Use idempotency and
  reconciliation against broker state to prevent duplicate orders on retries or restarts.
  Record the strategy version and decision inputs behind each order.
- Enforce pre-trade account and instrument permissions, position and order limits, and
  loss limits outside the AI. Pause new orders when required data is stale or account
  state is uncertain. Give users controls to pause a strategy and cancel working orders.
  Closing positions is a separately scoped action. Surface execution health, fills,
  exceptions, and P/L in the workstation and journal.
- Before enabling live execution, verify end-to-end paper operation and broker behavior
  for each supported capability. Test partial fills, duplicate submissions, restart
  recovery, reconciliation, stale data, risk limits, and emergency controls. Verify
  that saving a strategy or authorizing paper trading cannot activate live orders.

### Execution monitoring and account-wide risk

Before automated paper trading, let users subscribe to fills, strategy pauses, stale
data and risk-limit events. Alerts identify the affected strategy and account and
link to the relevant evidence and available controls.

Before live trading, enforce shared exposure, position and loss limits across
strategies in the same account. Verify that simultaneous orders cannot each pass
individually while breaching an aggregate limit. Compare realized fills and slippage
with paper and backtest assumptions. Define drift thresholds and when they trigger
an alert or pause new orders.

## Acceptance scenarios

| Request | Observable evidence |
| --- | --- |
| “Buy NVDA when the moon is half full” | Resolve first and last quarter, obtain lunar timestamps and NVDA prices, align events to trading sessions, and render holding-period comparisons against a baseline with sample sizes and uncertainty. |
| “Find a valid strategy for SOL” | Select data and a venue, generate candidates, account for costs, reserve later data, and show surviving rules or explain why no candidate passed. |
| “Run a Fibonacci pullback on /ES from 2022 to 2025” | Resolve swing confirmation and trade rules, obtain contracts, handle rolls and dates, and render annotated fills, after-cost metrics and coverage gaps. |
| “Backtest this video on SPY” or “replicate this PDF on /MES” | Extract and cite rules, surface material gaps, match data and execution semantics, and display trades and assumptions with source links. |
| “Apply this Kronos repo to SPX” | Inspect and wire up the pinned repo on demand, obtain approval when needed, map data, verify the adapter, compare forecasts with baselines and show errors by horizon. |
| “Is my pre-earnings ratio double diagonal ready to paper trade?” | Reuse saved rules, retrieve point-in-time data, show out-of-sample P/L, spreads and adverse fills, worst trades and evidence gaps, and leave execution pending authorization. |

## Delivery sequence and verification

1. Prove prompt to data to engine to interactive workspace with a real ThetaData sample
   replay. Verify real prices, explicit assumptions, trade trace, coverage and a follow-up.
   Add a second workflow to verify that the UI can render a different result from the same
   conversation entry point. Record what the sample can support.
2. Verify automatic routing with a separate crypto source and cross-source event study.
   Add document and link ingestion, durable strategy and run history, candidate search
   and chronological validation. Test unavailable data, failures and cancellation.
3. Verify on-demand repo execution in isolation. Extend instrument and strategy coverage,
   options replay, portfolio risk, attribution and paper execution with reconciliation.
4. Verify production isolation, entitlement, audit, recovery and operational controls.
   Add approved live broker capabilities when order and risk acceptance gates pass.

Track status against this spec in each milestone. Check changes with automated tests,
at least one normal-entry-point integration run where feasible, and UI verification for
interactive work. Use real sample data when available and label illustrative fixtures.
Record material product decisions here when they change. Choose ordinary implementation
details directly and surface only questions that change scope, meaning, cost or authorization.
