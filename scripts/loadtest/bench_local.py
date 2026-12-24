#!/usr/bin/env python3
"""Zero-extra-dependency async load benchmark for Ton Gram Payment.

Runs either against a live URL (--url https://pay.example.com) or against an
ephemeral local aiohttp server backed by MemoryStore (--local, default) so you
can measure real HTTP/routing/template throughput and latency right in CI or on
a VPS.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import time
from collections import Counter
from typing import Any

import httpx


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return sorted_vals[idx]


async def _run_benchmark(
    base_url: str,
    paths: list[str],
    *,
    concurrency: int,
    requests_total: int,
) -> dict[str, Any]:
    latencies_ms: list[float] = []
    statuses: Counter[int] = Counter()
    errors = 0
    queue: asyncio.Queue[str] = asyncio.Queue()
    for i in range(requests_total):
        queue.put_nowait(paths[i % len(paths)])

    limits = httpx.Limits(max_connections=concurrency + 10, max_keepalive_connections=concurrency)
    t0 = time.perf_counter()
    async with httpx.AsyncClient(base_url=base_url, limits=limits, timeout=10.0) as client:
        async def _worker() -> None:
            nonlocal errors
            while True:
                try:
                    path = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                req_t0 = time.perf_counter()
                try:
                    resp = await client.get(path)
                    statuses[resp.status_code] += 1
                except Exception:
                    errors += 1
                finally:
                    latencies_ms.append((time.perf_counter() - req_t0) * 1000.0)
                    queue.task_done()

        await asyncio.gather(*(_worker() for _ in range(concurrency)))

    elapsed = max(0.001, time.perf_counter() - t0)
    latencies_ms.sort()
    return {
        "requests": requests_total,
        "concurrency": concurrency,
        "elapsed_s": round(elapsed, 3),
        "rps": round(requests_total / elapsed, 1),
        "p50_ms": round(_percentile(latencies_ms, 50), 2),
        "p95_ms": round(_percentile(latencies_ms, 95), 2),
        "p99_ms": round(_percentile(latencies_ms, 99), 2),
        "max_ms": round(latencies_ms[-1] if latencies_ms else 0.0, 2),
        "statuses": dict(statuses),
        "errors": errors,
    }


async def _run_local(concurrency: int, requests_total: int) -> dict[str, Any]:
    from aiohttp import web

    from tongrampayment.config import Settings
    from tongrampayment.miniapp import attach_miniapp
    from tongrampayment.payments.engine import PaymentEngine
    from tongrampayment.security.crypto import SecretBox
    from tongrampayment.store.memory import MemoryStore
    from tongrampayment.web_gateway import attach_web_gateway, generate_api_key

    settings = Settings(
        bot_token="123456:ABCDEF_LOADTEST_TOKEN_01234567890123456789",  # noqa: S106
        bot_id=123456,
        database_url="postgresql://unused",
        master_key="MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
        master_key_id="v1",
        admin_ids=frozenset({1}),
        bot_username="tgp_loadtest_bot",
    )
    store = MemoryStore()
    engine = PaymentEngine(store=store, pool=None, settings=settings)  # type: ignore[arg-type]
    box = SecretBox(settings.master_key, settings.master_key_id)

    app = web.Application()
    app.router.add_get("/health", lambda _req: web.json_response({"ok": True}))
    attach_web_gateway(app, store=store, engine=engine, settings=settings, box=box)
    attach_miniapp(app, store=store, engine=engine, settings=settings, generate_api_key_fn=generate_api_key, box=box)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    try:
        sock = site._server.sockets[0]  # type: ignore[union-attr]
        port = sock.getsockname()[1]
        base_url = f"http://127.0.0.1:{port}"
        paths = ["/health", "/app?lang=en", "/app?lang=fa", "/checkout.js"]
        return await _run_benchmark(base_url, paths, concurrency=concurrency, requests_total=requests_total)
    finally:
        await runner.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ton Gram Payment async HTTP load benchmark")
    parser.add_argument("--url", default="", help="Target base URL (omit to run local in-process server)")
    parser.add_argument("--concurrency", type=int, default=40, help="Concurrent workers (default: 40)")
    parser.add_argument("--requests", type=int, default=400, help="Total requests (default: 400)")
    args = parser.parse_args()

    if args.url:
        paths = ["/health", "/app?lang=en", "/checkout.js"]
        result = asyncio.run(
            _run_benchmark(
                args.url.rstrip("/"),
                paths,
                concurrency=args.concurrency,
                requests_total=args.requests,
            )
        )
    else:
        result = asyncio.run(_run_local(args.concurrency, args.requests))

    print("=== Ton Gram Payment Load Benchmark ===")
    for k, v in result.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
