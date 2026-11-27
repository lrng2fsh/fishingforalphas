# Architecture and implementation status

## Production boundaries

Separate the browser workstation, a versioned research API, and isolated research workers.
Use PostgreSQL for tenants, instrument identity, run manifests, strategy specifications, and
journals. Store versioned data snapshots and bulky results in object storage with columnar files.
The browser will receive job status and results through the API. Streamlit is a local prototype.
The initial [local API](../README.md#local-research-api) uses FastAPI 0.165.0 (MIT) and
Uvicorn 0.52.1 (BSD 3-Clause). It exposes the existing research functions under versioned
JSON endpoints. It runs synchronously with request limits and performs no persistence.
Before deployment, add authentication, job isolation, budgets, audit logs, and tenant-scoped
datasets and manifests.

Provider adapters normalize venue, instrument, timezone, interval, open/close timestamps,
availability timestamps, corporate actions, and data revisions. Preserve original provider
identifiers and coverage. Enforce dataset and real-time-feed entitlements on the server.
Require historical universe membership and delisting records before portfolio claims.
Record dataset digests, algorithm versions, config, fees, and execution assumptions with each run.

Use typed strategy specifications for manual and AI-assisted research. Discovery attaches source
URLs and source locations to extracted rules. Generated strategies go through schema checks,
isolated execution, and chronological validation. Use expanding or rolling training periods,
purging and embargo where labels overlap, and an untouched final test. Benchmark forecasts
against simple baselines with fold-local preprocessing.

Options research requires instrument terms, point-in-time quotes, curves, volatility, and settlement
calendars. Keep scenario P/L and Greeks separate from execution accounting. Exposure and pinning
studies must expose their dealer-position assumptions and open-interest publication lag.
ORB needs venue sessions, early closes, executable next-bar fills, and replay before paper orders.
Earnings studies need announcement history as known at the time, option snapshots, and event revisions.

Paper execution needs an auditable order and fill ledger, idempotency, reconciliation, and risk limits.
A live destination requires explicit product-owner approval. SaaS release gates include tenant
isolation, role checks, workload quotas, operational telemetry, backups, and market data entitlements.

## Reuse evaluation

| Project | Upstream terms checked | Fit and adoption gate |
| --- | --- | --- |
| [LEAN](https://github.com/QuantConnect/Lean) | Apache 2.0 | First candidate for event-driven equity, options, futures, and crypto execution. Prototype an isolated worker with pinned runtime and verify timestamps, fee models, futures rolls, and option exercise against fixtures. Review plugin and dataset terms independently. |
| [Vibe-Trading](https://github.com/HKUDS/Vibe-Trading) | MIT | Research-agent UX and tool/reference candidate. Review source provenance, generated strategy validation, and sandbox assumptions before integrating individual components. |
| [Kronos](https://github.com/shiyu-coder/Kronos) | MIT repository code | OHLCV forecasting experiment. Pin and review each checkpoint license and training cutoff. Verify time-safe baselines on the target asset and interval. |
| [VectorBT](https://github.com/polakowo/vectorbt/blob/master/docs/docs/terms/index.md) | Apache 2.0 with Commons Clause for the reviewed upstream version | Rapid vectorized screening. Commercial dependency adoption needs release-specific terms and review. Validate execution parity before comparing results with an event-driven engine. |
| [QuantLib](https://www.quantlib.org/license.shtml) | BSD 3-Clause | Pinned 1.44 for European scenario pricing. Pricing and position Greeks passed benchmark and numerical tests. Other exercise styles, curves, and exchange settlement conventions require separate validation. |
| [CCXT](https://github.com/ccxt/ccxt/blob/master/LICENSE.txt) | MIT | Candidate for read-only crypto adapters. Verify symbol mapping, candle finality, gaps, pagination, and venue-specific terms. |

QuantLib is used by the options prototype. The other projects remain candidates. The optional calendar exporter uses
[exchange-calendars 4.13](https://pypi.org/project/exchange_calendars/4.13/) under Apache 2.0.
Recheck packages, transitive dependencies, model weights, API terms, and distribution rights against
pinned versions before adding each integration.

## Progress

- Delivered CSV-based equity and spot crypto baseline plus a chronological holdout study with a CLI,
  browser prototype and downloadable JSON. The reference simulation uses cash accounting.
- Delivered revision-aware intraday CSV ingestion and cash equity ORB replay with a supplied
  session schedule, including explicit bar availability and early-close support. The optional XNYS
  exporter supplies NYSE sessions.
- Next engineering milestone is a read-only market data adapter, then LEAN parity for session timing, fills, fees, and end-of-session liquidation.
  The [LEAN runtime spike](lean-compatibility.md) passed the upstream sample and surfaced production dependency audit findings.
- Delivered a manual single-expiry options payoff lab with multileg risk bounds, breakevens,
  and JSON export. Added European multi-expiry model P/L, IV shifts, and spot Greeks using
  QuantLib. Point-in-time options-chain transport and contract execution remain pending.
- Delivered a pre-earnings IV research workflow using versioned scheduled events, exchange
  sessions, and IV observations with explicit availability. Ratio-diagonal execution research
  still needs historical option chains, stable universe coverage, and execution costs.
- Delivered a loopback HTTP API for the research workflows. The production workstation,
  authenticated workers, and durable job storage remain open.
- Delivered chain-based GEX, vanna, charm, and OI strike centroids from supplied publications.
  Models expose both timestamps and the assumed positioning sign. SPX pinning calibration
  requires historical point-in-time chains and an independent evaluation dataset.
- Delivered a local SQLite paper-fill journal with transactional cash and position checks,
  idempotent fill IDs, FIFO realized P/L, and manually marked portfolio valuation. Paper order simulation,
  and broker reconciliation remain open.
- AI discovery, forecasting, complete portfolio risk, multi-asset execution, and SaaS deployment
  remain open.

## Market data licensing

[Coinbase's market data terms](https://www.coinbase.com/legal/market_data) restrict third-party
applications, redistribution of derived works, and AI uses under the standard terms.
No Coinbase data adapter or dataset was added. Verify the agreed terms for a provider before
using its data for SaaS display, backtest exports, or AI research.

[Massive's historical open interest](https://massive.com/blog/historical-open-interest-expands-massives-options-data)
and [Databento's equities, futures, and options data](https://databento.com/docs/release-notes/release-notes-data)
are candidates for provider evaluation. Confirm actual availability timestamps, completeness,
symbol mapping, entitlements and permitted derived outputs before using either data feed.
