FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libcairo2-dev \
    pkg-config \
    gcc \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install uv --no-cache-dir

COPY pyproject.toml .
COPY src/ src/

RUN uv pip install --system -e .

RUN addgroup --system app && adduser --system --ingroup app app

USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl --fail --silent http://localhost:8000/health >/dev/null || exit 1
CMD ["uvicorn", "rbd.main:app", "--host", "0.0.0.0", "--port", "8000"]
