# PoE2 Exchange — Currency Market Tracker

A self-hosted "trading terminal" dashboard for Path of Exile 2 currency
prices: polls live exchange data on a timer, stores history in SQLite, and
serves a dashboard with a live ticker, sortable price table, and
price/volume charts per currency.

## How it works

```
poe.ninja (PoE2 currency exchange, undocumented endpoint)
        │  polled every 5 min (configurable)
        ▼
backend/poller.py  →  SQLite (snapshots table)
        │
        ▼
backend/main.py (FastAPI)  →  /api/currencies, /api/currencies/{id}/history, /api/status
        │
        ▼
frontend/ (static HTML/CSS/JS + Chart.js)  →  ticker tape, table, charts
```

**Important caveat about the data source:** there is no official, documented
trade-history API for PoE2. This project uses a poe.ninja endpoint that was
found via browser network inspection (`/poe2/api/economy/currencyexchange/overview`),
not a published API. That means:
- It can change shape or break without notice — `poller.py` parses it
  defensively and logs failures to `/api/status` instead of crashing.
- Be a good citizen: the default poll interval is 5 minutes. Don't drop it
  much lower — poe.ninja is a free community resource, not a paid API.
- GGG's own trade site has no public search API at all, and their
  third-party tool policy restricts automated use of the trade site itself
  — that's why this project goes through poe.ninja's aggregated data
  instead of scraping/automating pathofexile.com/trade2 directly.
- "Volume" here is whatever poe.ninja reports for trade activity on that
  currency pair, not literal share-style trade volume — treat it as a
  relative liquidity indicator.

## Setup — Windows, no commands needed

1. Make sure [Python 3.11+](https://python.org/downloads/) is installed,
   and tick **"Add python.exe to PATH"** during its install.
2. Double-click **`install.bat`** once (sets up everything it needs).
3. Double-click **`start.bat`** any time you want to run the app — it opens
   http://localhost:8000 in your browser automatically.
4. To stop it, close the black console window (or press Ctrl+C inside it).

That's the whole setup. Everything below is the manual/cross-platform
equivalent of what those two files do, useful on macOS/Linux or if you want
to see what's happening under the hood.

## Setup (manual / macOS / Linux)

```bash
cd poe2-market-tracker
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r backend/requirements.txt

# run from the project root so the "backend" package resolves correctly
uvicorn backend.main:app --reload --port 8000
```

Open http://localhost:8000 — the poller fires immediately on startup, so
you should see currencies populate within a few seconds, with 1h/24h %
change appearing once you've been running for that long.

### Configuration

All of it lives in `backend/config.py`, overridable via environment
variables:

| Variable | Default | Purpose |
|---|---|---|
| `POE2_LEAGUE` | `Return of the Ancients` | Must match the current PoE2 league name exactly (check https://poe.ninja/poe2/economy/) |
| `POLL_INTERVAL_SECONDS` | `300` | How often to poll poe.ninja |
| `POE2_DB_PATH` | `backend/poe2_market.db` | SQLite file location |
| `RETENTION_DAYS` | `90` | How long to keep snapshot history |

**When a new PoE2 league starts**, prices will stop updating — set
`POE2_LEAGUE` to the new league's name and restart.

### Sanity-checking the data source manually

If the dashboard looks empty or stale, check `/api/status` first, then test
the upstream endpoint directly:

```bash
curl "https://poe.ninja/poe2/api/economy/currencyexchange/overview?leagueName=Return%20of%20the%20Ancients&overviewName=Currency"
```

If that 404s or returns an unfamiliar shape, poe.ninja changed something —
inspect the network tab on https://poe.ninja/poe2/economy/ to find the new
endpoint/params and update `backend/config.py` / `backend/poller.py`.

## Deploying online

This is one container (FastAPI serves both the API and the static
frontend), so most "deploy a Docker container" hosts work (Fly.io, Railway,
Render, a $5 VPS, etc.):

```bash
docker build -t poe2-tracker .
docker run -p 8000:8000 -v poe2-data:/data poe2-tracker
```

The `-v poe2-data:/data` volume keeps your SQLite history across
redeploys — don't skip it, or every deploy resets your price history.

For anything beyond a single small instance, swap SQLite for Postgres:
change `DATABASE_URL` in `backend/config.py` to a `postgresql://...` URL and
`pip install psycopg2-binary` — the SQLAlchemy models don't need to change.

Before exposing this publicly, also tighten the CORS settings in
`backend/main.py` (currently `allow_origins=["*"]`).

## Extending it

- **More than currencies**: poe.ninja's `itemoverview` endpoints (uniques,
  gems, etc. — see the PoE1 API docs for the general shape) follow a similar
  pattern; add a second poller function and table if you want item prices too.
- **Alerts**: the `/api/currencies` endpoint already computes 1h/24h %
  change — a simple cron/webhook could watch it and ping Discord/Slack on
  big moves.
- **Per-row sparklines**: the table currently shows an up/down indicator
  rather than a full mini-chart per row to avoid firing a history query per
  currency on every refresh. If you want true sparklines, add a lightweight
  `/api/currencies/sparkline-batch` endpoint that returns the last N points
  for all currencies in one query.

## Tech stack

FastAPI + SQLAlchemy + SQLite on the backend, httpx for polling, vanilla
JS + Chart.js on the frontend (no build step required).
