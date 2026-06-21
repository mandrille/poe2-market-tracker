from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel


class CurrencyLatest(BaseModel):
    id: str
    name: str
    icon: Optional[str] = None
    category: str = "Currency"
    primary_value: Optional[float] = None
    volume_primary: Optional[float] = None
    secondary_value: Optional[float] = None
    volume_secondary: Optional[float] = None
    change_1h_pct: Optional[float] = None
    change_24h_pct: Optional[float] = None
    last_updated: datetime


class HistoryPoint(BaseModel):
    timestamp: datetime
    primary_value: Optional[float] = None
    volume_primary: Optional[float] = None
    secondary_value: Optional[float] = None
    volume_secondary: Optional[float] = None


class CurrencyHistory(BaseModel):
    id: str
    name: str
    league: str
    points: List[HistoryPoint]


class CurrencyPrediction(BaseModel):
    id: str
    name: str
    current_value: Optional[float] = None
    predicted_24h: Optional[float] = None
    predicted_7d: Optional[float] = None
    delta_24h_pct: Optional[float] = None
    delta_7d_pct: Optional[float] = None
    slope_per_day: Optional[float] = None
    r2: Optional[float] = None
    data_points: int = 0


class StatusResponse(BaseModel):
    league: str
    poll_interval_seconds: int
    last_success_at: Optional[str] = None
    last_error: Optional[str] = None
    last_error_at: Optional[str] = None
    currencies_tracked: int
