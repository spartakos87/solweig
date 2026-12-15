FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SOLWEIG_NO_GPU=1
WORKDIR /app

# Keep the release ABI in sync with this checkout. Only reuse the wheel's
# compiled extension; import the Python package (including points) from the fork.
COPY pyproject.toml service/requirements.txt ./
RUN version="$(python -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')" \
    && pip install --no-cache-dir --only-binary=:all: "solweig==${version}" -r requirements.txt \
    && useradd --uid 10001 --create-home solweig \
    && mkdir -p /cache /data && chown solweig:solweig /cache
COPY pysrc/solweig/ ./pysrc/solweig/
RUN cp "$(python -c 'import solweig.rustalgos as r; print(r.__file__)')" pysrc/solweig/
ENV PYTHONPATH=/app/pysrc
COPY demos/data/athens/DSM.tif demos/data/athens/DEM.tif ./demos/data/athens/
COPY service/__init__.py service/main.py service/roads.py service/example.json service/roads-example.json ./service/
RUN python -c "from service.main import app; from solweig import points; assert points.__file__.startswith('/app/pysrc/')"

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
