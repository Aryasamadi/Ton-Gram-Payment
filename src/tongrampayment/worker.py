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
from typing import Any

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
        self._idle_scan_offset = 0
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
        self.engine.webhooks = self.webhooks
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
                 self._loop(self.vip_once, 600, "vip_subscriptions"),
                 self._loop(self.heartbeat, 15, "heartbeat"),
                 self._loop(self.reload_providers, 10, "providers"),
                 self._loop(self.retention_once, 3600, "retention"),
                 self._loop(self.daily_once, 600, "daily_summary"),
                 self._loop(self.broadcast_once, 2, "broadcast")]
        tasks = [asyncio.create_task(x) for x in loops]
        await self._stop.wait()
        # C-08: let in-flight DB/blockchain iterations finish cleanly before force-cancelling stragglers.
        _, pending = await asyncio.wait(tasks, timeout=15.0)
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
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
        jobs = await self.store.claim_jobs(now, 20, lease=120)
        if not jobs:
            return
        sem = asyncio.Semaphore(5)

        async def _run_one(job: Any) -> None:
            async with sem:
                try:
                    res = await engine.run_job(job)
                except Exception as exc:  # noqa: BLE001 - keep the job, retry later
                    log.exception("job %s crashed", job.id)
                    await self.store.finish_job(job.id, False, f"crash: {exc}"[:500], time.time() + 60)
                    return
                if res.done:
                    await self.store.finish_job(job.id, True, res.note[:500] or None, None)
                else:
                    # Jobs never die silently: after many attempts they keep retrying slowly and are shown in the panel.
                    delay = res.retry_in or 30
                    if job.attempts > 200:
                        delay = max(delay, 900)
                    await self.store.finish_job(job.id, False, res.note[:500], time.time() + delay)

        await asyncio.gather(*(_run_one(j) for j in jobs))

    async def scan_once(self) -> None:
        engine = self._engine()
        now = time.time()
        accounts = await self.store.list_scan_accounts()
        hot = [a for a, has_open in accounts if has_open]
        idle = [a for a, has_open in accounts if not has_open]

        # C-04: always scan active-order (hot) accounts first with bounded concurrency;
        # scan idle active-link accounts in round-robin chunks so hot orders are never starved.
        targets: list[str] = list(hot)
        full_interval = max(60.0, self.s.scan_interval_seconds * 10)
        full = (now - self._last_full_scan > full_interval)
        if full and idle:
            chunk_size = 25
            start = self._idle_scan_offset % len(idle)
            chunk = idle[start:start + chunk_size]
            if len(chunk) < chunk_size and len(idle) > len(chunk):
                chunk += idle[:min(start, chunk_size - len(chunk))]
            self._idle_scan_offset = (start + len(chunk)) % len(idle)
            targets.extend(chunk)
        if full:
            self._last_full_scan = now
        if not targets:
            return

        sem = asyncio.Semaphore(4)

        async def _scan_one(acct: str) -> None:
            async with sem:
                try:
                    await engine.scan_account(acct)
                except Exception:  # noqa: BLE001 - isolate one failing address from the rest of the tick
                    log.exception("scan_account failed for %s", acct)

        await asyncio.gather(*(_scan_one(a) for a in targets))

    async def sweep_once(self) -> None:
        engine = self._engine()
        await engine.sweep_expired()

    async def vip_once(self) -> int:
        """Send 3-day renewal reminders and remove expired timed VIP subscribers (ban+unban so they can rejoin)."""
        from .bot import texts as T
        from .bot.keyboards import btn, kb
        from .i18n import set_lang, tr
        from .telegram.client import TelegramError

        now = time.time()
        handled = 0
        for m in await self.store.due_vip_reminders(now, lead_seconds=3 * 86400, limit=50):
            u = await self.store.get_user(m.user_id)
            lk = await self.store.get_link(m.link_id)
            set_lang(u.language if u else None)
            title = (lk.vip_chat_title if lk and lk.vip_chat_title else "VIP")
            days_left = max(1, int((m.expires_at - now + 43200) // 86400))
            rows = []
            if lk and lk.status == "active" and self.s.bot_username:
                rows.append([btn(tr("🔄 تمدید اشتراک"), url=f"https://t.me/{self.s.bot_username}?start={lk.code}")])
            try:
                await self.api.send_message(
                    m.user_id,
                    tr("⏳ <b>یادآوری اشتراک VIP</b>\n\nاشتراک شما در <b>{p0}</b> حدود <b>{p1} روز</b> دیگر منقضی می‌شود.",
                       p0=T.e(title), p1=days_left),
                    reply_markup=kb(*rows) if rows else None)
            except TelegramError as exc:
                log.info("VIP reminder to %s skipped: %s", m.user_id, exc.description)
            await self.store.mark_vip_reminded(m.id)
            handled += 1

        for m in await self.store.due_vip_removals(now, limit=50):
            u = await self.store.get_user(m.user_id)
            lk = await self.store.get_link(m.link_id)
            set_lang(u.language if u else None)
            title = (lk.vip_chat_title if lk and lk.vip_chat_title else "VIP")
            removed = False
            try:
                await self.api.ban_chat_member(m.chat_id, m.user_id)
                await self.api.unban_chat_member(m.chat_id, m.user_id, only_if_banned=True)
                removed = True
            except TelegramError as exc:
                desc = (exc.description or "").lower()
                # Permanent errors (already left, chat deleted, creator/admin, bad request) should not retry forever;
                # transient errors (429, 5xx, network timeout) must NOT mark removed so the next tick retries.
                permanent = exc.code in (400, 403) and (
                    "not found" in desc or "not a member" in desc or "user_not_participant" in desc
                    or "chat_admin_required" in desc or "kicked" in desc or "administrator" in desc
                    or "creator" in desc or "owner" in desc
                )
                log.warning("VIP removal failed for user %s in chat %s (permanent=%s): %s",
                            m.user_id, m.chat_id, permanent, exc.description)
                if not permanent:
                    continue
                removed = True
            if not removed:
                continue
            await self.store.mark_vip_removed(m.id)
            rows = []
            if lk and lk.status == "active" and self.s.bot_username:
                rows.append([btn(tr("🔄 تمدید و ورود مجدد"), url=f"https://t.me/{self.s.bot_username}?start={lk.code}")])
            try:
                await self.api.send_message(
                    m.user_id,
                    tr("⌛ <b>پایان اشتراک VIP</b>\n\nمدت اشتراک شما در <b>{p0}</b> به پایان رسید. "
                       "در هر زمان می‌توانید با تمدید، دوباره وارد شوید.", p0=T.e(title)),
                    reply_markup=kb(*rows) if rows else None)
            except TelegramError:
                pass
            handled += 1
        return handled
