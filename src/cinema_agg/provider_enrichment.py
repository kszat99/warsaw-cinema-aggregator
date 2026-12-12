"""Own provider first, other cinema evidence second, TMDB handled last by caller."""

import asyncio
import time
import re
import unicodedata
from urllib.parse import urljoin

import httpx

from .film_details import FilmDetailService
from .film_store import FilmStore
from .posters import film_title, title_key
from .provider_films import (
    CATALOGUES,
    approved_url,
    compatible,
    discover,
    merge_provider,
    parse_provider,
    provider_for,
)


class ProviderFilmService(FilmDetailService):
    def __init__(self, cache_path):
        super().__init__(cache_path)
        self.store = FilmStore(self.cache_path.parent / "film-metadata.sqlite3")
        for url, metadata in self.store.sources().items():
            self.cache.setdefault(url, metadata)

    async def page(self, client, url, provider, catalogue=False):
        for _ in range(3):
            if (catalogue and url != CATALOGUES[provider]) or (
                not catalogue and not approved_url(url, provider)
            ):
                raise ValueError("Unapproved provider page")
            response = await client.get(url, follow_redirects=False)
            await asyncio.sleep(3 if provider == "tecza" else 1)
            if response.status_code in {301, 302, 303, 307, 308}:
                url = urljoin(url, response.headers.get("Location", ""))
                continue
            response.raise_for_status()
            if response.status_code != 200 or len(response.content) > 2_000_000:
                raise ValueError("Unexpected provider response")
            return response.text, url
        raise ValueError("Provider redirect limit")

    async def enrich(self, screenings):
        result = await super().enrich(screenings)
        wanted = {title_key(film_title(s.title_raw)) for s in screenings}
        providers = {provider_for(s) for s in screenings} - {None}
        # A single public repertoire supplies fallback links for other cinemas too.
        providers.update({"kinoteka", "multikino"})
        all_metadata = list(result.values())
        by_provider_title = {}
        # Keep verified, unexpired provider evidence usable during discovery outages.
        for url, metadata in self.cache.items():
            provider = metadata.get("cinema_id") if isinstance(metadata, dict) else None
            if (
                provider in CATALOGUES
                and approved_url(url, provider)
                and metadata.get("parser_version") == 1
                and time.time() - metadata.get("checked_at", 0) < 7 * 86400
            ):
                by_provider_title[
                    (provider, title_key(film_title(metadata["display_title"])))
                ] = metadata
                all_metadata.append(metadata)
        async with httpx.AsyncClient(timeout=15) as client:
            for provider in sorted(providers):
                catalogue_key = "catalogue:" + provider
                saved = self.cache.get(catalogue_key, {})
                failure = self.cache.get("failure:" + CATALOGUES[provider], {})
                if failure.get("retry_at", 0) > time.time():
                    self.errors.append(failure["warning"])
                    continue
                try:
                    if (
                        saved.get("version") == 3
                        and time.time() - saved.get("checked_at", 0) < 3600
                    ):
                        links = saved["links"]
                    else:
                        html, _ = await self.page(
                            client, CATALOGUES[provider], provider, True
                        )
                        links = discover(html, provider)
                        self.cache[catalogue_key] = {
                            "checked_at": time.time(),
                            "version": 3,
                            "links": links,
                        }
                except (httpx.HTTPError, ValueError, KeyError) as error:
                    self.errors.append(
                        {
                            "cinema": provider,
                            "stage": "discovery",
                            "error_type": type(error).__name__,
                            "http_status": error.response.status_code
                            if isinstance(error, httpx.HTTPStatusError)
                            else None,
                        }
                    )
                    self.cache["failure:" + CATALOGUES[provider]] = {
                        "retry_at": time.time() + 900,
                        "warning": self.errors[-1],
                    }
                    continue
                for title in sorted(wanted):
                    urls = links.get(title, [])
                    expected_id = None
                    if provider == "multikino":
                        member = next(
                            (
                                s
                                for s in screenings
                                if provider_for(s) == provider
                                and title_key(film_title(s.title_raw)) == title
                            ),
                            None,
                        )
                        identity = (
                            re.search(r"/(HO[0-9]+)/", member.booking_url or "")
                            if member
                            else None
                        )
                        if identity:
                            expected_id = identity[1]
                        if not urls:
                            slug = (
                                unicodedata.normalize("NFKD", title.replace("ł", "l"))
                                .encode("ascii", "ignore")
                                .decode()
                            )
                            urls = links.get(slug, []) or links.get(slug + " film", [])
                            if not urls and slug.endswith(" in cinemas"):
                                urls = links.get(slug.removesuffix(" in cinemas"), [])
                    if len(urls) != 1:
                        continue
                    url = urls[0]
                    failure = self.cache.get("failure:" + url, {})
                    if failure.get("retry_at", 0) > time.time():
                        self.errors.append(failure["warning"])
                        continue
                    metadata = self.cache.get(url)
                    try:
                        if (
                            not metadata
                            or metadata.get("parser_version") != 1
                            or time.time() - metadata.get("checked_at", 0) > 7 * 86400
                        ):
                            html, final_url = await self.page(client, url, provider)
                            metadata = parse_provider(html, final_url, provider)
                            self.cache[url] = metadata
                        if (
                            not expected_id
                            and title_key(film_title(metadata["display_title"]))
                            != title
                        ):
                            raise ValueError("Movie page title mismatch")
                        if (
                            expected_id
                            and metadata.get("provider_movie_id") != expected_id
                        ):
                            raise ValueError("Movie page provider ID mismatch")
                    except (
                        httpx.HTTPError,
                        ValueError,
                        TypeError,
                        KeyError,
                        AttributeError,
                    ) as error:
                        self.errors.append(
                            {
                                "cinema": provider,
                                "stage": "film_detail",
                                "source_url": url,
                                "error_type": type(error).__name__,
                                "http_status": error.response.status_code
                                if isinstance(error, httpx.HTTPStatusError)
                                else None,
                            }
                        )
                        self.cache["failure:" + url] = {
                            "retry_at": time.time() + 900,
                            "warning": self.errors[-1],
                        }
                        continue
                    by_provider_title[(provider, title)] = metadata
                    all_metadata.append(metadata)
        all_metadata = list({m["source_url"]: m for m in all_metadata}.values())
        for screening in screenings:
            key = f"{screening.cinema_id}|{screening.title_raw}"
            title = title_key(film_title(screening.title_raw))
            own = result.get(key) or by_provider_title.get(
                (provider_for(screening), title)
            )
            expected_id = (
                re.search(r"/(HO[0-9]+)/", screening.booking_url or "")
                if provider_for(screening) == "multikino"
                else None
            )
            if (
                expected_id
                and own
                and own.get("cinema_id") == "multikino"
                and own.get("provider_movie_id") != expected_id[1]
            ):
                own = None
            candidates = [
                m
                for m in all_metadata
                if title_key(film_title(m["display_title"])) == title
                and (
                    not expected_id
                    or m.get("cinema_id") != "multikino"
                    or m.get("provider_movie_id") == expected_id[1]
                )
            ]
            if (
                not own
                and candidates
                and all(compatible(candidates[0], m) for m in candidates)
            ):
                own = dict(candidates[0])
                # Fallback identifies the film, not this provider's runtime/cut.
                for field in ("runtime_minutes", "provider_release_date", "runtime_scope"):
                    own.pop(field, None)
                own["field_sources"] = {
                    k: v for k, v in own.get("field_sources", {}).items()
                    if k not in {"runtime_minutes", "provider_release_date"}
                }
            if own:
                result[key] = merge_provider(own, candidates)
        self.store.save(all_metadata)
        self.save()
        return result
