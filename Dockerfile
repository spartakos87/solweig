FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SOLWEIG_NO_GPU=1
WORKDIR /app

# Rasterio's bundled GDAL links to libexpat.so.1, which is absent from slim.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

# Keep the release ABI in sync with this checkout. Only reuse the wheel's
# compiled extension; import the Python package (including points) from the fork.
COPY pyproject.toml service/requirements.txt ./
RUN version="$(python -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')" \
    && pip install --no-cache-dir --only-binary=:all: "solweig==${version}" -r requirements.txt \
    && python -c "import rasterio" \
    && useradd --uid 10001 --create-home solweig \
    && mkdir -p /cache /data && chown solweig:solweig /cache
COPY pysrc/solweig/ ./pysrc/solweig/
RUN platlib="$(python -c 'import sysconfig; print(sysconfig.get_path("platlib"))')" \
    && cp "$platlib"/solweig/rustalgos*.so pysrc/solweig/
ENV PYTHONPATH=/app/pysrc
COPY demos/data/athens/DSM.tif demos/data/athens/DEM.tif ./demos/data/athens/
COPY service/__init__.py service/main.py service/roads.py service/example.json service/roads-example.json ./service/
RUN python -c "from service.main import app; from solweig import points, rustalgos; \
    assert all(m.__file__.startswith('/app/pysrc/') for m in (points, rustalgos))"

FROM base AS test
COPY service/requirements*.txt service/test_api.py ./service/
RUN pip install --no-cache-dir -r service/requirements-test.txt
USER solweig
RUN python -m pytest service/test_api.py -q --no-header -p no:cacheprovider

FROM base AS api
USER solweig
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
  CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health',timeout=4).close()"]
CMD ["python", "-m", "uvicorn", "service.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
