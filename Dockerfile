FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY StudioApp/frontend/ ./
RUN npm ci && npm run typecheck && npm run build
FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /studio
COPY StudioApp/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY StudioApp/ /studio/StudioApp/
COPY render_v21.py /studio/
COPY --from=frontend /build/dist /studio/StudioApp/frontend/dist
ENV PYTHONUNBUFFERED=1 STUDIO_DB=/data/studio.sqlite3
WORKDIR /studio/StudioApp
CMD ["uvicorn","server:app","--host","0.0.0.0","--port","8765"]
