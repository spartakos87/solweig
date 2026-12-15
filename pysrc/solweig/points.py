"""Simultaneous station observations on one prepared neighbourhood DSM.

A station is NOT a timestep. Reuse geometry, but never carry thermal state from
one station (or request) to another. By default each distinct (Ta, RH) drives
the full single-step model. Passing a reference pair shares only Tmrt.
The optional grid is a nearest-station mosaic of those
independent runs, not a spatially coupled atmospheric simulation.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from numpy.typing import NDArray

from ._compat import GDAL_ENV
from .api import Location, SurfaceData, ThermalState, Weather, _calculate_single, validate_inputs
from .postprocess import compute_utci_grid


class ObservationError(ValueError):
    """Invalid batch or observations that cannot be located on this DSM."""


@dataclass(frozen=True)
class Observation:
    lat: float
    lon: float
    temperature_c: float
    humidity_pct: float


@dataclass(frozen=True)
class PointResult:
    row: int
    col: int
    tmrt_c: float | None
    utci_c: float | None
    status: str


@dataclass(frozen=True)
class Snapshot:
    points: list[PointResult]  # Same order as the input.
    runs: int
    # When requested: [Ta (C), RH (%), Tmrt (C), UTCI (C)], NaN outside the mask.
    grid: NDArray[np.float32] | None


def _check(name: str, value: float, lower: float, upper: float) -> None:
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ObservationError(f"{name} must be finite and in [{lower}, {upper}]")


def _projector(wkt: str):
    """Convert (longitude, latitude) to projected (x, y) metres on either backend."""
    if GDAL_ENV:
        from osgeo import osr

        src, dst = osr.SpatialReference(), osr.SpatialReference()
        src.ImportFromEPSG(4326)
        dst.ImportFromWkt(wkt)
        src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        if not dst.IsProjected() or not math.isclose(dst.GetLinearUnits(), 1):
            raise ValueError("A projected DSM in metres is required")
        convert = osr.CoordinateTransformation(src, dst)
        return lambda lon, lat: convert.TransformPoint(lon, lat)[:2]

    from pyproj import CRS, Transformer

    crs = CRS.from_wkt(wkt)
    if not crs.is_projected or not all(math.isclose(a.unit_conversion_factor, 1) for a in crs.axis_info[:2]):
        raise ValueError("A projected DSM in metres is required")
    return Transformer.from_crs(4326, crs, always_xy=True).transform


class SnapshotSolver:
    """Stateless-in-time radiation runs sharing one geometry and observation time.

    Call tmrt once per distinct station pair, then comfort on the sampled cells.
    Only an explicitly requested reference raster may be reused across pairs.
    """

    def __init__(
        self,
        surface: SurfaceData,
        timestamp: datetime,
        global_rad_w_m2: float,
        wind_speed_m_s: float | None,
        interval_minutes: float,
        reference_weather: tuple[float, float] | None,
    ):
        offset = timestamp.utcoffset()
        if offset is None:
            raise ObservationError("timestamp needs a UTC offset")
        _check("global_rad_w_m2", global_rad_w_m2, 0, 2000)
        _check("interval_minutes", interval_minutes, 1, 1440)
        if wind_speed_m_s is not None:
            _check("wind_speed_m_s", wind_speed_m_s, 0, 100)
        self.surface = surface
        self.timestamp = timestamp
        self.radiation = global_rad_w_m2
        self.wind = wind_speed_m_s
        self.interval = interval_minutes
        self.location = Location.from_surface(surface, utc_offset=offset.total_seconds() / 3600)
        self.runs = 0
        self.reference = reference_weather
        self.shared: NDArray[np.floating] | None = None
        if reference_weather is not None:
            _check("reference_weather.temperature_c", reference_weather[0], -100, 60)
            _check("reference_weather.humidity_pct", reference_weather[1], 0, 100)

    def tmrt(self, ta: float, rh: float) -> NDArray[np.floating]:
        if self.shared is not None:
            return self.shared
        if self.reference is not None:
            ta, rh = self.reference
        self.runs += 1
        weather = Weather(
            datetime=self.timestamp.replace(tzinfo=None),
            ta=ta,
            rh=rh,
            global_rad=self.radiation,
            ws=self.wind if self.wind is not None else 0.0,
            timestep_minutes=self.interval,
        )
        state = ThermalState.initial(self.surface.dsm.shape)
        state.timestep_dec = self.interval / 1440
        # This is the same in-memory solver that calculate() calls for one
        # tile and one timestep. Avoid writing a summary directory per sensor.
        grid = _calculate_single(
            self.surface,
            self.location,
            weather,
            state=state,
            return_state_copy=False,
            _requested_outputs={"tmrt"},
        ).tmrt

        if self.reference is not None:
            self.shared = grid
        return grid

    def comfort(self, samples: NDArray[np.floating], ta: float, rh: float) -> NDArray[np.floating]:
        """Compute UTCI at sampled cells; mask unavailable/out-of-range values."""
        wind_speed_m_s = self.wind
        samples[~np.isfinite(samples) | (samples <= -999)] = np.nan
        utci = np.full_like(samples, np.nan)
        if wind_speed_m_s is not None and 0.5 <= wind_speed_m_s <= 17 and -50 <= ta <= 50:
            utci = compute_utci_grid(samples, ta, rh, wind_speed_m_s)
            utci[(samples - ta < -30) | (samples - ta > 70) | ~np.isfinite(utci)] = np.nan

        return utci


class PointModel:
    """One prepared, georeferenced surface. Serialize calls sharing a surface."""

    def __init__(self, surface: SurfaceData):
        if not surface.crs or surface.geotransform is None:
            raise ValueError("Use SurfaceData.prepare with a georeferenced DSM")
        self.x0, self.dx, rx, self.y0, ry, self.dy = surface.geotransform
        if rx or ry or self.dx <= 0 or not math.isclose(self.dx, -self.dy):
            raise ValueError("Use a north-up DSM with square pixels")
        self.project = _projector(surface.crs)
        validate_inputs(surface)
        self.surface = surface
        self.valid = np.isfinite(surface.dsm)
        if surface.valid_mask is not None:
            self.valid &= surface.valid_mask

    def _locate(self, points: Sequence[Observation]) -> list[tuple[int, int]]:
        if not points:
            raise ObservationError("At least one point is required")
        height, width = self.valid.shape
        cells = []
        for i, p in enumerate(points):
            _check(f"points[{i}].lat", p.lat, -90, 90)
            _check(f"points[{i}].lon", p.lon, -180, 180)
            _check(f"points[{i}].temperature_c", p.temperature_c, -100, 60)
            _check(f"points[{i}].humidity_pct", p.humidity_pct, 0, 100)
            x, y = self.project(p.lon, p.lat)
            r, c = (y - self.y0) / self.dy, (x - self.x0) / self.dx
            # Check before converting to int (int(-0.2) == 0; NaN must fail too).
            if not (0 <= r < height and 0 <= c < width):
                raise ObservationError(f"points[{i}] is outside the prepared DSM")
            cell = (math.floor(r), math.floor(c))
            if not self.valid[cell]:
                raise ObservationError(f"points[{i}] is on a NoData cell")
            cells.append(cell)
        return cells

    def _zones(self, cells: list[tuple[int, int]]) -> NDArray[np.int32]:
        """Linear-size distance transform, not a stations-by-raster distance cube."""
        from scipy.ndimage import distance_transform_edt

        if len(set(cells)) != len(cells):
            raise ObservationError("A map needs distinct sensor pixels; use the points endpoint for colocated readings")
        sensors = np.full(self.valid.shape, -1, dtype=np.int32)
        row, col = zip(*cells, strict=True)
        sensors[row, col] = np.arange(len(cells))
        nearest = distance_transform_edt(sensors < 0, return_distances=False, return_indices=True)
        return sensors[nearest[0], nearest[1]]

    def weather_grid(self, points: Sequence[Observation]) -> NDArray[np.float32]:
        """Nearest-station Ta/RH bands only, without invoking the radiation model."""
        zone = self._zones(self._locate(points))
        values = np.array([(p.temperature_c, p.humidity_pct) for p in points], dtype=np.float32)
        grid = values.T[:, zone]
        grid[:, ~self.valid] = np.nan
        return grid

    def calculate(
        self,
        points: Sequence[Observation],
        *,
        timestamp: datetime,
        global_rad_w_m2: float,
        wind_speed_m_s: float | None = None,
        interval_minutes: float = 1.0,
        with_grid: bool = False,
        reference_weather: tuple[float, float] | None = None,
    ) -> Snapshot:
        """One end-of-interval local time with offset. No assumed wind for UTCI.

        Opt in to one shared Tmrt raster by supplying reference_weather=(Ta, RH).
        Then local Ta and RH affect UTCI only; the default uses both for Tmrt too.
        """
        solver = SnapshotSolver(
            self.surface, timestamp, global_rad_w_m2, wind_speed_m_s, interval_minutes, reference_weather
        )
        cells = self._locate(points)
        zone = self._zones(cells) if with_grid else None
        grid = np.full((4, *self.valid.shape), np.nan, dtype=np.float32) if with_grid else None
        groups: dict[tuple[float, float], list[int]] = {}
        for i, p in enumerate(points):
            groups.setdefault((p.temperature_c, p.humidity_pct), []).append(i)

        # Partition valid cells once. A per-group full-grid mask becomes
        # expensive when thousands of stations share a single reference run.
        partitions = None
        if zone is not None:
            group_id = np.empty(len(points), dtype=np.int32)
            for k, indices in enumerate(groups.values()):
                group_id[indices] = k
            valid = np.flatnonzero(self.valid)
            owners = group_id[zone.ravel()[valid]]
            ordered = valid[np.argsort(owners, kind="stable")]
            partitions = np.split(ordered, np.cumsum(np.bincount(owners))[:-1])

        results: dict[int, PointResult] = {}
        for k, ((ta, rh), indices) in enumerate(groups.items()):
            tmrt = solver.tmrt(ta, rh)
            if partitions is None:
                rows, cols = zip(*(cells[i] for i in indices), strict=True)
                samples = tmrt[rows, cols].reshape(1, -1)
            else:
                samples = tmrt.ravel()[partitions[k]].reshape(1, -1)
            utci = solver.comfort(samples, ta, rh)

            if grid is not None and partitions is not None:
                sel = partitions[k]
                bands = grid.reshape(4, -1)
                bands[0, sel] = ta
                bands[1, sel] = rh
                bands[2, sel] = samples.ravel()
                bands[3, sel] = utci.ravel()

            for j, i in enumerate(indices):
                row, col = cells[i]
                t = float(tmrt[row, col])
                u = float(grid[3, row, col] if grid is not None else utci[0, j])
                if not math.isfinite(t) or t <= -999:
                    results[i] = PointResult(row, col, None, None, "no_tmrt")
                elif not math.isfinite(u):
                    status = "wind_missing" if wind_speed_m_s is None else "utci_unavailable"
                    results[i] = PointResult(row, col, t, None, status)
                else:
                    results[i] = PointResult(row, col, t, u, "ok")
        return Snapshot([results[i] for i in range(len(points))], solver.runs, grid)
