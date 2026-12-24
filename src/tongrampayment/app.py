"""Process wiring: bot (webhook or polling) and worker."""
from __future__ import annotations

import asyncio
import logging
import os
import resource
import signal
import subprocess
import sys
import time
from typing import Any

from aiohttp import web

from .bot.admin import AdminPanel
from .bot.handlers import BotHandlers
from .config import Settings
from .i18n import LANGS, N_, tr_in
from .logging_setup import setup_logging
from .payments.engine import PaymentEngine
from .security.crypto import SecretBox
from .services.syslog import DbLogHandler
from .services.wallet_verify import WalletVerifier
from .store.pg import PgStore
from .telegram.client import BotApi, TelegramError
from .tools.backup import create_backup
from .ton.providers.registry import bootstrap_from_env, build_pool
from .tron.trongrid import make_tron_from_store
from .version import VERSION
from .web_gateway import attach_web_gateway
from .webhook import gzip_middleware, make_webhook_app
from .services.balances import make_balance_service_from_store
from .services.prices import PriceService
from .services.stocks import StockService
from .services.webhooks import WebhookDispatcher
from .worker import Worker

log = logging.getLogger(__name__)
ALLOWED_UPDATES = ["message", "callback_query", "inline_query", "widget_query", "shared_widget_query", "my_chat_member"]
COMMANDS = [("start", N_("منوی اصلی")), ("wallets", N_("کیف پول‌های من")), ("links", N_("لینک‌های پرداخت")),
            ("payments", N_("تاریخچهٔ پرداخت‌ها")), ("rates", N_("نرخ لحظه‌ای ارزها")),
            ("lang", N_("تغییر زبان")), ("help", N_("راهنمای کامل")),
            ("man", N_("ارتباط با مدیریت")), ("cancel", N_("لغو عملیات جاری"))]


def _raise_nofile_limit(target: int = 65536) -> None:
    """Raise soft RLIMIT_NOFILE up to min(hard, target) so 1000-2000 burst sockets never hit EMFILE."""
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        cap = target if hard == resource.RLIM_INFINITY else min(hard, target)
        if cap > soft:
            resource.setrlimit(resource.RLIMIT_NOFILE, (cap, hard))
    except (OSError, ValueError):
        pass


async def _common(settings: Settings) -> tuple[PgStore, SecretBox, BotApi, DbLogHandler]:
    _raise_nofile_limit()
    setup_logging(settings.log_level, settings.log_json, settings.secrets())
    store = await PgStore.connect(
        settings.database_url,
        min_size=settings.db_pool_min,
        max_size=settings.db_pool_max,
    )
    box = SecretBox(settings.master_key, settings.master_key_id, settings.old_master_keys)
    api = BotApi(settings.bot_token)
    dbh = DbLogHandler()
    logging.getLogger().addHandler(dbh)
    return store, box, api, dbh


def _stop_event() -> asyncio.Event:
    ev = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, ev.set)
        except NotImplementedError:  # pragma: no cover
            pass
    return ev


async def configure_menu_button(api: BotApi, settings: Settings) -> bool:
    """Register the bottom-left Telegram Menu button pointing to /app when HTTPS public URL is configured.
    Non-fatal: logs a warning and returns False on Telegram API error so startup is never blocked."""
    base = (settings.webhook_public_url or "").strip().rstrip("/")
    if not base.startswith("https://"):
        return False
    try:
        await api.call(
            "setChatMenuButton",
            menu_button={"type": "web_app", "text": "TonGram", "web_app": {"url": f"{base}/app"}},
        )
        log.info("Telegram menu button configured: %s/app", base)
        return True
    except TelegramError as exc:
        log.warning("setChatMenuButton failed (continuing startup): %s", exc.description)
        return False


