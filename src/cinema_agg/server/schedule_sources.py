"""Explicit schedule scope; membership does not enable seat collection."""

from .seat_providers import PROVIDERS

SCHEDULE_ONLY_CINEMAS = ("muranow", "iluzjon", "ujazdowski")
SCHEDULE_CINEMAS = (*PROVIDERS, *SCHEDULE_ONLY_CINEMAS)
