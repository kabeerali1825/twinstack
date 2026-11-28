# ArchTwin

**Same architecture. Cheaper twin.** Upload an Azure architecture diagram, describe it in plain text, or paste a
Mermaid diagram, draw.io file, ARM template or Bicep file. A team of
agents finds cheaper ways to run the same architecture that still meet its requirements, using **live Azure prices**
in every allowed region, and returns three plans: **Cheapest, Balanced, Safest**. Every price is traced to its Azure
`meterId`, and every rejection cites a Microsoft Learn page.

Built for SSI's Agent-A-Thon. Read-only by design: it never connects to an Azure account.

**Live app: https://archtwin.vercel.app**

| Try it | Cost |
|---|---|
| Open a recorded result: [Web API on AKS (text input)](https://archtwin.vercel.app/?demo=aks-sql-redis) · [Contoso Bookings (diagram input)](https://archtwin.vercel.app/?demo=contoso-bookings) | Free, instant |
| Run your own: paste a description or upload a diagram, then watch each agent work. Click "the example text" or "a sample diagram" to start. | ~1 minute, 3 live runs per hour per visitor |
| Open a result other visitors chose to share (home page, "Recently shared by visitors") | Free, instant |

![Results for the Contoso Bookings diagram: today's $4,925/month vs a $1,030/month cheapest plan, with per-component prices](docs/results.png)

**Reading the savings.** The Cheapest plan takes the lowest-priced option for every component, which can mean a
migration (above, SQL Database to PostgreSQL). Balanced and Safest keep more of today's setup: for Contoso, Balanced
keeps SQL Server on General Purpose with a smaller App Service ($2,491/month, 49% less) and Safest changes only the
database tier ($2,945/month, 40% less);
each plan lists its trade-offs, and every rejected alternative is shown with the rule and Microsoft Learn link that
ruled it out.

## How it works

**System.** The browser drives each run one step at a time and keeps the run state, so a refresh resumes where it
stopped and no request runs long. All AI calls go through the LiteLLM gateway, server-side only; every price comes
from the public Azure Retail Prices API.

```mermaid
flowchart LR
  browser["Browser<br/>keeps run state"]
  subgraph vercel["Vercel (Python function)"]
    direction TB
    frontend["Static frontend<br/>HTML + vanilla JS"]
    api["FastAPI step API<br/>one request per step"]
    agents["Orchestrator + agents<br/>code does the math"]
    data["Data files<br/>limits, snapshots, demos"]
    api --> agents --> data
  end
  redis[("Upstash Redis<br/>shared samples")]
  llm["LiteLLM gateway<br/>Sonnet + Haiku"]
  prices["Azure Retail Prices API<br/>live, every region"]
  browser --> frontend
  browser --> api
  api --> redis
  agents --> llm
  agents --> prices
```

**Agent pipeline.** Each box is one step (one request). The Skeptic can send work back to Service Swap up to twice.

```mermaid
flowchart LR
  read["Read input<br/>Sonnet or Haiku"] --> profiler["Workload Profiler<br/>Haiku"] --> confirm["You confirm<br/>human checkpoint"]
  confirm --> pricer["Pricer<br/>Sonnet + code"] --> scout["Region Scout<br/>code only"] --> swap["Service Swap<br/>Sonnet"] --> skeptic["Skeptic<br/>Sonnet + code"]
  skeptic -. "max 2 reworks" .-> swap
  skeptic --> judge["Judge<br/>Sonnet + code"] --> effort["Total Cost<br/>Haiku + code"] --> model["Pricing Model<br/>code only"] --> plain["Plain chat<br/>Sonnet, no tools"] --> plans(["3 plans"])
  classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
  classDef code fill:#E1F5EE,stroke:#0F6E56,color:#085041
  classDef human fill:#F1EFE8,stroke:#5F5E5A,color:#444441
  class read,profiler,pricer,swap,skeptic,judge,effort,plain ai
  class scout,model code
  class confirm,plans human
```

Purple steps use an AI model, green steps are code only, gray is you. After a rework, the new alternatives go
through the Pricer and Region Scout again before the Skeptic sees them.

| Agent | Model | Job |
|---|---|---|
| Diagram Reader | Sonnet (vision) | Reads Azure icons and labels into a component list, with a confidence per item |
| Parser | Haiku | Same, from text or Mermaid; draw.io, ARM and Bicep files are first extracted exactly by code (`app/formats.py`) |
| Workload Profiler | Haiku | Asks only what's missing (traffic shape, uptime, data size, team skills) |
| You | | Check and edit the component list and answer the questions before anything is priced |
| Pricer | Sonnet | Picks which real price meters each option is billed on, from a menu of live rows (it cannot invent a SKU) |
| Region Scout | code | Prices every meter in every allowed region; a region counts only if every meter is sold there |
| Service Swap | Sonnet | Proposes better-fitting services and SKUs (e.g. AKS + nodes -> Container Apps) |
| Skeptic | Sonnet + code | Rejects options that break a documented limit (only rules in `data/service_limits.json`), plus code checks for options that can't be priced or aren't cheaper |
| Judge | Sonnet + code | Code computes the cheapest single-region plan; the Judge picks Balanced and Safest and explains all three |
| Total Cost | Haiku + code | Estimates ops and migration hours per option; code prices them at `OPS_RATE_USD` (default 60) |
| Pricing Model | code | Each plan with 1- and 3-year reservations or savings plans, and Azure Hybrid Benefit for SQL licences |
| Plain Chat | Sonnet, no tools | The same question asked of a plain AI chat, shown next to ArchTwin's numbers for comparison (never used in a plan) |

Results also show today's architecture and each plan as diagrams (changed parts highlighted), can be downloaded
as a Markdown report or PDF, and can be shared as a sample on the home page (opt-in; the 5 newest are listed).

**The LLM decides, the code calculates.** All price lookups, unit conversions, monthly math, totals and savings are
plain Python. Each step is its own short HTTP request; the browser keeps the run state, so a run survives a refresh.

## Price accuracy: checked against the Azure Pricing Calculator

Today's design from both samples was entered by hand into the official
[Azure Pricing Calculator](https://azure.microsoft.com/pricing/calculator/) on 28 Nov 2026 (USD, pay-as-you-go,
licences included), and each line compared with ArchTwin's price for it.
**9 of 11 lines match to the cent; the other 2 are within 0.5%; both totals are within 0.05%.**

| Sample | Component | ArchTwin | Calculator | Difference |
|---|---|---:|---:|---:|
| Web API on AKS (West Europe) | AKS Standard tier (uptime SLA) | $73.00 | $73.00 | 0 |
| | 3 × D4s v5 Linux nodes | $503.70 | $503.70 | 0 |
| | SQL Database General Purpose 4 vCore (compute + licence) | $780.82 | $780.82 | 0 |
| | Redis Premium P1 | $405.15 | $404.42 | +0.18% |
| | **Total** | **$1,762.67** | **$1,761.94** | **+0.04%** |
| Contoso Bookings (North Europe) | Front Door Standard (base fee) | $35.00 | $35.00 | 0 |
| | App Service P2 v3 Linux × 2 | $490.56 | $490.56 | 0 |
| | Functions Premium EP1, 1 always-ready instance | $152.31 | $152.31 | 0 |
| | SQL Database Business Critical 8 vCore (compute + licence) | $4,003.46 | $4,003.46 | 0 |
| | SQL Database Business Critical storage, 250 GB | $68.75 | $68.75 | 0 |
| | Redis Standard C2 | $164.25 | $163.52 | +0.45% |
| | Blob Storage Hot LRS, 500 GB | $11.00 | $11.00 | 0 |
| | **Total** | **$4,925.33** | **$4,924.60** | **+0.01%** |

- **Redis:** the Retail Prices API returns $0.555/hour for P1 and $0.225/hour for C2; the calculator uses $0.554 and $0.224.
- **Database storage** is priced when the input states a size (SQL Database General Purpose / Business Critical,
  PostgreSQL and MySQL Flexible Server, doubled for an HA standby). The AKS sample states none, so none is priced.
- **Not priced by ArchTwin** (usage the input doesn't state, so it's left out rather than guessed): Front Door and blob
  traffic and operations, and VM OS disks. The calculator adds these from its defaults when you fill them in.
- **To repeat the check:** the calculator pre-selects 3-year reservations and Azure Hybrid Benefit for some products
  (SQL Database, for one); switch them to pay-as-you-go to compare with "today" prices.

## Live check: a 9-component architecture end to end

Larger inputs are the slowest runs, so this one was run on the live app on 28 Nov 2026 (answers to the confirm-step
questions left at "Not sure"):

> Line-of-business app in East US. Azure App Service P1v3 Linux web app, 1 instance. Two Azure SQL Databases: General
> Purpose 4 vCore with 200 GB, and General Purpose 2 vCore with 100 GB. A Storage Account queue, under 1 million
> messages a month. Azure Batch with a pool of 2 Standard_D4s_v5 VMs running in business hours. Azure Functions
> Premium EP1 processing the queue. Power BI Embedded A1 for a dashboard viewed by 10-100 users. Key Vault for
> secrets. Azure Cosmos DB with 400 RU/s provisioned for reporting. Data must stay in the US.

| Check | Result |
|---|---|
| Components read / regions searched | 9 / 9 US regions |
| Step requests (one per agent step, incl. one Skeptic rework round) | 17, all succeeded |
| Slowest step request | 17.7 s (Vercel's limit is 300 s) |
| Options that couldn't be priced | none |
| Today → Cheapest / Balanced / Safest | $2,449.59 → $1,265.60 (−48%) / $1,790.61 (−27%) / $2,244.61 (−8%) |
| AI calls and cost | 12 calls, $0.26 |

Two problems this run found earlier were fixed first: the step after the confirm screen ran past the 60 s limit
`vercel.json` used to set (now 300 s; price lists are also downloaded in parallel), and Service Swap proposed Power BI
Pro, a per-user Microsoft 365 licence with no Azure meter to price it (it now proposes only Azure-billed options, so
Power BI Embedded A1 keeps no alternative: it's the smallest size).

## Scenario tests (28 Nov 2026)

Every input type, region group and user flow was run end to end before submission. "Live" means the deployed app;
"local" means the same code on a dev machine with the same models and live Azure prices (used where the live
app's per-visitor run limit would have slowed testing).

**Inputs and regions**

| Input | Region group (regions searched) | Where | Today → Cheapest / Balanced / Safest |
|---|---|---|---|
| Text, example AKS app | EU (8) | live | $1,762.67 → $328.45 / $730.08 / $970.98 |
| Diagram image, Contoso sample | EU (8) | live | $4,925.33 → $889.32 / $1,467.63 / $1,618.86 |
| Text, 9 components (see above) | US (9) | live | $2,449.59 → $1,265.60 / $1,790.61 / $2,244.61 |
| ARM template, 12 resources, Southeast Asia | Asia Pacific (7) | live | $1,791.20 → $722.05 / $1,330.42 / $1,740.83 |
| Text, serverless SQL, Australia East | Australia (2) | live | $869.81 → $128.15 / $262.21 / $418.28 |
| Text, web shop in Switzerland North | Europe (12) | local | $805.78 → $161.68 / $381.00 / $662.84 |
| Text, AKS + PostgreSQL in UK South | UK (2) | local | $1,205.15 → $529.06 / $839.14 / $1,156.97 |
| Text, VMs + SQL Business Critical in Canada | Canada (2) | local | $2,672.08 → $448.78 / $597.12 / $1,838.07 |
| Mermaid, event pipeline in UK South | UK (2) | local | $302.82 → $86.71 / $125.09 / $238.68 |
| draw.io, `tests/fixtures/formats/shop.drawio` | EU (8) | local | $701.94 → $193.99 / $368.49 / $442.06 |
| Bicep, `tests/fixtures/formats/api.bicep` | EU (8) | local | $1,286.92 → $406.01 / $655.87 / $1,028.50 |

**User flows (live)**

| Flow | Checked |
|---|---|
| Confirm screen | Changed a count (3 → 4 nodes), added a component, answered all 3 questions, switched EU → Europe: all used in pricing |
| Refresh mid-run | The same run resumed from Region Scout and finished |
| Share as a sample | In-page confirm (no browser dialogs); the result is first on the home page without a refresh |
| Results page | 3 plan tabs (totals add up), meter IDs in expanded rows, architecture diagrams, commitments, people cost, plain-chat comparison, rejections with Microsoft Learn links, agent log |
| Downloads | Markdown report (8 sections, 28 meter IDs); PDF (6 A4 pages) |
| Home page | Sample cards and `?demo=` links, recently shared list, no console errors |
| Bad input | Empty or too-short text, non-image upload, pricing before confirming: each refused with a clear message |
| Phone (375 px) and dark mode | Home and results fit without sideways scrolling; both themes render |

Bugs these tests found were fixed before submission: requests past Vercel's time limit on large inputs, a race when
runs start at the same moment, per-user licences proposed as alternatives, serverless SQL charged a separate
licence, zone-redundancy rates applied when zone redundancy was off, a template's SQL max size not read, and
Application Gateway v2 fixed cost and capacity units.

**Known limits.** The per-visitor run limit is counted per server instance, so it's a soft limit; the hard guard is
the spend stop (`SPEND_STOP_USD`), read from the gateway. Usage an input doesn't state (storage size, traffic, OS
disks) is left unpriced and out of the plans rather than guessed, and the log says so. Plans can differ between runs
of the same input, since the AI proposes the alternatives; every price is still a live Azure meter.

## Run locally

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt pytest uvicorn
copy .env.example .env        # then put your LiteLLM key in .env
.venv\Scripts\python -m uvicorn api.index:app --reload --port 8000
```

Tests run offline from recorded LLM replies and price snapshots: `.venv\Scripts\python -m pytest`.

## Deploy (Vercel)

Import the repo in Vercel, then set these environment variables: `LITELLM_API_KEY`, `LITELLM_BASE_URL`,
`MODEL_SMART`, `MODEL_FAST`, and optionally `LIVE_RUNS_ENABLED` (set `false` to pause live runs),
`SPEND_STOP_USD` (default 23), `LIVE_RUNS_PER_HOUR` (default 3) and `OPS_RATE_USD` (default 60).

Shared samples need a free [Upstash Redis](https://upstash.com) database: set `UPSTASH_REDIS_REST_URL` and
`UPSTASH_REDIS_REST_TOKEN` (or connect it from Vercel's Storage tab, which sets `KV_REST_API_URL` / `KV_REST_API_TOKEN`).
Without them the Share button is hidden and everything else works. Sharing makes no AI calls.

## Budget guards

At most 18 AI calls per run (a typical run makes 9-13); live runs limited per visitor; live runs stop when the key's total spend (read from the
gateway) reaches `SPEND_STOP_USD`; saved examples cost nothing to view.

## Data

Azure Retail Prices API (public, no login), a catalog of all 192 billing service names
(`scripts/build_service_catalog.py`), and hand-checked service limits with Microsoft Learn links. Example
architectures are made up.
