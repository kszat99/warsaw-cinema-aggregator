"""Explicit pilot scope; no automatic enablement of other venues."""

import socket
import ssl

import httpx

CITY_CINEMAS = {
    "1074": "Cinema City Arkadia",
    "1061": "Cinema City Bemowo",
    "1060": "Cinema City Sadyba (only IMAX)",
    "1070": "Cinema City Galeria Mokotów",
    "1068": "Cinema City Promenada",
    "1096": "Cinema City Galeria Północna (Białołęka)",
    "1069": "Cinema City Janki",
}
MULTIKINO_CINEMAS = {
    "0040": "Multikino Młociny",
    "0013": "Multikino Złote Tarasy",
    "0024": "Multikino Targówek",
    "0025": "Multikino Wola Park",
    "0052": "Multikino Reduta",
}
PROVIDERS = {
    "kinoteka": "kinoteka",
    "wisla": "msi_wisla",
    "atlantic": "msi_atlantic",
    "kultura": "msi_kultura",
    "elektronik": "bilety24_elektronik",
    "luna": "bilety24_luna",
    "57": "helios",
    **dict.fromkeys(MULTIKINO_CINEMAS, "multikino"),
    "amondo": "amondo",
    **dict.fromkeys(CITY_CINEMAS, "cinema_city"),
}
HISTORY_OFFSETS = (-1440, -720, -360, -180, -120, -60, -30, -15)
OFFSETS = {
    "kinoteka": (*HISTORY_OFFSETS, -5, 0, 5, 40),
    "cinema_city": (*HISTORY_OFFSETS, -5, 0, 5, 10),
    "msi_wisla": (*HISTORY_OFFSETS, -5, -2),
    "msi_atlantic": (*HISTORY_OFFSETS, -5),
    "msi_kultura": (*HISTORY_OFFSETS, -5),
    "bilety24_elektronik": (*HISTORY_OFFSETS, -5, 0, 5),
    "bilety24_luna": (-1440, -360, -60, -5),
    "helios": (*HISTORY_OFFSETS, -5, 0, 5),
    "multikino": (*HISTORY_OFFSETS, -5, 0, 5),
    "amondo": (*HISTORY_OFFSETS, -5, -2),
}
EXPECTED_CUTOFF_OUTCOMES = {
    "msi_kultura": {"data_validation_error"},
    "msi_wisla": {"sales_unavailable"},
    "msi_atlantic": {"sales_unavailable"},
    "amondo": {"listing_absent", "sales_unavailable"},
    "bilety24_luna": {"sales_unavailable"},
    "bilety24_elektronik": {"sales_unavailable"},
}
NAMES = {
    "kinoteka": "Kinoteka",
    **CITY_CINEMAS,
    "wisla": "Novekino Wisła",
    "atlantic": "Novekino Atlantic",
    "kultura": "Kino Kultura",
    "elektronik": "Kino Elektronik",
    "luna": "Kino Luna",
    "57": "Helios Blue City",
    **MULTIKINO_CINEMAS,
    "amondo": "Kino Amondo",
    "muranow": "Kinomuranów",
    "iluzjon": "Kino Iluzjon",
    "ujazdowski": "Kino Ujazdowski",
    "tecza": "Kino Tęcza",
}
RETRY_DELAY_MS = 30_000
# Kinoteka/City reserve their request budgets. Wisla's 120s reserve prevents
# immediate retries inside the 120s job window during this initial session pilot.
RETRY_BUDGET_MS = {
    "kinoteka": 20_000,
    "cinema_city": 60_000,
    "msi_wisla": 120_000,
    "msi_atlantic": 120_000,
    # Direct GET flow, at most four requests of ten seconds each.
    "msi_kultura": 40_000,
    "bilety24_elektronik": 20_000,
    "bilety24_luna": 20_000,
    "helios": 60_000,
    "multikino": 60_000,
    "amondo": 60_000,
}


def cinema_name(cinema_id: str) -> str:
    return NAMES.get(cinema_id, cinema_id)


def transport_outcome(error: BaseException) -> str:
    """Do not retry TLS failures or log exception text containing request details."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLError):
            return "tls_error"
        current = current.__cause__ or current.__context__
    return "network_error"


DISPATCH_GROUPS = {
    "cinema_city": ("cinema_city",),
    "kinoteka": ("kinoteka",),
    "novekino": ("msi_wisla", "msi_atlantic"),
    "amondo": ("amondo",),
    "kultura": ("msi_kultura",),
    "bilety24": ("bilety24_elektronik", "bilety24_luna"),
    "helios": ("helios",),
    "multikino": ("multikino",),
}
PROVIDER_SPACING_MS = 5000


def transport_details(error: BaseException) -> dict[str, object]:
    """Only fixed labels and exception types; never exception text or request URLs."""
    chain: list[str] = []
    category = "connection_error"
    current: BaseException | None = error
    seen: set[int] = set()
    while current is not None and id(current) not in seen and len(chain) < 6:
        seen.add(id(current))
        chain.append(type(current).__name__)
        if isinstance(current, ssl.SSLError):
            category = "tls_verification_error"
        elif isinstance(current, socket.gaierror):
            category = "dns_error"
        current = current.__cause__ or current.__context__
    if category == "connection_error":
        for cls, label in [
            (httpx.ConnectTimeout, "connect_timeout"),
            (httpx.ReadTimeout, "read_timeout"),
            (httpx.WriteTimeout, "write_timeout"),
            (httpx.PoolTimeout, "pool_timeout"),
            (httpx.ReadError, "read_error"),
            (httpx.RemoteProtocolError, "remote_protocol_error"),
        ]:
            if isinstance(error, cls):
                category = label
                break
    return {"transport_error": category, "exception_chain": chain}


def provider_spacing_ms(provider: str) -> int:
    # Keep a single shared chain request in flight. Multikino's largest observed
    # burst cannot fit 120s with a five-second post-request idle gap.
    return 2000 if provider in {"multikino", "cinema_city"} else PROVIDER_SPACING_MS
