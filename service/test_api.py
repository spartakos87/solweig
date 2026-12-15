"""Integration tests: real Rust solver, no external data, network or mocks."""

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import rasterio
import shapely
import solweig
from fastapi.testclient import TestClient
from pyproj import Transformer
from rasterio.io import MemoryFile
from rasterio.transform import Affine, from_origin
from starlette.datastructures import State

from .main import _prepare, app


def _test_surface(directory: Path, origin=(476800, 4206250)) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "dsm.tif"
    dsm = np.full((80, 80), 50, dtype="float32")
    dsm[10:30, 5:15] += 12
    dsm[51:70, 47:57] += 20
    dsm[4, 4] = -9999  # Exercise the NoData mask.
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=80,
        height=80,
        count=1,
        dtype="float32",
        crs="EPSG:2100",
        transform=from_origin(*origin, 5, 5),
        nodata=-9999,
    ) as dataset:
        dataset.write(dsm, 1)
    return path


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    site = tmp_path_factory.mktemp("site")
    _test_surface(site)
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("SOLWEIG_DEMO", "0")
        monkeypatch.setenv("SOLWEIG_DATA", str(site))
        monkeypatch.setenv("SOLWEIG_CACHE", str(site / "cache"))
        monkeypatch.setenv("SOLWEIG_NO_GPU", "1")
        with TestClient(app) as session:
            yield session


@pytest.fixture
def batch():
    return json.loads(Path(__file__).with_name("example.json").read_text())


def test_each_station_matches_an_independent_solweig_run(client, batch, tmp_path):
    health = client.get("/health").json()
    assert health["mode"] == "site" and health["shape"] == [80, 80]
    response = client.post("/v1/points", json=batch)
    assert response.status_code == 200
    output = response.json()
    assert output["runs"] == 3 and output["timestamp"] == batch["timestamp"]
    surface = app.state.model.surface
    location = solweig.Location.from_surface(surface, utc_offset=3)
    for p, expected, actual in zip(batch["points"], [(18, 21), (42, 35), (63, 64)], output["points"], strict=True):
        assert actual["id"] == p["id"]
        assert (actual["row"], actual["col"]) == expected
        weather = solweig.Weather(
            datetime=datetime(2026, 7, 15, 14),
            ta=p["temperature_c"],
            rh=p["humidity_pct"],
            global_rad=820,
            ws=2,
            timestep_minutes=5,
        )
        summary = solweig.calculate(surface, [weather], location, output_dir=tmp_path / p["id"])
        assert actual["tmrt_c"] == pytest.approx(summary.tmrt_mean[expected], abs=1e-4)
        assert actual["utci_c"] == pytest.approx(summary.utci_mean[expected], abs=1e-4)


def test_same_coordinate_and_order_independence(client, batch):
    a = batch["points"][0]
    batch["points"] = [a, {**a, "id": "hot", "temperature_c": 40}, {**a, "id": "humid", "humidity_pct": 75}]
    results = client.post("/v1/points", json=batch).json()["points"]
    assert len({p["tmrt_c"] for p in results}) == 3
    assert len({p["utci_c"] for p in results}) == 3
    batch["points"].reverse()
    assert client.post("/v1/points", json=batch).json()["points"] == results[::-1]
    assert client.post("/v1/map", json=batch).status_code == 422
    assert client.post("/v1/weather", json=batch["points"]).status_code == 422


def test_reuse_identical_weather_but_extract_distinct_cells(client, batch):
    a, _, c = batch["points"]
    c.update(temperature_c=a["temperature_c"], humidity_pct=a["humidity_pct"])
    result = client.post("/v1/points", json=batch).json()
    assert result["runs"] == 2
    assert [p["id"] for p in result["points"]] == ["A", "B", "C"]
    assert result["points"][0]["col"] != result["points"][2]["col"]
    assert client.post("/v1/map", json=batch).status_code == 200


