# Load Testing, Scaling & Capacity Benchmarking

This guide explains how to measure high-concurrency bursts (**100 -> 800 -> 1,000 -> 2,000** concurrent connections), post-burst recovery latency, `/health` readiness, and multi-worker scaling for **Ton Gram Payment**.

## 1. High-Concurrency Burst Benchmark (Built-In, Zero Extra Tools)

Uses `aiohttp` (`auto_decompress=False`) so client-side gzip decompression does not distort server timings, and probes `/health` plus immediate post-burst recovery latency:

```bash
ulimit -n 4096
PYTHONPATH=src .venv/bin/python scripts/loadtest/bench_local.py \
  --levels 100,800,1000,2000 --path "/app?lang=en"
```

Target a live staging/production server:

```bash
ulimit -n 4096
PYTHONPATH=src .venv/bin/python scripts/loadtest/bench_local.py \
  --url https://pay.example.com --levels 100,800,1000,2000 --path "/app?lang=en"
```

## 2. Production-Grade Load Test with k6

Install [k6](https://k6.io/docs/get-started/installation/) and run against your staging/production server:

```bash
BASE_URL="https://pay.example.com" \
LINK_CODE="your_link_code" \
ORDER_CODE="your_tracking_code" \
k6 run scripts/loadtest/k6_gateway.js
```

## 3. Scaling the Web Tier Horizontally (Low Resource Footprint)

By default, `bot` serves both `/telegram/webhook` and the Web Gateway / Mini App (zero extra containers).
When you want dedicated multi-core web capacity for **1,000–2,000+ concurrent web bursts** while keeping Telegram webhooks completely isolated on `bot`:

1. Set in `.env`:
   ```env
   WEB_UPSTREAM=web:8080
   WEB_WORKERS=2
   WEB_DB_POOL_MAX=10
   WEB_MAX_INFLIGHT=200
   ```
2. Start with the `scale` profile:
   ```bash
   docker compose --profile https --profile scale up -d --scale web=2
   ```
3. Caddy automatically routes `/telegram/webhook` exclusively to `bot:8080` and load-balances `/`, `/health`, `/app`, `/p/*`, `/o/*`, `/api/*`, and `/static/*` across all `web` replicas using `lb_policy least_conn` + `/health` health checks.

## 4. Health & Database Monitoring

- **Public/Load-Balancer Readiness (`GET /health`):** Returns `200 OK` (or `503` if PostgreSQL is unreachable) with a 2-second single-flight cached DB ping, live `in_flight` / `max_inflight`, and `db_pool` stats (`size`, `free`, `min`, `max`).
- **Internal Prometheus Metrics (`127.0.0.1:8081/metrics`):** Exposes `tongrampayment_db_pool_size`, `tongrampayment_db_pool_free`, `tongrampayment_db_pool_max`, payment counts, and queue depths.
- **PostgreSQL 16 Connections:**
  ```sql
  SELECT state, count(*) FROM pg_stat_activity GROUP BY state;
  ```
  Ensure `bot (DB_POOL_MAX) + worker (DB_POOL_MAX) + web_processes * WEB_DB_POOL_MAX < max_connections (80)`.
