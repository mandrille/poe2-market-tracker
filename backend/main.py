import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import config
from .database import engine, Base, get_db, SessionLocal
from .models import Currency, Snapshot
from .poller import poller_loop, poll_once, get_poll_status
from . import schemas

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("poe2_tracker.main")

_poller_task: Optional[asyncio.Task] = None


def _migrate_schema():
    """Tiny idempotent migration: add columns introduced after the DB was first
    created. SQLAlchemy's create_all won't ALTER existing tables, so we do it by
    hand. Safe to run on every startup."""
    from sqlalchemy import text, inspect
    inspector = inspect(engine)
    try:
        cols = {c["name"] for c in inspector.get_columns("currencies")}
    except Exception:
        return  # table doesn't exist yet; create_all will handle it
    if "category" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE currencies ADD COLUMN category VARCHAR DEFAULT 'Currency'"))
        logger.info("Migrated: added currencies.category column")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _migrate_schema()
    global _poller_task
    _poller_task = asyncio.create_task(poller_loop())
    logger.info("Started background poller for league '%s' every %ss", config.LEAGUE_NAME, config.POLL_INTERVAL_SECONDS)
    yield
    if _poller_task:
        _poller_task.cancel()


app = FastAPI(title="PoE2 Market Tracker", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this before deploying publicly
    allow_methods=["*"],
    allow_headers=["*"],
)


def _closest_value_before(db: Session, league: str, currency_id: str, before: datetime):
    row = (
        db.query(Snapshot)
        .filter(Snapshot.league == league, Snapshot.currency_id == currency_id, Snapshot.fetched_at <= before)
        .order_by(Snapshot.fetched_at.desc())
        .first()
    )
    return row.primary_value if row else None


def _pct_change(current: Optional[float], previous: Optional[float]) -> Optional[float]:
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 2)


@app.get("/api/status", response_model=schemas.StatusResponse)
def status():
    s = get_poll_status()
    return schemas.StatusResponse(
        league=config.LEAGUE_NAME,
        poll_interval_seconds=config.POLL_INTERVAL_SECONDS,
        last_success_at=s["last_success_at"],
        last_error=s["last_error"],
        last_error_at=s["last_error_at"],
        currencies_tracked=s["currencies_tracked"],
    )


@app.get("/api/currencies", response_model=list[schemas.CurrencyLatest])
def list_currencies(db: Session = Depends(get_db)):
    league = config.LEAGUE_NAME

    # Latest fetched_at per currency_id, then the matching row.
    latest_times = (
        db.query(Snapshot.currency_id, func.max(Snapshot.fetched_at).label("max_time"))
        .filter(Snapshot.league == league)
        .group_by(Snapshot.currency_id)
        .subquery()
    )
    latest_rows = (
        db.query(Snapshot)
        .join(latest_times, (Snapshot.currency_id == latest_times.c.currency_id) & (Snapshot.fetched_at == latest_times.c.max_time))
        .all()
    )

    currencies = {c.id: c for c in db.query(Currency).all()}
    now = datetime.now(timezone.utc)
    out = []
    for row in latest_rows:
        meta = currencies.get(row.currency_id)
        prev_1h = _closest_value_before(db, league, row.currency_id, now - timedelta(hours=1, minutes=10))
        prev_24h = _closest_value_before(db, league, row.currency_id, now - timedelta(hours=24, minutes=10))
        out.append(schemas.CurrencyLatest(
            id=row.currency_id,
            name=meta.name if meta else row.currency_id,
            icon=meta.icon if meta else None,
            category=(meta.category if meta and meta.category else "Currency"),
            primary_value=row.primary_value,
            volume_primary=row.volume_primary,
            secondary_value=row.secondary_value,
            volume_secondary=row.volume_secondary,
            change_1h_pct=_pct_change(row.primary_value, prev_1h),
            change_24h_pct=_pct_change(row.primary_value, prev_24h),
            last_updated=row.fetched_at,
        ))
    out.sort(key=lambda c: (c.primary_value or 0), reverse=True)
    return out


@app.get("/api/categories")
def list_categories(db: Session = Depends(get_db)):
    """Distinct item categories present, with a count of items in each.

    Returned in a stable, sensible order with "Currency" first.
    """
    rows = (
        db.query(Currency.category, func.count(Currency.id))
        .group_by(Currency.category)
        .all()
    )
    counts = {(cat or "Currency"): n for cat, n in rows}
    # Preferred display order; anything else gets appended alphabetically.
    preferred = ["Currency"] + config.POE2SCOUT_CATEGORIES
    ordered = [c for c in preferred if c in counts]
    ordered += sorted(c for c in counts if c not in preferred)
    return [{"category": c, "count": counts[c]} for c in ordered]


