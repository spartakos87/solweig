"""Local FastAPI adapter for solweig.points. Run with one worker per cache."""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Annotated, Any
from zoneinfo import ZoneInfo

import numpy as np
import rasterio
import solweig
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from rasterio.io import MemoryFile
from rasterio.transform import Affine
from solweig.points import Observation, ObservationError, PointModel, SnapshotSolver

from .roads import Road, RoadShape, summarize_roads

SITE_ZONE = ZoneInfo(os.getenv("SOLWEIG_TIMEZONE", "Europe/Athens"))
ROAD_EXAMPLE = json.loads(Path(__file__).with_name("roads-example.json").read_text(encoding="utf-8"))

# Zero means no application-level limit. Set a positive cap per deployment.
MAX_POINTS = int(os.getenv("SOLWEIG_MAX_POINTS", "0")) or None
if MAX_POINTS is not None and MAX_POINTS < 0:
    raise ValueError("SOLWEIG_MAX_POINTS must be non-negative")

EXAMPLE = json.loads(Path(__file__).with_name("example.json").read_text(encoding="utf-8"))


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Conditions(Input):
    temperature_c: float = Field(ge=-100, le=60, strict=True, description="Air temperature, °C")
    humidity_pct: float = Field(ge=0, le=100, strict=True, description="Relative humidity, %")


class Sensor(Conditions):
    id: str | None = Field(default=None, min_length=1, max_length=128)
    lat: float = Field(ge=-90, le=90, strict=True, description="WGS84 latitude in degrees")
    lon: float = Field(ge=-180, le=180, strict=True, description="WGS84 longitude in degrees")

    def observation(self) -> Observation:
        return Observation(self.lat, self.lon, self.temperature_c, self.humidity_pct)


Sensors = Annotated[list[Sensor], Field(min_length=1, max_length=MAX_POINTS, examples=[EXAMPLE["points"]])]


class SnapshotInput(Input):
    timestamp: AwareDatetime = Field(description="End of interval, ISO 8601 timestamp with Z or explicit UTC offset")
    interval_minutes: float = Field(default=1, ge=1, le=1440, strict=True)
    global_rad_w_m2: float = Field(ge=0, le=2000, strict=True, description="Global horizontal irradiance, W/m²")
    wind_speed_m_s: float | None = Field(default=None, ge=0, le=100, strict=True, description="Wind at 10 m; for UTCI")
    reference_weather: Conditions | None = Field(
        default=None, description="Optional fast approximation: one reference Tmrt field, local Ta/RH for UTCI only."
    )

    @field_validator("timestamp")
    @classmethod
    def as_site_time(cls, value: datetime) -> datetime:
        # The model uses both the UTC offset and the LOCAL wall clock for physics.
        if not 1900 <= value.year <= 2100:
            raise ValueError("Provide a timestamp in 1900–2100")
        return value.astimezone(SITE_ZONE)

    @property
    def method(self) -> str:
        return "shared_reference" if self.reference_weather is not None else "per_observation"


class Batch(SnapshotInput):
    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE]})
    points: Sensors


class RoadBatch(SnapshotInput):
    model_config = ConfigDict(json_schema_extra={"examples": [ROAD_EXAMPLE]})
    mean_summer_is_air_temperature: bool = Field(
        default=False,
        strict=True,
        description="Confirm Mean_Summer is air temperature (°C), not land surface temperature.",
    )
    roads: list[Road] = Field(min_length=1, max_length=MAX_POINTS)


class Reading(Sensor):
    row: int
    col: int
    tmrt_c: float | None
    utci_c: float | None
    status: str


class Results(BaseModel):
    mode: str
    timestamp: datetime
    interval_minutes: float
    global_rad_w_m2: float
    wind_speed_m_s: float | None
    runs: int
    tmrt_method: str
    reference_weather: Conditions | None
    points: list[Reading]


