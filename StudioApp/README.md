# Video Studio application service

`server.py` hosts the FastAPI API and built React UI. `worker.py` runs either as the Docker Linux worker or the native Windows worker. Runtime projects and SQLite/key data are supplied through `STUDIO_PROJECTS`/`STUDIO_PROJECTS_ROOT` and `STUDIO_DB`/`STUDIO_DATA_ROOT`; they must not be stored in this source directory.

From this directory, install Python requirements, then build the frontend with `npm ci`, `npm run typecheck`, and `npm run build`. The repository-level Dockerfile performs the production build. See the root README and v0.6.8 documentation for supported workflows and deployment.