async def run_bot(settings: Settings) -> None:
    store, box, api, dbh = await _common(settings)
    drain = asyncio.create_task(dbh.drain_forever(store))
    me = await api.get_me()
    if settings.bot_username is None:
        settings = Settings(**{**vars(settings), "bot_username": me.get("username")})
    if int(me.get("id", 0)) != settings.bot_id:
        raise RuntimeError("BOT_TOKEN id does not match getMe")
    await bootstrap_from_env(store, box, settings)
    pool = await build_pool(store, box)
    tron = await make_tron_from_store(settings, store, box)
    engine = PaymentEngine(store, pool, settings, tron=tron)
    engine.prices = PriceService()  # v1.7.0: USD-priced links
    verifier = WalletVerifier(store, pool, settings, bot_username=settings.bot_username)

    async def backup_runner() -> str:
        if not settings.backup_passphrase:
            raise RuntimeError("BACKUP_PASSPHRASE is not configured")
        return await create_backup(settings.database_url, settings.backup_passphrase, settings.backup_dir)

    admin = AdminPanel(api, store, engine, settings, box, backup_runner=backup_runner)
    webhooks = WebhookDispatcher(store, box)
    engine.webhooks = webhooks
    handlers = BotHandlers(api, store, engine, verifier, settings, admin, box=box, webhooks=webhooks)
    handlers.balances = await make_balance_service_from_store(settings, store, box)
    for aid in settings.admin_ids:
        await store.audit(None, "admin.configured", "admin", str(aid))
    # Command names stay English in every language; only the descriptions are translated. The default
    # list (no language_code) is Persian; Telegram shows the list matching the user's app language.
    for code in (None, *LANGS):
        try:
            await api.call("setMyCommands", language_code=code,
                           commands=[{"command": c, "description": tr_in(code or "fa", d)} for c, d in COMMANDS])
        except TelegramError as exc:
            log.warning("setMyCommands(%s) failed: %s", code, exc.description)
    await configure_menu_button(api, settings)
    stop = _stop_event()
    started = time.time()
    health = web.Application()

    async def healthz(_: web.Request) -> web.Response:
        try:
            ms = await store.ping()
        except Exception as exc:  # noqa: BLE001
            return web.json_response({"ok": False, "db": str(exc)[:100]}, status=503)
        return web.json_response({"ok": True, "version": VERSION, "db_ms": round(ms, 1),
                                  "uptime": int(time.time() - started)})

    async def metrics(_: web.Request) -> web.Response:
        lines = [
            f"tongrampayment_uptime_seconds {int(time.time() - started)}",
        ]
        try:
            ms = await store.ping()
            counts = await store.admin_counts()
            lag = await store.get_setting("indexer_lag_seconds")
            lines.append("tongrampayment_up 1")
            lines.append(f"tongrampayment_db_ping_ms {ms:.2f}")
            pstats = store.pool_stats()
            lines.append(f"tongrampayment_db_pool_size {pstats['size']}")
            lines.append(f"tongrampayment_db_pool_free {pstats['free']}")
            lines.append(f"tongrampayment_db_pool_max {pstats['max']}")
            lines.append(f"tongrampayment_users_total {counts.get('users', 0)}")
            lines.append(f"tongrampayment_jobs_queued {counts.get('jobs_queued', 0)}")
            lines.append(f"tongrampayment_jobs_dead {counts.get('jobs_dead', 0)}")
            lines.append(f"tongrampayment_notifications_pending {counts.get('notif_pending', 0)}")
            lines.append(f"tongrampayment_notifications_failed {counts.get('notif_failed', 0)}")
            lines.append(f"tongrampayment_errors_24h {counts.get('errors_24h', 0)}")
            for st, cnt in sorted((counts.get("by_status") or {}).items()):
                lines.append(f'tongrampayment_payments_total{{status="{st}"}} {cnt}')
            if isinstance(lag, dict) and isinstance(lag.get("lag"), int | float):
                lines.append(f"tongrampayment_indexer_lag_seconds {lag['lag']}")
        except Exception:  # noqa: BLE001
            lines.append("tongrampayment_up 0")
        return web.Response(text="\n".join(lines) + "\n", content_type="text/plain", charset="utf-8")

    health.router.add_get("/healthz", healthz)
    health.router.add_get("/metrics", metrics)
    runners = []
    hr = web.AppRunner(health)
    await hr.setup()
    # Only the in-container healthcheck and local Prometheus scraper call this: loopback is enough.
    await web.TCPSite(hr, "127.0.0.1", settings.health_port).start()
    runners.append(hr)

    async def reload_pool_loop() -> None:
        version = await store.get_setting("providers_version")
        while not stop.is_set():
            await asyncio.sleep(15)
            v = await store.get_setting("providers_version")
            if v != version:
                version = v
                new_pool = await build_pool(store, box)
                # v1.3.2 fix: EVERY holder of the pool switches to the new one before the old one is closed.
                # The wallet micro-payment verifier kept the first pool forever; after the first reload it
                # called a closed HTTP client ("unexpected RuntimeError") and never reached the fallback.
                old = engine.pool
                engine.pool = verifier.pool = handlers.micropay.pool = new_pool
                log.info("bot provider pool reloaded: %s", [h.name for h in new_pool.handles])
                await asyncio.sleep(1)  # let calls already running on the old pool finish
                await old.aclose()
                # v1.3.2: a TronGrid key changed in the admin panel takes effect without a restart.
                new_tron = await make_tron_from_store(settings, store, box)
                old_tron, engine.tron = engine.tron, new_tron
                handlers.micropay.tron = new_tron
                if old_tron is not None:
                    await old_tron.aclose()
                new_bal = await make_balance_service_from_store(settings, store, box)
                old_bal, handlers.balances = handlers.balances, new_bal
                if old_bal is not None:
                    await old_bal.aclose()

    reload_task = asyncio.create_task(reload_pool_loop())
    if settings.mode == "webhook":
        app = make_webhook_app(handlers, settings.webhook_secret or "", settings.webhook_path)
        attach_web_gateway(app, store=store, engine=engine, settings=settings, box=box,
                           balances=lambda: handlers.balances, api=api,
                           micropay=lambda: handlers.micropay,
                           on_settings_changed=admin.on_settings_changed)
        wr = web.AppRunner(app, access_log=None)
        await wr.setup()
        await web.TCPSite(wr, settings.listen_host, settings.listen_port,
                          backlog=settings.listen_backlog).start()
        runners.append(wr)
        await api.call("setWebhook", url=f"{settings.webhook_public_url}{settings.webhook_path}",
                       secret_token=settings.webhook_secret, allowed_updates=ALLOWED_UPDATES, max_connections=20)
        log.info("webhook + web gateway mode on port %s (backlog=%s)", settings.listen_port, settings.listen_backlog)
        await stop.wait()
    else:
        if settings.webhook_public_url:
            web_app = web.Application(client_max_size=1 << 20, middlewares=[gzip_middleware])
            attach_web_gateway(web_app, store=store, engine=engine, settings=settings, box=box,
                               balances=lambda: handlers.balances, api=api,
                               micropay=lambda: handlers.micropay,
                               on_settings_changed=admin.on_settings_changed)
            wr = web.AppRunner(web_app, access_log=None)
            await wr.setup()
            await web.TCPSite(wr, settings.listen_host, settings.listen_port,
                              backlog=settings.listen_backlog).start()
            runners.append(wr)
            log.info("web gateway enabled in polling mode on port %s (backlog=%s)",
                     settings.listen_port, settings.listen_backlog)
        await api.call("deleteWebhook", drop_pending_updates=False)
        offset = 0
        fails = 0
        log.info("polling mode")
        while not stop.is_set():
            try:
                updates = await api.call("getUpdates", offset=offset, timeout=25, allowed_updates=ALLOWED_UPDATES,
                                         _retries=0)
                if fails:
                    log.info("getUpdates recovered after %d failures", fails)
                fails = 0
            except TelegramError as exc:
                fails += 1
                log.warning("getUpdates failed (%d in a row): %s", fails, exc.description)
                if fails in (5, 30):
                    await store.add_system_event("ERROR", "polling", f"no updates received: {fails} failures in a row "
                                                                     f"({exc.description})"[:500])
                await asyncio.sleep(3)
                continue
            # v1.8.1: one slow update (e.g. a database stall) must not hold every later user's reply
            # hostage. Updates from the same user stay in order; different users run in parallel.
            # Offset/retry semantics are unchanged: on any failure the offset does not advance and
            # Telegram re-sends the batch; already-done updates are deduplicated by begin_update.
            groups: dict[Any, list[dict[str, Any]]] = {}
            for u in updates or []:
                body = next((v for k, v in u.items() if k != "update_id" and isinstance(v, dict)), {})
                key = (body.get("from") or {}).get("id", u.get("update_id"))
                groups.setdefault(key, []).append(u)

            async def _run_group(items: list[dict[str, Any]]) -> None:
                for item in items:
                    await handlers.handle_update(item)

            results = await asyncio.gather(*(_run_group(g) for g in groups.values()),
                                           return_exceptions=True)
            failed = [r for r in results if isinstance(r, BaseException)]
            if failed:
                log.exception("update processing failed; will retry", exc_info=failed[0])
                await asyncio.sleep(2)
                continue  # do not advance offset: Telegram re-sends the updates
            for u in updates or []:
                offset = max(offset, int(u["update_id"]) + 1)
    reload_task.cancel()
    drain.cancel()
    for r in runners:
        await r.cleanup()
    await engine.pool.aclose()  # the current pool (the first one is replaced on every provider reload)
    if engine.tron is not None:
        await engine.tron.aclose()
    if engine.prices is not None:
        await engine.prices.aclose()
    if handlers.balances is not None:
        await handlers.balances.aclose()
    await webhooks.aclose()
    await api.aclose()
    await store.close()


