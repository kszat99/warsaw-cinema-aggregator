"""Explicit schedule scope; membership does not enable seat collection."""

from .seat_providers import PROVIDERS

SCHEDULE_ONLY_CINEMAS = ("muranow", "iluzjon", "ujazdowski", "tecza")
SCHEDULE_CINEMAS = (*PROVIDERS, *SCHEDULE_ONLY_CINEMAS)
CONFIRMED_CLOSED = "confirmed_closed"
VERIFIED_OUTCOMES = {"accepted", CONFIRMED_CLOSED}
SUCCESSFUL_OUTCOMES = VERIFIED_OUTCOMES | {"day_elapsed_retained"}
