# Build from the repository root: docker build -f docker/Dockerfile -t autopromptix .

FROM node:24-slim AS dashboard
WORKDIR /src/dashboard/frontend
COPY dashboard/frontend/package.json dashboard/frontend/package-lock.json ./
RUN npm ci
COPY dashboard/frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /src
COPY LICENSE MANIFEST.in README.md setup.py ./
COPY autopromptix/ autopromptix/
COPY --from=dashboard /src/autopromptix/static/ autopromptix/static/
RUN pip install --no-cache-dir ".[ai,server]" \
    && useradd --create-home autopromptix \
    && install -d -o autopromptix /data

USER autopromptix
# The database, the test pools and your own modules live here.
WORKDIR /data
VOLUME /data
# Inside the container only. Which addresses can reach it is decided by -p.
ENV PYTHONUNBUFFERED=1 AUTOPROMPTIX_HOST=0.0.0.0
EXPOSE 8000 8001
HEALTHCHECK --start-period=20s CMD ["python", "-c", \
    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=5)"]

ENTRYPOINT ["autopromptix"]
CMD ["serve"]
