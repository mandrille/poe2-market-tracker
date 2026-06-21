from sqlalchemy import Column, Integer, String, Float, DateTime, Index
from datetime import datetime, timezone

from .database import Base


class Currency(Base):
    """A currency type (Exalted Orb, Divine Orb, etc.) - mostly static metadata."""
    __tablename__ = "currencies"

    id = Column(String, primary_key=True)  # poe.ninja's currency id, as a string
    name = Column(String, nullable=False)
    icon = Column(String, nullable=True)
    trade_id = Column(String, nullable=True)
    # Item category: "Currency" for the poe.ninja currency-exchange items,
    # or a poe2scout category slug (e.g. "fragments", "essences", "ultimatum")
    # for the non-currency item categories pulled from poe2scout.
    category = Column(String, nullable=False, default="Currency", server_default="Currency", index=True)


class Snapshot(Base):
    """
    One poll's worth of data for one currency, in one league.

    primary_value / secondary_value mirror poe.ninja's own field names for
    the PoE2 currency-exchange overview. The exact meaning of "primary" vs
    "secondary" isn't documented anywhere; the dashboard treats
    primary_value as "the headline exchange rate" and shows secondary_value
    alongside it for transparency. Volume fields are whatever poe.ninja
    reports for trade volume/listing count for that side of the pair.
    """
    __tablename__ = "snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    league = Column(String, nullable=False, index=True)
    currency_id = Column(String, nullable=False, index=True)
    primary_value = Column(Float, nullable=True)
    volume_primary = Column(Float, nullable=True)
    secondary_value = Column(Float, nullable=True)
    volume_secondary = Column(Float, nullable=True)
    fetched_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)


Index("ix_snapshot_league_currency_time", Snapshot.league, Snapshot.currency_id, Snapshot.fetched_at)
