FROM node:22-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/src ./src
RUN mkdir -p ../app/static && npm run build

FROM python:3.12-slim
WORKDIR /srv/realstate
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m realstate
COPY app ./app
COPY --from=frontend /build/app/static/app.js /build/app/static/app.js.LEGAL.txt ./app/static/
USER realstate
ENV PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
