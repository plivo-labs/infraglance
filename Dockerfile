# syntax=docker/dockerfile:1
# One image: the built UI and the API (which also runs the collector), as a non-root user.

FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS py
COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
WORKDIR /src
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
RUN useradd -u 10001 -U -d /data -s /usr/sbin/nologin infraglance && mkdir -p /data && chown 10001:10001 /data
COPY --from=py /opt/venv /opt/venv
COPY --from=ui /ui/dist /app/ui
ENV PATH=/opt/venv/bin:$PATH INFRAGLANCE_DATA_DIR=/data INFRAGLANCE_UI_DIR=/app/ui PYTHONUNBUFFERED=1
USER 10001
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --start-period=20s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"]
CMD ["uvicorn", "infraglance.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080"]
