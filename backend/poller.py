"""
Polls poe.ninja's PoE2 currency-exchange overview and writes one Snapshot
row per currency per poll into SQLite.

Run as a background asyncio task started from main.py's startup hook -
no extra process or scheduler library needed for this scale.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx

from . import config
from .database import SessionLocal
from .models import Currency, Snapshot

logger = logging.getLogger("poe2_tracker.poller")

_last_poll_status = {
    "last_success_at": None,
    "last_error": None,
    "last_error_at": None,
    "currencies_tracked": 0,
}


def get_poll_status() -> dict:
    return dict(_last_poll_status)


async def fetch_overview(client: httpx.AsyncClient, league: str) -> dict:
    """Hit the poe.ninja PoE2 endpoint. Raises on HTTP/transport errors."""
    params = {"league": league, "type": config.OVERVIEW_NAME}
    resp = await client.get(config.POE_NINJA_BASE_URL, params=params, timeout=config.HTTP_TIMEOUT_SECONDS)
    resp.raise_for_status()
    return resp.json()


def _upsert_currency_metadata(db, items: list):
    """items: list of {id, name, icon?, tradeId?} from the API response."""
    existing = {c.id: c for c in db.query(Currency).all()}
    for item in items:
        cid = str(item.get("id"))
        if not cid or cid == "None":
            continue
        def _abs_icon(path):
            if not path:
                return None
            if path.startswith("http"):
                # Fix old poe.ninja proxy URLs — the actual CDN is web.poecdn.com
                return path.replace("https://poe.ninja/gen/image/", "https://web.poecdn.com/gen/image/")
            return f"https://web.poecdn.com{path}"

        if cid in existing:
            existing[cid].name = item.get("name", existing[cid].name)
            existing[cid].icon = _abs_icon(item.get("image")) or existing[cid].icon
            existing[cid].trade_id = item.get("detailsId", existing[cid].trade_id)
            existing[cid].category = "Currency"
        else:
            db.add(Currency(
                id=cid,
                name=item.get("name") or cid,
                icon=_abs_icon(item.get("image")),
                trade_id=item.get("detailsId"),
                category="Currency",
            ))


def _insert_snapshots(db, league: str, lines: list):
    now = datetime.now(timezone.utc)
    count = 0
    for line in lines:
        cid = line.get("id")
        if cid is None:
            continue
        current_value = line.get("primaryValue")
        db.add(Snapshot(
            league=league,
            currency_id=str(cid),
            primary_value=current_value,
            volume_primary=line.get("volumePrimaryValue"),
            secondary_value=line.get("secondaryValue"),
            volume_secondary=line.get("volumeSecondaryValue"),
            fetched_at=now,
        ))
        count += 1
        # Seed 7-day sparkline history on first encounter so graphs work immediately.
        # Sparkline data is cumulative % change from a base value 7 days ago.
        sparkline_data = (line.get("sparkline") or {}).get("data") or []
        if current_value and sparkline_data and len(sparkline_data) >= 2:
            _seed_sparkline_history(db, league, str(cid), current_value, sparkline_data, now)
    return count


def _seed_sparkline_history(db, league: str, cid: str, current_value: float, sparkline: list, now: datetime):
    """Insert daily historical rows from sparkline data only if no history exists yet."""
    cutoff = now - timedelta(days=len(sparkline))
    existing = db.query(Snapshot).filter(
        Snapshot.league == league,
        Snapshot.currency_id == cid,
        Snapshot.fetched_at < now - timedelta(hours=23),
    ).first()
    if existing:
        return  # already have history, don't re-seed

    # sparkline values are cumulative % change from base.
    # current_value corresponds to sparkline[-1] change applied to base.
    last_pct = sparkline[-1]
    if last_pct == -100:
        return
    base_value = current_value / (1 + last_pct / 100)

    for i, pct in enumerate(sparkline[:-1]):  # skip last — that's "now"
        historical_value = base_value * (1 + pct / 100)
        days_ago = len(sparkline) - 1 - i
        ts = now - timedelta(days=days_ago)
        db.add(Snapshot(
            league=league,
            currency_id=cid,
            primary_value=historical_value,
            volume_primary=None,
            secondary_value=None,
            volume_secondary=None,
            fetched_at=ts,
        ))


def _prune_old_rows(db):
    if config.RETENTION_DAYS <= 0:
        return
    cutoff = datetime.now(timezone.utc) - timedelta(days=config.RETENTION_DAYS)
    db.query(Snapshot).filter(Snapshot.fetched_at < cutoff).delete(synchronize_session=False)


# ---------------------------------------------------------------------------
# poe2scout source: non-currency item categories (fragments, soul cores, ...)
# ---------------------------------------------------------------------------

def _latest_exalted_rate(db, league: str):
    """Value of 1 Exalted Orb in Divine Orbs, from the most recent poe.ninja poll.

    poe2scout prices everything in Exalted Orbs; the rest of this app stores
    prices in Divine Orbs. Multiplying an Exalted price by this rate converts
    it to Divine, using the exact same rate the currency view already uses.
    """
    row = (
        db.query(Snapshot)
        .filter(
            Snapshot.league == league,
            Snapshot.currency_id == "exalted",
            Snapshot.primary_value.isnot(None),
        )
        .order_by(Snapshot.fetched_at.desc())
        .first()
    )
    return row.primary_value if row else None


def _clean_icon(url):
    if not url:
        return None
    # poe2scout hands back URLs like https://web.poecdn.com//gen/image/... with
    # a double slash that poecdn 404s on. Normalise it.
    return url.replace("web.poecdn.com//", "web.poecdn.com/")


async def fetch_poe2scout_category(client: httpx.AsyncClient, league: str, category: str, page: int) -> dict:
    url = (
        f"{config.POE2SCOUT_BASE_URL}/{config.POE2SCOUT_REALM}"
        f"/Leagues/{quote(league)}/Currencies/ByCategory"
    )
    params = {"Category": category, "PerPage": config.POE2SCOUT_PER_PAGE, "Page": page}
    resp = await client.get(url, params=params, timeout=config.HTTP_TIMEOUT_SECONDS)
    resp.raise_for_status()
    return resp.json()


def _upsert_poe2scout_metadata(db, items: list, existing: dict):
    for it in items:
        cid = it.get("ApiId")
        if not cid:
            continue
        icon = _clean_icon(it.get("IconUrl"))
        name = it.get("Text") or cid
        category = it.get("CategoryApiId") or "other"
        if cid in existing:
            existing[cid].name = name
            if icon:
                existing[cid].icon = icon
            existing[cid].category = category
        else:
            row = Currency(id=cid, name=name, icon=icon, category=category)
            db.add(row)
            existing[cid] = row


def _seed_poe2scout_history(db, league: str, cid: str, logs: list, div_per_ex: float, now: datetime):
    """Seed daily history from poe2scout PriceLogs, only if none exists yet."""
    existing = (
        db.query(Snapshot)
        .filter(
            Snapshot.league == league,
            Snapshot.currency_id == cid,
            Snapshot.fetched_at < now - timedelta(hours=23),
        )
        .first()
    )
    if existing:
        return
    for log in logs:
        if not log:
            continue
        price = log.get("Price")
        ts_raw = log.get("Time")
        if price is None or not ts_raw:
            continue
        try:
            ts = datetime.fromisoformat(ts_raw)
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        db.add(Snapshot(
            league=league,
            currency_id=cid,
            primary_value=price * div_per_ex,
            volume_primary=log.get("Quantity"),
            fetched_at=ts,
        ))


def _insert_poe2scout_snapshots(db, league: str, items: list, div_per_ex: float) -> int:
    now = datetime.now(timezone.utc)
    count = 0
    for it in items:
        cid = it.get("ApiId")
        if not cid:
            continue
        price_ex = it.get("CurrentPrice")
        price_div = price_ex * div_per_ex if price_ex is not None else None
        db.add(Snapshot(
            league=league,
            currency_id=cid,
            primary_value=price_div,
            volume_primary=it.get("CurrentQuantity"),
            secondary_value=None,
            volume_secondary=None,
            fetched_at=now,
        ))
        count += 1
        _seed_poe2scout_history(db, league, cid, it.get("PriceLogs") or [], div_per_ex, now)
    return count


async def poll_poe2scout(client: httpx.AsyncClient, league: str) -> int:
    """Pull every configured non-currency category from poe2scout.

    Must run AFTER the poe.ninja poll, which populates the Exalted->Divine rate
    used to convert poe2scout's Exalted-denominated prices. Returns rows stored.
    """
    db = SessionLocal()
    try:
        div_per_ex = _latest_exalted_rate(db, league)
        if not div_per_ex:
            logger.warning("Skipping poe2scout poll: no Exalted rate yet (poe.ninja poll hasn't run)")
            return 0

        existing = {c.id: c for c in db.query(Currency).all()}
        total = 0
        for category in config.POE2SCOUT_CATEGORIES:
            page = 1
            while True:
                data = await fetch_poe2scout_category(client, league, category, page)
                items = data.get("Items") or []
                _upsert_poe2scout_metadata(db, items, existing)
                total += _insert_poe2scout_snapshots(db, league, items, div_per_ex)
                pages = data.get("Pages") or 1
                if page >= pages:
                    break
                page += 1
                await asyncio.sleep(0.3)  # be polite between pages
            await asyncio.sleep(0.3)  # ...and between categories
        db.commit()
        return total
    finally:
        db.close()


async def poll_once(client: httpx.AsyncClient, league: str) -> int:
    """One fetch-and-store cycle. Returns number of currency rows stored."""
    data = await fetch_overview(client, league)

    # Defensive parsing: the schema is reverse-engineered and undocumented.
    lines = data.get("lines") or []
    items = data.get("items") or []
    if not lines:
        raise ValueError("poe.ninja response had no 'lines' - league name may be wrong, or schema changed")

    db = SessionLocal()
    try:
        _upsert_currency_metadata(db, items)
        stored = _insert_snapshots(db, league, lines)
        _prune_old_rows(db)
        db.commit()
        return stored
    finally:
        db.close()


async def poller_loop(league: str = None, interval: int = None):
    """Runs forever, polling on a fixed interval. Never raises - logs and retries."""
    league = league or config.LEAGUE_NAME
    interval = interval or config.POLL_INTERVAL_SECONDS

    headers = {"User-Agent": config.USER_AGENT}
    async with httpx.AsyncClient(headers=headers) as client:
        while True:
            try:
                stored = await poll_once(client, league)
                _last_poll_status["last_success_at"] = datetime.now(timezone.utc).isoformat()
                _last_poll_status["last_error"] = None
                _last_poll_status["currencies_tracked"] = stored
                logger.info("Polled %s currencies for league '%s'", stored, league)
            except Exception as exc:  # noqa: BLE001 - poller must never crash the loop
                _last_poll_status["last_error"] = str(exc)
                _last_poll_status["last_error_at"] = datetime.now(timezone.utc).isoformat()
                logger.exception("Poll failed")

            # poe2scout categories run after the poe.ninja poll (which provides
            # the Exalted->Divine conversion rate). Isolated so a poe2scout
            # outage never affects the core currency feed.
            try:
                scout_stored = await poll_poe2scout(client, league)
                logger.info("Polled %s poe2scout items for league '%s'", scout_stored, league)
            except Exception:  # noqa: BLE001
                logger.exception("poe2scout poll failed")

            await asyncio.sleep(interval)
