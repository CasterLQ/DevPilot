FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PATH=/app/.venv/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libstdc++6 libgomp1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.12.15 && useradd --uid 1000 --create-home devpilot
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --locked --no-dev
COPY deploy/docker /opt/deploy
COPY backend/data/workspace/repo.json /opt/seed/repo.json
RUN mkdir -p /data /cache /volumes/app /volumes/web /volumes/cache && chown -R devpilot:devpilot /data /cache /volumes
USER devpilot
EXPOSE 7777
ENTRYPOINT ["python", "/opt/deploy/backend_entrypoint.py"]
CMD ["uvicorn", "devpilot.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "7777"]
