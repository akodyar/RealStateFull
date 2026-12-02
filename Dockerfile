FROM python:3.12-slim
WORKDIR /srv/realstate
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m realstate
COPY app ./app
RUN mkdir -p /srv/realstate/data && chown -R realstate:realstate /srv/realstate/data
USER realstate
ENV DB_PATH=/srv/realstate/data/realstate.db PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