async def run_web(settings: Settings) -> None:
    """Stateless Web Gateway + Mini App HTTP server safe to run in multiple parallel workers/replicas."""
    store, box, api, dbh = await _common(settings)
    drain = asyncio.create_task(dbh.drain_forever(store))
    if settings.bot_username is None:
        try:
            me = await api.get_me()
            if me.get("username"):
                settings = Settings(**{**vars(settings), "bot_username": me.get("username")})
        except TelegramError as exc:
            log.warning("web getMe skipped: %s", exc.description)
    pool = await build_pool(store, box)
    tron = await make_tron_from_store(settings, store, box)
    engine = PaymentEngine(store, pool, settings, tron=tron)
    engine.prices = PriceService()
    stocks = StockService()
    webhooks = WebhookDispatcher(store, box)
    engine.webhooks = webhooks
    balances_holder: dict[str, Any] = {"svc": await make_balance_service_from_store(settings, store, box)}
    stop = _stop_event()

    async def reload_pool_loop() -> None:
        version = await store.get_setting("providers_version")
        while not stop.is_set():
            await asyncio.sleep(15)
            v = await store.get_setting("providers_version")
            if v != version:
                version = v
                new_pool = await build_pool(store, box)
                old_pool, engine.pool = engine.pool, new_pool
                await asyncio.sleep(1)
                await old_pool.aclose()
                new_tron = await make_tron_from_store(settings, store, box)
                old_tron, engine.tron = engine.tron, new_tron
                if old_tron is not None:
                    await old_tron.aclose()
                new_bal = await make_balance_service_from_store(settings, store, box)
                old_bal = balances_holder["svc"]
                balances_holder["svc"] = new_bal
                if old_bal is not None:
                    await old_bal.aclose()

    async def warm_caches_loop() -> None:
        """Keep market/stock caches warm in the background so web requests never wait on providers."""
        await asyncio.sleep(1.0)
        while not stop.is_set():
            try:
                assert engine.prices is not None
                await asyncio.wait_for(engine.prices.market_snapshot(), 5.0)
            except Exception:  # noqa: BLE001
                pass
            try:
                await asyncio.wait_for(stocks.stock_snapshot(), 8.0)
            except Exception:  # noqa: BLE001
                pass
            try:
                await asyncio.wait_for(stop.wait(), 45.0)
            except TimeoutError:
                pass

    app = web.Application(client_max_size=1 << 20, middlewares=[gzip_middleware])
    attach_web_gateway(
        app,
        store=store,
        engine=engine,
        settings=settings,
        box=box,
        balances=lambda: balances_holder["svc"],
        api=api,
        stocks=stocks,
    )
    wr = web.AppRunner(app, access_log=None)
    await wr.setup()
    await web.TCPSite(
        wr,
        settings.listen_host,
        settings.listen_port,
        backlog=settings.listen_backlog,
        reuse_port=True,
    ).start()
    log.info(
        "stateless web server listening on %s:%s (pid=%s, backlog=%s, pool_max=%s, max_inflight=%s)",
        settings.listen_host, settings.listen_port, os.getpid(),
        settings.listen_backlog, settings.db_pool_max, settings.web_max_inflight,
    )
    reload_task = asyncio.create_task(reload_pool_loop())
    warm_task = asyncio.create_task(warm_caches_loop())
    await stop.wait()
    warm_task.cancel()
    reload_task.cancel()
    drain.cancel()
    await wr.cleanup()
    await engine.pool.aclose()
    if engine.tron is not None:
        await engine.tron.aclose()
    if engine.prices is not None:
        await engine.prices.aclose()
    await stocks.aclose()
    if balances_holder["svc"] is not None:
        await balances_holder["svc"].aclose()
    await webhooks.aclose()
    await api.aclose()
    await store.close()