def test_maps_are_georeferenced_and_match_points(client, batch):
    readings = client.post("/v1/points", json=batch).json()["points"]
    for endpoint, body, bands in [("weather", batch["points"], 2), ("map", batch, 4)]:
        response = client.post("/v1/" + endpoint, json=body)
        assert response.status_code == 200 and response.headers["content-type"] == "image/tiff"
        with MemoryFile(response.content) as mem, mem.open() as src:
            assert src.crs.to_epsg() == 2100
            assert src.transform == Affine.from_gdal(*app.state.model.surface.geotransform)
            assert src.descriptions == ("temperature_c", "humidity_pct", "tmrt_c", "utci_c")[:bands]
            assert src.tags()["mode"] == "site"
            grid = src.read()
            assert np.isnan(grid[:, 4, 4]).all()
            for item in readings:
                at_sensor = grid[:, item["row"], item["col"]]
                np.testing.assert_allclose(at_sensor, [item[key] for key in src.descriptions], atol=1e-4)
            assert grid[0, 18, 20] == pytest.approx(readings[0]["temperature_c"])
            assert grid[1, 63, 65] == pytest.approx(readings[2]["humidity_pct"])


def test_night_and_missing_wind(client, batch):
    batch.update(timestamp="2026-07-15T01:00:00+03:00", global_rad_w_m2=0, points=batch["points"][:1])
    del batch["wind_speed_m_s"]
    result = client.post("/v1/points", json=batch).json()["points"][0]
    assert np.isfinite(result["tmrt_c"]) and result["utci_c"] is None
    batch["wind_speed_m_s"] = 0
    assert client.post("/v1/points", json=batch).json()["points"][0]["utci_c"] is None


@pytest.mark.parametrize(
    "key, value",
    [
        ("timestamp", "2026-07-15T14:00:00"),
        ("global_rad_w_m2", -1),
        ("interval_minutes", 0),
        ("wind_speed_m_s", -0.5),
        ("points", []),
        ("points", [{}]),
        ("typo", 1),
    ],
)
def test_bad_request(client, batch, key, value):
    batch[key] = value
    assert client.post("/v1/points", json=batch).status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"humidity_pct": 101},
        {"temperature_c": "not a number"},
        {"lat": 99},
        {"lon": 182},
        {"lat": 39.0},
        {"temperature_c": True},
        {"extra": 1},
    ],
)
def test_bad_sensor(client, batch, change):
    batch["points"][1].update(change)
    assert client.post("/v1/points", json=batch).status_code == 422


def test_invalid_pixel_is_not_silently_clipped(client, batch):
    transform = Affine.from_gdal(*app.state.model.surface.geotransform)
    convert = Transformer.from_crs(2100, 4326, always_xy=True)
    for pixel, reason in [((4.5, 4.5), "NoData"), ((-0.1, 40.5), "outside")]:
        lon, lat = convert.transform(transform.c + transform.a * pixel[0], transform.f + transform.e * pixel[1])
        batch["points"][1].update(lon=lon, lat=lat)
        result = client.post("/v1/points", json=batch)
        assert result.status_code == 422
        assert reason in result.json()["detail"] and "points[1]" in result.json()["detail"]


def test_missing_radiation_and_nonfinite_value(client, batch):
    del batch["global_rad_w_m2"]
    assert client.post("/v1/points", json=batch).status_code == 422
    invalid = json.dumps(batch["points"]).replace("32.4", "NaN")
    assert client.post("/v1/weather", content=invalid, headers={"Content-Type": "application/json"}).status_code == 422


def test_busy_surface_fails_fast(client, batch):
    with app.state.lock:
        response = client.post("/v1/points", json=batch)
        assert response.status_code == 503 and "Retry-After" in response.headers
        assert client.get("/health").status_code == 200


def test_missing_or_oversized_site_fails_closed(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="Missing"):
        _prepare(tmp_path, tmp_path / "cache")
    _test_surface(tmp_path)
    monkeypatch.setenv("SOLWEIG_MAX_CELLS", "100")
    with pytest.raises(RuntimeError, match="crop"):
        _prepare(tmp_path, tmp_path / "cache")


def test_swagger_has_runnable_example(client, batch):
    schema = client.get("/openapi.json").json()
    assert schema["components"]["schemas"]["Batch"]["examples"][0] == batch
    assert "image/tiff" in schema["paths"]["/v1/map"]["post"]["responses"]["200"]["content"]


