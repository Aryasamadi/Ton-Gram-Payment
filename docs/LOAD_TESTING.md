# Load Testing & Capacity Benchmarking

This guide explains how to measure throughput (RPS), latency percentiles (`p50`, `p95`, `p99`), and rate-limit behavior for **Ton Gram Payment** both locally and against a staging/production VPS.

## 1. Quick Local Benchmark (No Extra Tools Required)

Uses `httpx` + `asyncio` (already installed in `.venv`) against an ephemeral local `aiohttp` instance:

```bash
PYTHONPATH=src .venv/bin/python scripts/loadtest/bench_local.py --concurrency 40 --requests 400
```

You can also target a running staging server:

```bash
PYTHONPATH=src .venv/bin/python scripts/loadtest/bench_local.py \
  --url https://pay.example.com --concurrency 50 --requests 500
```

## 2. Production-Grade Load Test with k6

Install [k6](https://k6.io/docs/get-started/installation/) and run against your staging/production server:

```bash
BASE_URL="https://pay.example.com" \
LINK_CODE="your_link_code" \
ORDER_CODE="your_tracking_code" \
k6 run scripts/loadtest/k6_gateway.js
```

Default stages ramp from **25 -> 100 -> 250** virtual users over 3 minutes with pass thresholds:
- `http_req_duration`: `p(95) < 350ms`, `p(99) < 800ms`
- `http_req_failed`: `< 2%`

> **Note:** Public endpoints enforce per-IP rate limiting (`429 Too Many Requests`). When benchmarking from a single IP, `429` responses confirm that the limiter is actively protecting upstream RPCs and PostgreSQL.

## 3. What to Monitor During a Load Test

1. **Application metrics (`/metrics`):**
   - Request latencies, active intents, webhook queue depth, and external RPC error counters.
2. **PostgreSQL 16:**
   ```sql
   SELECT state, count(*) FROM pg_stat_activity GROUP BY state;
   ```
   Verify that active connections stay comfortably below `max_connections` and no queries queue on locks.
3. **Container resources:**
   ```bash
   docker stats --no-stream
   ```
   Confirm CPU and RAM stay within the limits defined in `docker-compose.yml`.
