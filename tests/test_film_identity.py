import asyncio

import httpx

from cinema_agg.film_identity import evidence_for, verify_candidates


SOURCE = {
    "original_title": "Peeping Tom",
    "production_year": 1957,
    "director": "Michael Powell",
    "cast": "Karlheinz Böhm, Anna Massey",
}


def movie(identity=1):
    return {
        "id": identity,
        "original_title": "Peeping Tom",
        "release_date": "1960-05-16",
        "credits": {
            "crew": [{"name": "Michael Powell", "job": "Director"}],
            "cast": [{"name": "Karlheinz Bohm"}, {"name": "Anna Massey"}],
        },
    }


def test_conflicting_year_needs_original_title_director_and_two_actors():
    evidence = evidence_for(movie(), SOURCE)
    assert evidence["year_conflict"]
    assert len(evidence["matching_actors"]) == 2
    assert evidence_for(movie(), {**SOURCE, "cast": "Anna Massey"}) is None
    assert evidence_for(movie(), {**SOURCE, "director": "Someone else"}) is None
    assert evidence_for(movie(), {**SOURCE, "original_title": "Another film"}) is None


def test_two_plausible_candidates_are_not_selected_by_order():
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200, json=movie(int(request.url.path.split("/")[-1]))
                )
            )
        ) as client:
            assert (
                await verify_candidates(
                    client,
                    [
                        {"id": 1, "original_title": "Peeping Tom"},
                        {"id": 2, "original_title": "Peeping Tom"},
                    ],
                    SOURCE,
                    "test",
                )
                is None
            )

    asyncio.run(run())


def test_unread_candidate_prevents_false_unique_match():
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: (
                    httpx.Response(500)
                    if request.url.path.endswith("/2")
                    else httpx.Response(200, json=movie())
                )
            )
        ) as client:
            assert (
                await verify_candidates(
                    client,
                    [
                        {"id": 1, "original_title": "Peeping Tom"},
                        {"id": 2, "original_title": "Peeping Tom"},
                    ],
                    SOURCE,
                    "test",
                )
                is None
            )

    asyncio.run(run())
