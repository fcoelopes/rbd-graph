FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    libcairo2-dev \
    pkg-config \
    gcc \
    && rm -rf /var/lib/apt/lists/*

RUN pip install uv --no-cache-dir

COPY pyproject.toml .
COPY src/ src/

RUN uv pip install --system -e .

EXPOSE 8000
CMD ["uvicorn", "rbd.main:app", "--host", "0.0.0.0", "--port", "8000"]
