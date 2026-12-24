#!/usr/bin/env python3
"""High-concurrency async load benchmark for Ton Gram Payment.

Uses ``aiohttp.ClientSession`` (auto_decompress=False, fresh connections) so client-side
decompression does not distort server latency, and measures 100 / 800 / 1000 / 2000
concurrent bursts plus immediate post-burst recovery latency and ``/health``.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import time
from collections import Counter
from typing import Any

import aiohttp


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 1)


async def _run_burst(
    session: aiohttp.ClientSession,
    base_url: str,
    path: str,
    concurrency: int,
) -> dict[str, Any]:
    lats: list[float] = []
    statuses: Counter[int] = Counter()
    errors: Counter[str] = Counter()
    t0 = time.perf_counter()

    async def _one(idx: int) -> None:
        rt0 = time.perf_counter()
        try:
            async with session.get(
                f"{base_url}{path}",
                headers={"Accept-Encoding": "gzip", "X-Forwarded-For": f"10.10.{idx // 250}.{idx % 250}"},
            ) as resp:
                await resp.read()
                statuses[resp.status] += 1
                lats.append((time.perf_counter() - rt0) * 1000.0)
        except Exception as exc:  # noqa: BLE001
            errors[type(exc).__name__] += 1

    await asyncio.gather(*(_one(i) for i in range(concurrency)))
    elapsed = max(0.001, time.perf_counter() - t0)

    # Immediate post-burst recovery probe
    p0 = time.perf_counter()
    try:
        async with session.get(
            f"{base_url}{path}",
            headers={"Accept-Encoding": "gzip", "X-Forwarded-For": "10.99.0.1"},
        ) as pr:
            await pr.read()
            rec_ms = round((time.perf_counter() - p0) * 1000.0, 1)
            rec_status: int | str = pr.status
    except Exception as exc:  # noqa: BLE001
        rec_ms = -1.0
        rec_status = type(exc).__name__

    lats.sort()
    return {
        "concurrency": concurrency,
        "elapsed_s": round(elapsed, 2),
        "rps": round(concurrency / elapsed, 1),
        "p50_ms": _percentile(lats, 50),
        "p95_ms": _percentile(lats, 95),
        "p99_ms": _percentile(lats, 99),
        "max_ms": _percentile(lats, 100),
        "statuses": dict(statuses),
        "errors": dict(errors),
        "post_burst_recovery_ms": rec_ms,
        "post_burst_status": rec_status,
    }


async def _run_suite(base_url: str, path: str, levels: list[int], timeout_s: float) -> None:
    conn = aiohttp.TCPConnector(limit=0, force_close=True)
    timeout = aiohttp.ClientTimeout(total=timeout_s)
    async with aiohttp.ClientSession(connector=conn, auto_decompress=False, timeout=timeout) as session:
        async with session.get(f"{base_url}/health") as rh:
            body = await rh.text()
            print(f"/health -> {rh.status} {body[:160]}")
        for conc in levels:
            res = await _run_burst(session, base_url, path, conc)
            print(
                f"conc={res['concurrency']:>4} | elapsed={res['elapsed_s']:>5.2f}s | rps={res['rps']:>7.1f} | "
                f"p50={res['p50_ms']:>6.1f}ms | p95={res['p95_ms']:>6.1f}ms | p99={res['p99_ms']:>6.1f}ms | "
                f"statuses={res['statuses']} | errs={res['errors']} | "
                f"recovery={res['post_burst_recovery_ms']}ms({res['post_burst_status']})"
            )
            await asyncio.sleep(0.3)


async def _run_local(path: str, levels: list[int], timeout_s: float) -> None:
    from aiohttp import web

    from tongrampayment.config import Settings
    from tongrampayment.payments.engine import PaymentEngine
    from tongrampayment.security.crypto import SecretBox
    from tongrampayment.store.memory import MemoryStore
    from tongrampayment.web_gateway import attach_web_gateway
    from tongrampayment.webhook import gzip_middleware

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

    app = web.Application(middlewares=[gzip_middleware])
    attach_web_gateway(app, store=store, engine=engine, settings=settings, box=box)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0, backlog=settings.listen_backlog)
    await site.start()
    try:
        sock = site._server.sockets[0]  # type: ignore[union-attr]
        port = sock.getsockname()[1]
        await _run_suite(f"http://127.0.0.1:{port}", path, levels, timeout_s)
    finally:
        await runner.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ton Gram Payment high-concurrency HTTP benchmark")
    parser.add_argument("--url", default="", help="Target base URL (omit to run local in-process server)")
    parser.add_argument("--path", default="/app?lang=en", help="Path to benchmark (default: /app?lang=en)")
    parser.add_argument("--levels", default="100,800,1000,2000", help="Comma-separated concurrency bursts")
    parser.add_argument("--timeout", type=float, default=10.0, help="Per-request timeout seconds (default: 10)")
    args = parser.parse_args()
    levels = [int(x.strip()) for x in args.levels.split(",") if x.strip()]

    if args.url:
        asyncio.run(_run_suite(args.url.rstrip("/"), args.path, levels, args.timeout))
    else:
        asyncio.run(_run_local(args.path, levels, args.timeout))


if __name__ == "__main__":
    main()
