"""Typed public summaries; operational diagnostics never belong in these models."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class TicketPriceView(BaseModel):
    kind: Literal["from", "normal", "estimated", "unknown"] = "unknown"
    amount_grosz: int | None = None
    currency: Literal["PLN"] = "PLN"
    offer: str | None = None
    zone: str | None = None
    fees_included: bool = False
    online_fee_grosz: int | None = None
    online_total_grosz: int | None = None
    checked_at: datetime | None = None
    stale: bool = False
    reason: str = "not_collected"


class FilmView(BaseModel):
    id: str
    identity_status: Literal["tmdb_verified", "provisional"]
    enriched_at: datetime
    display_title: str | None = None
    original_title: str | None = None
    director: str | None = None
    runtime_minutes: int | None = None
    runtime_scope: str | None = None
    cast: str | None = None
    genres: str | None = None
    production_year: int | None = None
    release_year: int | None = None
    directors: list[str] = Field(default_factory=list)
    genre_keys: list[str] = Field(default_factory=list)
    event_type: str = "film"
    tmdb_id: int | None = None
    ratings_url: str | None = None
    poster_url: str | None = None
    field_sources: dict[str, str] = Field(default_factory=dict)
    source_urls: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


class AttemptView(BaseModel):
    id: str
    attempted_at: datetime
    finished_at: datetime
    purpose: Literal["scheduled", "diagnostic"]
    offset_minutes: int
    outcome: Literal[
        "success",
        "availability_only",
        "sales_unavailable",
        "closed",
        "network_error",
        "upstream_error",
        "invalid_data",
        "blocked",
        "timeout",
        "worker_interrupted",
        "unknown_error",
    ]
    explanation_code: str


class ObservationView(AttemptView):
    kind: Literal[
        "seat_counts",
        "booking_only",
        "sales_unavailable",
        "closed_confirmed",
        "sold_out_confirmed",
    ]
    available: int | None = None
    unavailable: int | None = None
    capacity: int | None = None
    remaining_tickets: int | None = Field(default=None, ge=0, le=1_000_000)


class FreshnessView(BaseModel):
    observation_age_seconds: float | None = None
    planned_window_state: Literal[
        "not_scheduled", "not_due", "pending", "running", "observed", "failed", "missed"
    ]
    reason: Literal[
        "no_observation",
        "sampled",
        "update_overdue",
        "update_failed",
        "collection_finished",
    ]


class AvailabilityView(BaseModel):
    capability: Literal["seat_counts", "booking_only", "unknown", "unsupported"]
    booking_status: Literal[
        "open_observed",
        "sales_unavailable",
        "closed_confirmed",
        "sold_out_confirmed",
        "unknown",
    ] = "unknown"
    latest_valid: ObservationView | None = None
    last_counts: ObservationView | None = None
    latest_attempt: AttemptView | None = None
    last_scheduled_attempt: AttemptView | None = None
    collection_state: Literal[
        "not_scheduled",
        "pending",
        "running",
        "observed",
        "failed",
        "missed",
        "unsupported",
    ]
    next_check_at: datetime | None = None
    next_check_deadline_at: datetime | None = None
    freshness: FreshnessView
