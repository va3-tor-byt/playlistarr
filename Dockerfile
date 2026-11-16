FROM python:3.12-slim

ARG VERSION=dev
ENV PLAYLISTARR_VERSION=${VERSION} \
    DATA_DIR=/config \
    PORT=8585 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
COPY playlistarr ./playlistarr

LABEL org.opencontainers.image.title="Playlistarr" \
      org.opencontainers.image.description="Rule-based Plex playlists and collections with a web UI" \
      org.opencontainers.image.source="https://github.com/va3-tor-byt/playlistarr" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.licenses="MIT"

VOLUME /config
EXPOSE 8585
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8585\")}/site.webmanifest',timeout=4)" || exit 1

# One worker so the scheduler runs once; threads serve the UI.
CMD ["sh", "-c", "exec gunicorn -w 1 --threads 8 -t 300 -b 0.0.0.0:${PORT} playlistarr.app:app"]