def test_site_mode_and_reopening_the_cache(tmp_path, monkeypatch, batch):
    monkeypatch.setattr(app, "state", State())
    _test_surface(tmp_path)
    monkeypatch.setenv("SOLWEIG_DEMO", "0")
    monkeypatch.setenv("SOLWEIG_DATA", str(tmp_path))
    monkeypatch.setenv("SOLWEIG_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SOLWEIG_NO_GPU", "1")
    readings = []
    for _ in range(2):
        with TestClient(app) as session:
            assert session.get("/health").json()["mode"] == "site"
            response = session.post("/v1/points", json=batch)
            assert response.status_code == 200
            readings.append([p["tmrt_c"] for p in response.json()["points"]])
    np.testing.assert_allclose(readings[0], readings[1], atol=1e-4)


def test_bundled_athens_example(tmp_path, monkeypatch, batch):
    monkeypatch.setattr(app, "state", State())
    monkeypatch.setenv("SOLWEIG_DEMO", "1")
    monkeypatch.setenv("SOLWEIG_CACHE", str(tmp_path))
    monkeypatch.setenv("SOLWEIG_NO_GPU", "1")
    with TestClient(app) as session:
        health = session.get("/health").json()
        assert health["mode"] == "athens-demo" and health["shape"] == [400, 400]
        response = session.post("/v1/points", json=batch)
        assert response.status_code == 200
        results = response.json()["points"]
        assert [(p["row"], p["col"]) for p in results] == [(90, 106), (210, 177), (319, 320)]
        assert all(np.isfinite(p["utci_c"]) for p in results)


def test_reference_weather_is_explicit_and_local_utci_is_preserved(client, batch):
    a = batch["points"][0]
    batch["points"] = [a, {**a, "id": "B", "temperature_c": 38, "humidity_pct": 35}]
    original = client.post("/v1/points", json=batch).json()
    assert original["tmrt_method"] == "per_observation" and original["runs"] == 2
    batch["reference_weather"] = {"temperature_c": a["temperature_c"], "humidity_pct": a["humidity_pct"]}
    shared = client.post("/v1/points", json=batch).json()
    assert shared["tmrt_method"] == "shared_reference" and shared["runs"] == 1
    one, two = shared["points"]
    assert one["tmrt_c"] == two["tmrt_c"] == original["points"][0]["tmrt_c"]
    assert one["utci_c"] != two["utci_c"]


def test_variable_batch_lengths_keep_every_id(client, batch):
    assert client.get("/health").json()["max_points"] is None
    for n in (1, 14000, 20000, 7):
        batch["points"] = [dict(batch["points"][0], id=str(i)) for i in range(n)]
        response = client.post("/v1/points", json=batch)
        assert response.status_code == 200
        data = response.json()
        assert data["runs"] == 1
        assert [p["id"] for p in data["points"]] == [str(i) for i in range(n)]


@pytest.fixture
def road_batch():
    return json.loads(Path(__file__).with_name("roads-example.json").read_text())


def test_road_means_match_independent_cell_intersections(client, road_batch, tmp_path):
    road = road_batch["roads"][0]
    road_batch["roads"] = [road, {**road, "coordinates": road["coordinates"][::-1]}]
    result = client.post("/v1/roads", json=road_batch).json()
    assert result["timestamp"] == "2026-07-15T14:00:00+03:00"
    assert result["timestamp_utc"] == road_batch["timestamp"] and result["runs"] == 1
    surface = app.state.model.surface
    weather = solweig.Weather(
        datetime=datetime(2026, 7, 15, 14), ta=32.4, rh=45, global_rad=820, ws=2, timestep_minutes=5
    )
    location = solweig.Location.from_surface(surface, utc_offset=3)
    summary = solweig.calculate(surface, [weather], location, output_dir=tmp_path)
    project = Transformer.from_crs(4326, 2100, always_xy=True).transform
    line = shapely.LineString([project(*pair) for pair in road["coordinates"]])
    rows, cols = np.indices(surface.dsm.shape)
    x, y = 476800 + 5 * cols, 4206250 - 5 * rows
    weights = shapely.length(shapely.intersection(line, shapely.box(x, y - 5, x + 5, y)))
    use = weights > 0
    for feature in result["features"]:
        props = feature["properties"]
        assert props["status"] == "ok" and props["cell_count"] == use.sum()
        assert props["coverage_fraction"] == pytest.approx(1.0)
        for field, grid in (("tmrt_c", summary.tmrt_mean), ("utci_c", summary.utci_mean)):
            expected = np.average(grid[use], weights=weights[use])
            assert props[field] == pytest.approx(expected, abs=1e-4)