def run_web_multi(settings: Settings, workers: int) -> None:
    """Spawn N stateless web worker processes sharing the listening port via SO_REUSEPORT."""
    count = max(1, min(16, int(workers)))
    _raise_nofile_limit()
    env = dict(os.environ)
    env["WEB_WORKERS"] = "1"
    procs: list[subprocess.Popen[bytes]] = []
    shutting_down = False

    def _terminate(_signum: int, _frame: Any) -> None:
        nonlocal shutting_down
        shutting_down = True
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()

    signal.signal(signal.SIGTERM, _terminate)
    signal.signal(signal.SIGINT, _terminate)

    for _ in range(count):
        procs.append(subprocess.Popen([sys.executable, "-m", "tongrampayment", "web", "--workers", "1"], env=env))
    try:
        while not shutting_down:
            alive = False
            for idx, proc in enumerate(procs):
                rc = proc.poll()
                if rc is None:
                    alive = True
                elif not shutting_down:
                    log.warning("web worker exited (rc=%s); restarting", rc)
                    procs[idx] = subprocess.Popen(
                        [sys.executable, "-m", "tongrampayment", "web", "--workers", "1"], env=env,
                    )
                    alive = True
            if not alive:
                break
            time.sleep(0.5)
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


async def run_worker(settings: Settings) -> None:
    store, box, api, dbh = await _common(settings)
    drain = asyncio.create_task(dbh.drain_forever(store))
    worker = Worker(store, settings, api, box)
    stop = _stop_event()
    task = asyncio.create_task(worker.run())
    await stop.wait()
    worker.stop()
    await task
    drain.cancel()
    await api.aclose()
    await store.close()


async def healthcheck(settings: Settings, what: str) -> int:
    if what in ("bot", "web"):
        import httpx

        url = (
            f"http://127.0.0.1:{settings.health_port}/healthz"
            if what == "bot"
            else f"http://127.0.0.1:{settings.listen_port}/health"
        )
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(url)
            return 0 if r.status_code == 200 else 1
        except httpx.HTTPError:
            return 1
    store = await PgStore.connect(settings.database_url, min_size=1, max_size=1)
    try:
        hb = await store.get_setting("worker_heartbeat")
        return 0 if hb and time.time() - float(hb) < 90 else 1
    finally:
        await store.close()


def env_summary(settings: Settings) -> dict[str, Any]:
    return {"mode": settings.mode, "bot_id": settings.bot_id, "admins": len(settings.admin_ids),
            "quorum": settings.confirmation_quorum, "comment_only": settings.allow_comment_only_confirmation}
