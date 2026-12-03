# Stage 1: build the frontend (app + pitch_kz.html, the main presentation, + old pitch.html + vendor/ from public/)
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build


# Stage 2: runtime — FastAPI backend serving the built app, plus External Antifraud B for the
# black-box demo. Everything is inside the image: the container needs no internet at run time.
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
# A Windows checkout may have CRLF line endings; bash needs LF.
RUN sed -i 's/\r$//' /app/start.sh && chmod +x /app/start.sh

# The app listens on $PORT: set by Render; START_DOCKER.bat sets 5173; 8000 when unset.
# 8010 (External Antifraud B) stays inside the container.
EXPOSE 8000

# START_DOCKER.bat waits for "healthy" before opening the browser.
HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=12 \
  CMD python -c "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT', '8000'), timeout=2).status == 200 else 1)"

CMD ["/app/start.sh"]
