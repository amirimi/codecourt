FROM node:22-bookworm-slim AS frontend

WORKDIR /frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build \
    && npx sentry-cli sourcemaps inject dist/assets \
    && mkdir /sourcemaps \
    && cp -r dist/assets/. /sourcemaps/ \
    && find dist -name '*.map' -delete


FROM scratch AS sourcemaps

COPY --from=frontend /sourcemaps /


FROM python:3.12.16-slim

ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /workspace

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --system --uid 10001 --no-create-home codecourt \
    && install --directory --owner=codecourt /grafana

COPY . .
COPY --from=frontend /frontend/dist /workspace/frontend/dist

USER codecourt

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
