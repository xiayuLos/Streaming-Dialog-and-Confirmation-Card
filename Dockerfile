# syntax=docker/dockerfile:1

# --- stage 1: build the frontend -------------------------------------------
FROM node:22-slim AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- stage 2: python runtime serving API + static frontend -----------------
FROM python:3.12-slim AS runtime
WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./
COPY --from=frontend /fe/dist ./static

ENV STATIC_DIR=/app/static
ENV PYTHONUNBUFFERED=1
EXPOSE 8000

# Single worker: sessions and their event logs live in process memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
