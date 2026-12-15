"""WGS84 road-centreline input, metric raster traversal and road summaries."""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import pairwise
from typing import Annotated

import numpy as np
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator
from pyproj import Geod
from shapely import from_wkt
from shapely.errors import GEOSException
from solweig.points import ObservationError, PointModel, SnapshotSolver

_GEOD = Geod(ellps="WGS84")


class RoadShape(BaseModel):
    """Keep row keys; ignore unrelated DB attributes, including Shape_Length."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    OBJECTID: int | str | None = None
    osm_id: int | str | None = None
    name: str | None = None
    coordinates: list[
        tuple[
            Annotated[float, Field(ge=-180, le=180, strict=True)],
            Annotated[float, Field(ge=-90, le=90, strict=True)],
        ]
    ] = Field(
        min_length=2,
        validation_alias=AliasChoices("coordinates", "Shape"),
        description="Ordered [longitude, latitude] pairs in WGS84. Legacy Shape WKT is also accepted.",
    )
    _length: float = PrivateAttr()

    @field_validator("coordinates", mode="before")
    @classmethod
    def from_legacy_wkt(cls, value):
        if not isinstance(value, str):
            return value
        wkt = value.strip()
        if wkt.upper().startswith("SRID=4326;"):
            wkt = wkt[10:].lstrip()
        if not wkt.upper().startswith("LINESTRING"):
            raise ValueError("Shape must be a WGS84 LINESTRING")
        try:
            line = from_wkt(wkt)
        except (GEOSException, ValueError) as exc:
            raise ValueError("Invalid Shape WKT") from exc
        if line.geom_type != "LineString" or line.is_empty or line.has_z or getattr(line, "has_m", False):
            raise ValueError("Use a nonempty 2D LINESTRING")
        return list(line.coords)

    @model_validator(mode="after")
    def check_length(self):
        lons, lats = zip(*self.coordinates, strict=True)
        self._length = float(_GEOD.line_length(lons, lats))
        if not math.isfinite(self._length) or self._length <= 0:
            raise ValueError("Line must contain at least two distinct vertices")
        return self

    def feature(self) -> dict:
        return {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": self.coordinates},
            "properties": {
                **self.model_dump(include={"OBJECTID", "osm_id", "name"}, exclude_none=True),
                "vertex_count": len(self.coordinates),
                "length_m": self._length,
            },
        }


class Road(RoadShape):
    temperature: float = Field(
        ge=-100,
        le=60,
        strict=True,
        description="Air temperature in °C, not land surface temperature",
        validation_alias=AliasChoices("temperature", "temperature_c", "Mean_Summer"),
    )
    humidity: float = Field(
        ge=0,
        le=100,
        strict=True,
        description="Relative humidity in %",
        validation_alias=AliasChoices("humidity", "Mean_humidity", "humidity_pct"),
    )


def _crossings(x: float, y: float, dx: float, dy: float, width: int, height: int):
    """Clip segment to raster, then split at every interior grid line.

    Each open interval has exactly one owner pixel. Lines on a grid edge
    belong to the right/bottom cell, and corner touches have zero length.
    """
    enter, leave = 0.0, 1.0
    axes = ((x, dx, width), (y, dy, height))
    for start, delta, size in axes:
        if delta == 0:
            if not 0 <= start < size:
                return
            continue
        a, b = -start / delta, (size - start) / delta
        enter = max(enter, min(a, b))
        leave = min(leave, max(a, b))
        if enter >= leave:
            return

    cuts = [enter, leave]
    for start, delta, size in axes:
        if delta == 0:
            continue
        low, high = sorted((start + enter * delta, start + leave * delta))
        for edge in range(max(1, math.floor(low) + 1), min(size, math.ceil(high))):
            t = (edge - start) / delta
            if enter < t < leave:
                cuts.append(t)
    for a, b in pairwise(sorted(cuts)):
        if b - a <= 1e-14:
            continue
        mid = (a + b) / 2
        col, row = math.floor(x + mid * dx), math.floor(y + mid * dy)
        if 0 <= col < width and 0 <= row < height:
            yield row, col, b - a


def _trace(model: PointModel, road: RoadShape):
    """Run on projected vertices, not a degrees-based length or a centroid."""
    height, width = model.valid.shape
    xy = []
    for lon, lat in road.coordinates:
        x, y = model.project(lon, lat)
        if not math.isfinite(x) or not math.isfinite(y):
            raise ObservationError("A vertex cannot be projected to the DSM CRS")
        xy.append(((x - model.x0) / model.dx, (y - model.y0) / model.dy))
    lengths: dict[int, float] = {}
    total = inside = 0.0
    for (x, y), (x1, y1) in pairwise(xy):
        dx, dy = x1 - x, y1 - y
        length = math.hypot(dx, dy) * model.dx
        if length == 0:
            continue
        total += length
        for r, c, frac in _crossings(x, y, dx, dy, width, height):
            inside += frac * length
            if model.valid[r, c]:
                index = r * width + c
                lengths[index] = lengths.get(index, 0.0) + frac * length
    if not total:
        raise ObservationError("Zero-length road in the projected CRS")
    return total, inside, np.fromiter(lengths, dtype=np.intp), np.fromiter(lengths.values(), dtype=float)


def _mean(values: np.ndarray, weights: np.ndarray) -> tuple[float | None, float]:
    mask = np.isfinite(values)
    usable = weights[mask]
    length = float(usable.sum())
    if not length:
        return None, 0.0
    return float(np.dot(values[mask], usable) / length), length


def summarize_roads(model: PointModel, solver: SnapshotSolver, roads: Sequence[Road]) -> list[dict]:
    """Length-weighted measures per original road. Do not mix intersecting lines."""
    groups: dict[tuple[float, float], list[int]] = {}
    features = []
    for i, road in enumerate(roads):
        key = (road.temperature, road.humidity)
        groups.setdefault(key, []).append(i)
        features.append(road.feature())

    for (ta, rh), indices in groups.items():
        field = None
        for i in indices:
            total, inside, cells, weights = _trace(model, roads[i])
            p = features[i]["properties"]
            p.update(
                temperature=ta,
                humidity=rh,
                cell_count=len(cells),
                coverage_fraction=min(1.0, float(weights.sum()) / total),
                tmrt_c=None,
                utci_c=None,
                tmrt_fraction=0.0,
                utci_fraction=0.0,
            )
            if not len(cells):
                p["status"] = "outside_dsm" if not inside else "nodata"
                continue
            if field is None:
                field = solver.tmrt(ta, rh).ravel()
            samples = field[cells].reshape(1, -1)
            utci = solver.comfort(samples, ta, rh)
            p["tmrt_c"], tmrt_length = _mean(samples.ravel(), weights)
            p["utci_c"], utci_length = _mean(utci.ravel(), weights)
            p["tmrt_fraction"] = min(1.0, tmrt_length / total)
            p["utci_fraction"] = min(1.0, utci_length / total)
            if not tmrt_length:
                p["status"] = "no_tmrt"
            elif p["tmrt_fraction"] < 1 - 1e-9:
                p["status"] = "partial"
            elif solver.wind is None:
                p["status"] = "wind_missing"
            elif not utci_length:
                p["status"] = "utci_unavailable"
            elif p["utci_fraction"] < 1 - 1e-9:
                p["status"] = "partial"
            else:
                p["status"] = "ok"
    return features
