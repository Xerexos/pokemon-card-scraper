FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STATE_FILE=/data/state/state.db
WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd --create-home --uid 1000 bot && mkdir -p /data/state && chown -R bot /data

USER bot
WORKDIR /data
# Mount config.yaml at /data/config.yaml and a volume at /data/state (state.db lives there)
ENTRYPOINT ["pokemon-card-scraper"]
EXPOSE 8080
CMD ["watch", "--config", "/data/config.yaml", "--web", "--port", "8080"]
