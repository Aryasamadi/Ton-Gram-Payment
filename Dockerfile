# syntax=docker/dockerfile:1.7
FROM python:3.15-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MIGRATIONS_DIR=/app/migrations
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client ca-certificates tini \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 tongrampayment && useradd --system --uid 10001 --gid tongrampayment --home /app tongrampayment
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY pyproject.toml README.md ./
COPY src ./src
COPY migrations ./migrations
RUN pip install --no-deps . && mkdir -p /backups && chown tongrampayment:tongrampayment /backups
USER tongrampayment
EXPOSE 8080 8081
ENTRYPOINT ["/usr/bin/tini", "--", "python", "-m", "tongrampayment"]
CMD ["bot"]
