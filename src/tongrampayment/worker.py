"""Monitor worker: verification jobs, account scanning, expiry, notifications and heartbeat.

Everything is persisted in PostgreSQL (jobs with leases, cursors, notifications), so a restart or crash
never loses an event: leased jobs become claimable again after the lease expires.
"""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import time

from .config import Settings
from .payments.engine import PaymentEngine
from .security.crypto import SecretBox
from .services.notifier import Notifier
from .services.broadcast import broadcast_once
from .services.daily import send_daily_summaries
from .services.prices import PriceService
from .services.webhooks import WebhookDispatcher
from .store.base import Store
from .telegram.client import BotApi
from .ton.providers.base import ProviderPool
from .ton.providers.registry import bootstrap_from_env, build_pool
from .tron.trongrid import make_tron, make_tron_from_store

log = logging.getLogger(__name__)


class Worker:
    def __init__(self, store: Store, settings: Settings, api: BotApi, box: SecretBox) -> None:
        self.store = store
        self.s = settings
        self.api = api
        self.box = box
        self.pool: ProviderPool | None = None
        self.engine: PaymentEngine | None = None
        self.prices = PriceService()
        self.webhooks = WebhookDispatcher(store, box)
        self.notifier = Notifier(api, store, settings, prices=self.prices, webhooks=self.webhooks)
        self.worker_id = f"{socket.gethostname()}:{os.getpid()}"
        self._providers_version: object = None
        self._stop = asyncio.Event()
        self._last_full_scan = 0.0
        self.tron = make_tron(settings)  # TronGrid client (None when no TRON asset is enabled)

    async def reload_providers(self) -> None:
        version = await self.store.get_setting("providers_version")
        if self.pool is not None and version == self._providers_version:
            return
        old = self.pool
        self.pool = await build_pool(self.store, self.box)
        # v1.3.2: the TronGrid key can be changed from the admin panel; rebuild the client with the pool.
        old_tron, self.tron = self.tron, await make_tron_from_store(self.s, self.store, self.box)
        if old_tron is not None:
            await old_tron.aclose()
        self.engine = PaymentEngine(self.store, self.pool, self.s, tron=self.tron)
        self._providers_version = version
        if old:
            await old.aclose()
        log.info("provider pool loaded: %s", [h.name for h in self.pool.handles])

    def _engine(self) -> PaymentEngine:
        if self.engine is None:  # explicit check instead of assert (python -O safe)
            raise RuntimeError("worker engine not initialised; providers not loaded")
        return self.engine

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        await bootstrap_from_env(self.store, self.box, self.s)
        await self.reload_providers()
        loops = [self._loop(self.jobs_once, self.s.worker_poll_seconds, "jobs"),
                 self._loop(self.scan_once, self.s.scan_interval_seconds, "scan"),
                 self._loop(self.sweep_once, 30, "expiry"),
                 self._loop(self.notifier.run_once, 2, "notify"),
                 self._loop(self.webhooks.run_once, 3, "webhooks"),
                 self._loop(self.heartbeat, 15, "heartbeat"),
                 self._loop(self.reload_providers, 10, "providers"),
                 self._loop(self.retention_once, 3600, "retention"),
                 self._loop(self.daily_once, 600, "daily_summary"),
                 self._loop(self.broadcast_once, 2, "broadcast")]
        tasks = [asyncio.create_task(x) for x in loops]
        await self._stop.wait()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.pool:
            await self.pool.aclose()
        if self.tron is not None:
            await self.tron.aclose()
        await self.prices.aclose()
        await self.webhooks.aclose()

    async def _loop(self, fn, interval: float, name: str) -> None:  # type: ignore[no-untyped-def]
        while not self._stop.is_set():
            try:
                await fn()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("worker loop %s failed", name)
                await asyncio.sleep(min(30, interval * 3))
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=interval)
            except TimeoutError:
                pass

    async def retention_once(self) -> None:
        """Once a day: purge operational noise (never financial records). Safe with several workers: the
        database function runs under a transaction-level advisory lock taken by the store."""
        last = await self.store.get_setting("retention_last_run")
        now = time.time()
        if isinstance(last, int | float) and now - float(last) < 86400:
            return
        await self.store.purge_operational(self.s.retention_days)
        await self.store.set_setting("retention_last_run", now)
        log.info("retention purge done (keep %s days)", self.s.retention_days)

    async def daily_once(self) -> None:
        """v1.7.0: the daily income summary of the previous UTC day (only users who received money)."""
        await send_daily_summaries(self.store, self.api)

    async def broadcast_once(self) -> None:
        """v1.7.0: one batch of a queued admin broadcast."""
        await broadcast_once(self.store, self.api)

    async def heartbeat(self) -> None:
        await self.store.set_setting("worker_heartbeat", time.time())

    async def jobs_once(self) -> None:
        engine = self._engine()
        now = time.time()
        for job in await self.store.claim_jobs(now, 20, lease=120):
            try:
                res = await engine.run_job(job)
            except Exception as exc:  # noqa: BLE001 - keep the job, retry later
                log.exception("job %s crashed", job.id)
                await self.store.finish_job(job.id, False, f"crash: {exc}"[:500], time.time() + 60)
                continue
            if res.done:
                await self.store.finish_job(job.id, True, res.note[:500] or None, None)
            else:
                # Jobs never die silently: after many attempts they keep retrying slowly and are shown in the panel.
                delay = res.retry_in or 30
                if job.attempts > 200:
                    delay = max(delay, 900)
                await self.store.finish_job(job.id, False, res.note[:500], time.time() + delay)

    async def scan_once(self) -> None:
        engine = self._engine()
        now = time.time()
        full = now - self._last_full_scan > self.s.scan_interval_seconds * 5
        for account, has_open in await self.store.list_scan_accounts():
            if has_open or full:
                await engine.scan_account(account)
        if full:
            self._last_full_scan = now

    async def sweep_once(self) -> None:
        engine = self._engine()
        await engine.sweep_expired()
