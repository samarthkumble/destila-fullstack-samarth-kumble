# Build context is the repo root (see docker-compose.yml).
FROM node:22-slim AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/tests ./tests
COPY --from=frontend /fe/dist /frontend/dist
ENV FRONTEND_DIST=/frontend/dist
# Load the CSVs into Postgres, then serve the API and the screens on port 8000.
CMD ["sh", "-c", "python -m app.load && uvicorn app.api:app --host 0.0.0.0 --port 8000"]
