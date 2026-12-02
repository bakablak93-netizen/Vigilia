# Stage 1: Build Frontend (Vite + React)
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build


# Stage 2: Production Runtime (FastAPI + Static SPA)
FROM python:3.11-slim AS runtime

# VIGILIA_DISABLED_ENGINES: the mock ML engine (port 8020) is not started in this image, so it is not
# offered at all. External Antifraud B (port 8010) runs next to the app, see docker/start.sh.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    VIGILIA_DISABLED_ENGINES=mock_bank_ml

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/ /app/backend/
COPY external_antifraud_b/ /app/external_antifraud_b/
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist
COPY docker/start.sh /app/start.sh
RUN chmod +x /app/start.sh

# The app listens on $PORT (set by Render); 8000 when unset. 8010 stays inside the container.
EXPOSE 8000

CMD ["/app/start.sh"]