def test_road_wkt_and_partial_coverage(client, road_batch):
    road = road_batch["roads"][0]
    wkt = ", ".join(f"{lon} {lat}" for lon, lat in road["coordinates"])
    legacy = {"Shape": f"LINESTRING ({wkt})", "Mean_Summer": road["temperature"], "Mean_humidity": road["humidity"]}
    clipped = {**road, "coordinates": [road["coordinates"][0], [23.73, 38.0054]]}
    road_batch["roads"] = [road, legacy, clipped]
    first, second, third = client.post("/v1/roads", json=road_batch).json()["features"]
    assert first == second
    assert third["properties"]["status"] == "partial"
    assert 0 < third["properties"]["coverage_fraction"] < 1
    bad = {**road, "coordinates": [road["coordinates"][0]]}
    assert client.post("/v1/roads/geometry", json=[bad]).status_code == 422


def test_two_city_batches_and_wrong_dsm(tmp_path, monkeypatch, batch, road_batch):
    # Synthetic grids around the two sets of example coordinates, not city-wide surveys.
    monkeypatch.setattr(app, "state", State())
    _test_surface(tmp_path / "athens")
    _test_surface(tmp_path / "thessaloniki", origin=(410260, 4498250))
    monkeypatch.setenv("SOLWEIG_DATA", str(tmp_path))
    monkeypatch.setenv("SOLWEIG_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SOLWEIG_NO_GPU", "1")
    monkeypatch.setenv("SOLWEIG_DEMO", "0")
    monkeypatch.setenv("SOLWEIG_GEOMETRY_ONLY", "0")
    athens = road_batch["roads"][0]
    north: dict = {"coordinates": [[22.943, 40.631], [22.944, 40.6313]], "temperature": 30, "humidity": 55}
    road_batch["roads"] = [athens, north]
    batch["points"] = []
    with TestClient(app) as session:
        assert [s["city"] for s in session.get("/v1/cities").json()["cities"]] == ["athens", "thessaloniki"]
        assert session.post("/v1/roads", json=road_batch).status_code == 422
        mixed = session.post("/v1/roads", json={**road_batch, "city": "athens"}).json()
        outside = mixed["features"][1]["properties"]
        assert outside["status"] == "outside_dsm" and outside["tmrt_c"] is None and outside["utci_c"] is None
        assert mixed["runs"] == 1
        for city, road, count in (("athens", athens, 200), ("thessaloniki", north, 800)):
            lon, lat = road["coordinates"][0]
            points = [
                {
                    "lon": lon + i * 1e-6,
                    "lat": lat,
                    "temperature_c": road["temperature"],
                    "humidity_pct": road["humidity"],
                }
                for i in range(count)
            ]
            result = session.post("/v1/points", json={**batch, "points": points, "city": city}).json()
            assert result["city"] == city and result["runs"] == 1
            assert [r["lon"] for r in result["points"]] == [p["lon"] for p in points]
            assert all(p["status"] == "ok" for p in result["points"])
            batch["points"].extend(points)
            lines = session.post("/v1/roads", json={**road_batch, "city": city, "roads": [road]}).json()
            assert lines["city"] == city and lines["features"][0]["properties"]["status"] == "ok"
        assert session.post("/v1/points", json=batch).status_code == 422
        error = session.post("/v1/points", json={**batch, "city": "athens"})
        assert error.status_code == 422 and "points[200]" in error.json()["detail"]
