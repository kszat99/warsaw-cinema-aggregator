"""Read-only snapshot API; requests never collect data or migrate the database."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date as CalendarDate
from datetime import timedelta
from time import perf_counter
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Path, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .catalog import CinemaCatalog, DateCatalog, cinema_catalog, date_catalog
from .contracts import ScreeningPage
from .database import SchemaUnavailable, database_engine, require_schema
from .discovery_views import DiscoveryPage, discovery_page
from .logging import logger
from .movie_groups import GroupingChanged, GroupingTooLarge, MoviePage, movies_page
from .rating_views import RatingsView, ratings_view
from .repository import SnapshotNotFound, screenings_page
from .response_cache import CacheBusy, ResponseCache, context
from .settings import Settings


class RequestLogging:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = uuid4().hex  # Never trust a caller-supplied correlation ID.
        scope.setdefault("state", {})["request_id"] = request_id
        start = perf_counter()
        status = 500
        started = False

        async def send_response(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.extend(
                    [
                        (b"x-request-id", request_id.encode("ascii")),
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                    ]
                )
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        except Exception as exc:
            logger.error(
                "request_failed",
                extra={
                    "request_id": request_id,
                    "error_type": type(exc).__name__,
                },
            )
            if started:
                # A partial response cannot safely be replaced by another response.
                raise
            response = JSONResponse(
                {"detail": "Internal server error", "request_id": request_id},
                status_code=500,
            )
            await response(scope, receive, send_response)
        finally:
            logger.info(
                "request_completed",
                extra={
                    "request_id": request_id,
                    "status_code": status,
                    "duration_ms": round((perf_counter() - start) * 1000, 3),
                },
            )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info("api_started")
    try:
        yield
    finally:
        logger.info("api_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    # Engine construction is lazy: a missing database does not create a file.
    engine = database_engine(settings.database_path, readonly=True)

    @asynccontextmanager
    async def app_lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            async with lifespan(app):
                yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="Warsaw Cinema API",
        lifespan=app_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(RequestLogging)
    movie_cache = ResponseCache()

    @app.get("/health/cache")
    def cache_health() -> dict[str, int | float]:
        return movie_cache.stats()

    @app.get("/api/v1/cinemas", response_model=CinemaCatalog)
    def cinemas() -> CinemaCatalog:
        return cinema_catalog()

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    def unavailable(exc: Exception, request: Request) -> HTTPException:
        logger.error(
            "database_unavailable",
            extra={
                "error_type": type(exc).__name__,
                "request_id": request.state.request_id,
            },
        )
        return HTTPException(
            status_code=503, detail="Database unavailable or schema incompatible"
        )

    @app.get("/health/ready")
    def ready(request: Request) -> dict[str, str]:
        try:
            with engine.connect() as connection:
                require_schema(connection)
        except (SQLAlchemyError, SchemaUnavailable) as exc:
            raise unavailable(exc, request) from None
        return {"status": "ready"}

    @app.get("/api/v1/screenings", response_model=ScreeningPage)
    def screenings(
        request: Request,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        cinema_id: str | None = Query(default=None, min_length=1, max_length=100),
        snapshot_id: str | None = Query(default=None, pattern="^[a-f0-9]{64}$"),
        date: Annotated[CalendarDate | None, Query()] = None,
        cinema_ids: Annotated[list[str] | None, Query(max_length=23)] = None,
        q: str | None = Query(default=None, min_length=1, max_length=200),
    ) -> ScreeningPage:
        try:
            return screenings_page(
                engine,
                limit=limit,
                offset=offset,
                cinema_id=cinema_id,
                snapshot_id=snapshot_id,
                target_date=date,
                cinema_ids=cinema_ids,
                q=q,
            )
        except SnapshotNotFound:
            raise HTTPException(status_code=404, detail="Snapshot not found") from None
        except (SQLAlchemyError, SchemaUnavailable) as exc:
            raise unavailable(exc, request) from None

    @app.get("/api/v1/movies", response_model=MoviePage)
    def movies(
        request: Request,
        limit: int = Query(default=10, ge=1, le=50),
        offset: int = Query(default=0, ge=0, le=10000),
        cinema_id: str | None = Query(default=None, min_length=1, max_length=100),
        snapshot_id: str | None = Query(default=None, pattern="^[a-f0-9]{64}$"),
        grouping_revision: str | None = Query(default=None, pattern="^[a-f0-9]{64}$"),
        date: Annotated[CalendarDate | None, Query()] = None,
        cinema_ids: Annotated[list[str] | None, Query(max_length=23)] = None,
        q: str | None = Query(default=None, min_length=1, max_length=200),
        film_id: str | None = Query(default=None, pattern="^[a-f0-9]{32}$"),
    ) -> Response:
        if offset and (snapshot_id is None or grouping_revision is None):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Pass snapshot_id and grouping_revision "
                    "for subsequent movie pages"
                ),
            )
        try:
            version = context(engine, snapshot_id)
            key = (
                version,
                limit,
                offset,
                snapshot_id,
                grouping_revision,
                date,
                cinema_id,
                tuple(sorted(set(cinema_ids or []))),
                q,
                film_id,
            )

            def build() -> bytes:
                return (
                    movies_page(
                        engine,
                        limit=limit,
                        offset=offset,
                        cinema_id=cinema_id,
                        snapshot_id=version[0],
                        grouping_revision=grouping_revision,
                        target_date=date,
                        cinema_ids=cinema_ids,
                        q=q,
                        film_id=film_id,
                    )
                    .model_dump_json()
                    .encode()
                )

            body, state, age = movie_cache.get(
                key, build, lambda: context(engine, snapshot_id) == version
            )
            return Response(
                body,
                media_type="application/json",
                headers={
                    "Cache-Control": "no-store",
                    "X-Cinema-Cache": state,
                    "Age": str(age),
                },
            )
        except CacheBusy:
            raise HTTPException(
                status_code=503,
                detail="API request capacity busy; retry shortly",
                headers={"Retry-After": "1"},
            ) from None
        except SnapshotNotFound:
            raise HTTPException(status_code=404, detail="Snapshot not found") from None
        except OverflowError:
            raise HTTPException(
                status_code=422, detail="Date exceeds supported calendar"
            ) from None
        except GroupingChanged:
            raise HTTPException(
                status_code=409, detail="Movie grouping changed; restart pagination"
            ) from None
        except GroupingTooLarge:
            raise HTTPException(
                status_code=422,
                detail="Complete movie grouping exceeds supported response size",
            ) from None
        except (SQLAlchemyError, SchemaUnavailable) as exc:
            raise unavailable(exc, request) from None

    @app.get("/api/v1/discovery", response_model=DiscoveryPage)
    def discovery(request: Request) -> DiscoveryPage:
        from datetime import UTC, datetime

        try:
            return discovery_page(engine, int(datetime.now(UTC).timestamp()*1000))
        except (SQLAlchemyError, SchemaUnavailable) as exc:
            raise unavailable(exc, request) from None

    @app.get("/api/v1/dates", response_model=DateCatalog)
    def dates(
        request: Request,
        snapshot_id: str | None = Query(default=None, pattern="^[a-f0-9]{64}$"),
        start_date: Annotated[CalendarDate | None, Query()] = None,
        days: int = Query(default=14, ge=1, le=14),
        cinema_id: str | None = Query(default=None, min_length=1, max_length=100),
    ) -> DateCatalog:
        if start_date is not None:
            try:
                start_date + timedelta(days=days)
            except OverflowError:
                raise HTTPException(
                    status_code=422, detail="Date range exceeds calendar"
                ) from None
        if cinema_id is not None and cinema_id not in {
            c.id for c in cinema_catalog().cinemas
        }:
            raise HTTPException(status_code=422, detail="Unknown configured cinema")
        try:
            return date_catalog(
                engine,
                snapshot_id=snapshot_id,
                start_date=start_date,
                days=days,
                cinema_id=cinema_id,
            )
        except SnapshotNotFound:
            raise HTTPException(status_code=404, detail="Snapshot not found") from None
        except (SQLAlchemyError, SchemaUnavailable) as exc:
            raise unavailable(exc, request) from None

    @app.get("/api/v1/films/{tmdb_id}/ratings", response_model=RatingsView)
    def film_ratings(
        request: Request, tmdb_id: Annotated[int, Path(ge=1, le=2**31 - 1)]
    ) -> RatingsView:
        from datetime import UTC, datetime

        try:
            result = ratings_view(
                engine, tmdb_id, int(datetime.now(UTC).timestamp() * 1000)
            )
            if result is None:
                raise HTTPException(status_code=404, detail="Verified film not found")
            return result
        except (SQLAlchemyError, SchemaUnavailable) as exc:
            raise unavailable(exc, request) from None

    @app.get("/api/v1/screenings/{screening_id}", response_model=ScreeningPage)
    def screening_detail(
        request: Request,
        screening_id: Annotated[str, Path(pattern="^[a-f0-9]{64}:[0-9]{1,5}$")],
    ) -> ScreeningPage:
        snapshot, ordinal = screening_id.split(":")
        try:
            result = screenings_page(
                engine, limit=1, offset=0, snapshot_id=snapshot, ordinal=int(ordinal)
            )
            if not result.screenings:
                raise HTTPException(status_code=404, detail="Screening not found")
            return result
        except SnapshotNotFound:
            raise HTTPException(status_code=404, detail="Screening not found") from None
        except (SQLAlchemyError, SchemaUnavailable) as exc:
            raise unavailable(exc, request) from None

    return app
