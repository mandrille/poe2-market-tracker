FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ backend/
COPY frontend/ frontend/

# SQLite lives in an ephemeral, always-writable path. The DB is just a cache of
# polled market data — it refills itself on startup, so losing it on redeploy is
# fine. (Render's free tier has no persistent disk.)
ENV POE2_DB_PATH=/tmp/poe2_market.db

# Hosts like Render inject the port to listen on via $PORT. Fall back to 8000
# for plain local `docker run`. Shell form so the variable expands.
EXPOSE 8000
CMD uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}