@app.get("/api/currencies/{currency_id}/history", response_model=schemas.CurrencyHistory)
def currency_history(
    currency_id: str,
    hours: int = Query(24, ge=1, le=24 * config.RETENTION_DAYS if config.RETENTION_DAYS > 0 else 24 * 90),
    db: Session = Depends(get_db),
):
    league = config.LEAGUE_NAME
    since = datetime.now(timezone.utc) - timedelta(hours=hours + 2)
    rows = (
        db.query(Snapshot)
        .filter(Snapshot.league == league, Snapshot.currency_id == currency_id, Snapshot.fetched_at >= since)
        .order_by(Snapshot.fetched_at.asc())
        .all()
    )
    meta = db.query(Currency).filter(Currency.id == currency_id).first()
    if not rows and not meta:
        raise HTTPException(status_code=404, detail="Unknown currency_id or no data yet")

    return schemas.CurrencyHistory(
        id=currency_id,
        name=meta.name if meta else currency_id,
        league=league,
        points=[
            schemas.HistoryPoint(
                timestamp=r.fetched_at,
                primary_value=r.primary_value,
                volume_primary=r.volume_primary,
                secondary_value=r.secondary_value,
                volume_secondary=r.volume_secondary,
            )
            for r in rows
        ],
    )


@app.get("/api/predictions", response_model=list[schemas.CurrencyPrediction])
def predictions(
    hours: int = Query(168, ge=6, le=24 * 90),
    db: Session = Depends(get_db),
):
    """Run linear regression on each currency's recent history and return forecasts."""
    league = config.LEAGUE_NAME
    since = datetime.now(timezone.utc) - timedelta(hours=hours + 2)
    currencies = {c.id: c for c in db.query(Currency).all()}

    rows = (
        db.query(Snapshot.currency_id, Snapshot.primary_value, Snapshot.fetched_at)
        .filter(Snapshot.league == league, Snapshot.fetched_at >= since, Snapshot.primary_value.isnot(None))
        .order_by(Snapshot.fetched_at.asc())
        .all()
    )

    from collections import defaultdict
    by_currency: dict[str, list] = defaultdict(list)
    for r in rows:
        by_currency[r.currency_id].append((r.fetched_at.timestamp(), r.primary_value))

    def linreg(pts):
        n = len(pts)
        if n < 3:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        mx = sum(xs) / n
        my = sum(ys) / n
        num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        den = sum((x - mx) ** 2 for x in xs)
        if den == 0:
            return None
        slope = num / den
        intercept = my - slope * mx
        ss_tot = sum((y - my) ** 2 for y in ys)
        ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
        r2 = max(0.0, 1 - ss_res / ss_tot) if ss_tot > 0 else 1.0
        return slope, intercept, r2

    result = []
    for cid, pts in by_currency.items():
        meta = currencies.get(cid)
        current = pts[-1][1]
        reg = linreg(pts)
        if reg is None:
            result.append(schemas.CurrencyPrediction(
                id=cid, name=meta.name if meta else cid,
                current_value=current, data_points=len(pts),
            ))
            continue
        slope, intercept, r2 = reg
        now_ts = pts[-1][0]
        # EMA smoothing (alpha=0.3) for baseline
        alpha = 0.3
        ema = pts[0][1]
        for _, v in pts[1:]:
            ema = alpha * v + (1 - alpha) * ema
        def predict(secs):
            raw = ema + slope * secs
            damping = 2.718 ** (-secs / (86400 * 5))
            return max(0.0, ema + (raw - ema) * damping)
        p24 = predict(86400)
        p7d = predict(86400 * 7)
        result.append(schemas.CurrencyPrediction(
            id=cid,
            name=meta.name if meta else cid,
            current_value=current,
            predicted_24h=round(p24, 6),
            predicted_7d=round(p7d, 6),
            delta_24h_pct=round((p24 - current) / current * 100, 2) if current else None,
            delta_7d_pct=round((p7d - current) / current * 100, 2) if current else None,
            slope_per_day=round(slope * 86400, 6),
            r2=round(r2, 4),
            data_points=len(pts),
        ))

    result.sort(key=lambda x: x.delta_24h_pct or -999, reverse=True)
    return result


@app.post("/api/poll/trigger")
async def trigger_poll():
    """Manually fire one poll cycle right now - handy when testing locally."""
    import httpx
    async with httpx.AsyncClient(headers={"User-Agent": config.USER_AGENT}) as client:
        try:
            stored = await poll_once(client, config.LEAGUE_NAME)
            return {"ok": True, "stored": stored}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/icon/{currency_id}")
async def currency_icon(currency_id: str, db: Session = Depends(get_db)):
    meta = db.query(Currency).filter(Currency.id == currency_id).first()
    if not meta or not meta.icon:
        raise HTTPException(status_code=404, detail="No icon for this currency")
    url = meta.icon if meta.icon.startswith("http") else f"https://web.poecdn.com{meta.icon}"
    url = url.replace("https://poe.ninja/gen/image/", "https://web.poecdn.com/gen/image/")
    url = url.replace("web.poecdn.com//", "web.poecdn.com/")  # poe2scout double-slash
    async with httpx.AsyncClient() as client:
        r = await client.get(url, headers={
            "Referer": "https://poe.ninja/",
            "User-Agent": "Mozilla/5.0",
        }, timeout=10)
    if r.status_code != 200:
        raise HTTPException(status_code=404, detail="Icon not available")
    return Response(content=r.content, media_type=r.headers.get("content-type", "image/png"))


# Serve the dashboard frontend as static files, mounted last so it doesn't
# shadow the /api routes above.
frontend_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
