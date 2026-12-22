ARG PYTHON_IMAGE=python:3.12-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:latest

FROM ${UV_IMAGE} AS uv_bin
FROM ${PYTHON_IMAGE}

ARG UV_INDEX_URL=
ARG RELEASE_SHA=dev

LABEL org.opencontainers.image.revision="${RELEASE_SHA}"

COPY --from=uv_bin /uv /usr/local/bin/uv

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BOTC_RELEASE_SHA=${RELEASE_SHA}

COPY pyproject.toml uv.lock README.md ./
RUN if [ -n "$UV_INDEX_URL" ]; then \
      uv sync --frozen --no-dev --no-install-project --default-index "$UV_INDEX_URL"; \
    else \
      uv sync --frozen --no-dev --no-install-project; \
    fi

COPY src ./src
COPY static ./static
COPY data/scripts ./data/scripts
COPY data/catalog ./data/catalog
COPY data/wiki ./data/wiki

RUN if [ -n "$UV_INDEX_URL" ]; then \
      uv sync --frozen --no-dev --default-index "$UV_INDEX_URL"; \
    else \
      uv sync --frozen --no-dev; \
    fi

VOLUME /app/data/runtime

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" || exit 1

CMD ["uv", "run", "--no-dev", "uvicorn", "botc_helper.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
