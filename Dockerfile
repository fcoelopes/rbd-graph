FROM python:3.11-slim

WORKDIR /app

RUN pip install uv --no-cache-dir --break-system-packages || pip install uv --no-cache-dir --user

COPY pyproject.toml .
COPY src/ src/

RUN uv pip install --system -e .

EXPOSE 8000
CMD ["uvicorn", "rbd.main:app", "--host", "0.0.0.0", "--port", "8000"]
