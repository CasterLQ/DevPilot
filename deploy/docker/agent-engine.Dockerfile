FROM python@sha256:b685a4fa58bb19d1814d78a1ec0f0208f351452724f78b20212c984d6e124a34
WORKDIR /app
COPY devpilot-agent-engine/dist/wheels/ /wheels/
RUN pip install --no-cache-dir --no-index --find-links=/wheels --require-hashes -r /wheels/requirements.txt \
    && pip install --no-cache-dir --no-index --find-links=/wheels --no-deps devpilot-agent-engine==0.1.0 \
    && rm -rf /wheels
USER 10001:10001
ENTRYPOINT ["python", "-m", "uvicorn", "devpilot_engine.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
