FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock .
RUN python -m pip install --no-cache-dir --require-hashes -r requirements.lock
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install --no-cache-dir --no-deps --no-build-isolation . \
    && mkdir /data && chown 10001:10001 /data
COPY knowledge ./knowledge
USER 10001:10001
ENV WORKER_DATABASE_PATH=/data/incidents.sqlite3 WORKER_VECTOR_STORE_PATH=/data/knowledge-index
CMD ["python", "-m", "uvicorn", "agentic_worker.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