def _prepare(directory: Path, cache: Path, *, demo: bool = False) -> PointModel:
    dsm = directory / ("DSM.tif" if demo else "dsm.tif")
    if not dsm.is_file():
        raise RuntimeError(f"Missing {dsm}. Mount your DSM, or explicitly set SOLWEIG_DEMO=1 for the Athens demo.")
    # This API computes entire neighbourhood grids in memory, not tiled city-scale time series.
    limit = int(os.getenv("SOLWEIG_MAX_CELLS", "1000000"))
    layers = {}
    for layer in ("dsm", "dem", "cdsm", "tdsm", "land_cover"):
        path = directory / f"{layer.upper() if demo else layer}.tif"
        if path.is_file():
            with rasterio.open(path) as src:
                if src.width * src.height > limit:
                    raise RuntimeError(f"{path.name} exceeds SOLWEIG_MAX_CELLS={limit}; crop before serving")
                if not src.crs or not src.crs.is_projected or src.crs.linear_units_factor[1] != 1:
                    raise RuntimeError(f"{path.name} must be projected in metres")
                tr = src.transform
                if tr.b or tr.d or tr.a <= 0 or not np.isclose(tr.a, -tr.e):
                    raise RuntimeError(f"{path.name} must have north-up square pixels")
            layers[layer] = path
    return PointModel(
        solweig.SurfaceData.prepare(
            dsm=dsm,
            dem=layers.get("dem"),
            cdsm=layers.get("cdsm"),
            tdsm=layers.get("tdsm"),
            land_cover=layers.get("land_cover"),
            working_dir=cache,
        )
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.lock = Lock()
    if os.getenv("SOLWEIG_GEOMETRY_ONLY", "0") == "1":
        app.state.mode = "geometry-only"
        app.state.model = None
        yield
        return
    demo = os.getenv("SOLWEIG_DEMO", "0") == "1"
    data = (
        Path(__file__).resolve().parents[1] / "demos/data/athens" if demo else Path(os.getenv("SOLWEIG_DATA", "/data"))
    )
    mode = "athens-demo" if demo else "site"
    cache = Path(os.getenv("SOLWEIG_CACHE", "/cache")) / mode
    if os.getenv("SOLWEIG_NO_GPU"):
        solweig.disable_gpu()
    app.state.mode = mode
    app.state.model = _prepare(data, cache, demo=demo)
    yield


app = FastAPI(title="SOLWEIG · Roads and stations", version="1.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Don't echo submitted data (including non-JSON NaN / Infinity) in errors.
    return JSONResponse(
        status_code=422,
        content={"detail": [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]},
    )


@contextmanager
def _exclusive(request: Request):
    # Rust releases the GIL and the prepared geometry has mutable caches.
    if request.app.state.model is None:
        raise HTTPException(503, "Geometry-only mode: provide a DSM to run SOLWEIG")
    lock = request.app.state.lock
    if not lock.acquire(blocking=False):
        raise HTTPException(503, "Simulation already in progress", headers={"Retry-After": "2"})
    try:
        yield request.app.state.model
    except ObservationError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        lock.release()


@app.get("/health")
def health(request: Request):
    """The service only becomes ready after surface preparation succeeds."""
    model = request.app.state.model
    surface = model.surface if model is not None else None
    return {
        "status": "ok",
        "mode": request.app.state.mode,
        "solweig": solweig.__version__,
        "shape": surface.dsm.shape if surface else None,
        "pixel_size_m": surface.pixel_size if surface else None,
        "timezone": SITE_ZONE.key,
        "max_points": MAX_POINTS,
    }


def _simulate(model: PointModel, batch: Batch, with_grid: bool):
    return model.calculate(
        [p.observation() for p in batch.points],
        timestamp=batch.timestamp,
        interval_minutes=batch.interval_minutes,
        global_rad_w_m2=batch.global_rad_w_m2,
        wind_speed_m_s=batch.wind_speed_m_s,
        with_grid=with_grid,
        reference_weather=(batch.reference_weather.temperature_c, batch.reference_weather.humidity_pct)
        if batch.reference_weather
        else None,
    )


@app.post("/v1/points")
def points(batch: Batch, request: Request) -> Results:
    """One result per input point in the original order; no inter-station averaging."""
    with _exclusive(request) as model:
        snapshot = _simulate(model, batch, with_grid=False)
        return Results(
            mode=request.app.state.mode,
            timestamp=batch.timestamp,
            interval_minutes=batch.interval_minutes,
            global_rad_w_m2=batch.global_rad_w_m2,
            wind_speed_m_s=batch.wind_speed_m_s,
            runs=snapshot.runs,
            tmrt_method=batch.method,
            reference_weather=batch.reference_weather,
            points=[
                Reading(**p.model_dump(), **asdict(value))
                for p, value in zip(batch.points, snapshot.points, strict=True)
            ],
        )


TIFF: dict[int | str, dict[str, Any]] = {
    200: {"content": {"image/tiff": {"schema": {"type": "string", "format": "binary"}}}}
}


def _geotiff(model: PointModel, grid: np.ndarray, mode: str, batch: Batch | None = None) -> Response:
    surface = model.surface
    assert surface.geotransform is not None
    tags = {"mode": mode, "method": "nearest_sensor_pixel", "solweig": solweig.__version__}
    if batch is not None:
        tags["timestamp"] = batch.timestamp.isoformat()
        tags["tmrt_method"] = batch.method
        if batch.reference_weather is not None:
            tags["reference_weather"] = batch.reference_weather.model_dump_json()
        tags["interval_minutes"] = str(batch.interval_minutes)
        tags["global_rad_w_m2"] = str(batch.global_rad_w_m2)
        tags["wind_speed_m_s"] = str(batch.wind_speed_m_s)
    with MemoryFile() as mem:
        with mem.open(
            driver="GTiff",
            height=grid.shape[1],
            width=grid.shape[2],
            count=grid.shape[0],
            dtype="float32",
            crs=surface.crs,
            transform=Affine.from_gdal(*surface.geotransform),
            nodata=np.nan,
            compress="deflate",
        ) as dst:
            dst.write(grid)
            dst.descriptions = ("temperature_c", "humidity_pct", "tmrt_c", "utci_c")[: grid.shape[0]]
            dst.update_tags(**tags)
        name = "weather" if batch is None else "snapshot"
        return Response(
            mem.read(),
            media_type="image/tiff",
            headers={"Content-Disposition": f'attachment; filename="{mode}-{name}.tif"', "X-SOLWEIG-Mode": mode},
        )


@app.post("/v1/map", response_class=Response, responses=TIFF)
def thermal_map(batch: Batch, request: Request):
    """Four-band GeoTIFF: nearest Ta/RH, modeled Tmrt and local UTCI."""
    with _exclusive(request) as model:
        grid = _simulate(model, batch, with_grid=True).grid
        assert grid is not None
        return _geotiff(model, grid, request.app.state.mode, batch)


@app.post("/v1/weather", response_class=Response, responses=TIFF)
def weather(points: Sensors, request: Request):
    """Raw station list to a two-band Ta/RH GeoTIFF. No radiation/comfort simulation."""
    with _exclusive(request) as model:
        grid = model.weather_grid([p.observation() for p in points])
        return _geotiff(model, grid, request.app.state.mode)


@app.post("/v1/roads/geometry")
def geometry(
    rows: Annotated[list[RoadShape], Field(min_length=1, max_length=MAX_POINTS, examples=[ROAD_EXAMPLE["roads"]])],
):
    """Raw rows to GeoJSON with original vertices and WGS84 geodesic length; no DSM or weather needed."""
    return {"type": "FeatureCollection", "features": [row.feature() for row in rows]}


@app.post("/v1/roads")
def roads(batch: RoadBatch, request: Request):
    """Length-weighted cell values along each centreline. Returns an ordered GeoJSON FeatureCollection."""
    with _exclusive(request) as model:
        ref = batch.reference_weather
        solver = SnapshotSolver(
            model.surface,
            batch.timestamp,
            batch.global_rad_w_m2,
            batch.wind_speed_m_s,
            batch.interval_minutes,
            (ref.temperature_c, ref.humidity_pct) if ref else None,
        )
        features = summarize_roads(model, solver, batch.roads, batch.mean_summer_is_air_temperature)
        return {
            "type": "FeatureCollection",
            "mode": request.app.state.mode,
            "timestamp": batch.timestamp.isoformat(),
            "timestamp_utc": batch.timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "interval_minutes": batch.interval_minutes,
            "global_rad_w_m2": batch.global_rad_w_m2,
            "wind_speed_m_s": batch.wind_speed_m_s,
            "tmrt_method": batch.method,
            "reference_weather": ref,
            "runs": solver.runs,
            "features": features,
        }
