"""v1.7.0: sends queued admin broadcasts to all users who accepted the rules (not blocked), in small batches with a
pause between messages so Telegram's limits are respected. Progress is stored, so a restart continues where it left
off. A user who blocked the bot is marked and skipped next time. The text is sent as plain text (no HTML parsing)."""
from __future__ import annotations

import asyncio
import logging

from ..store.base import Store
from ..telegram.client import BotApi, TelegramError

log = logging.getLogger(__name__)
BATCH = 25
PAUSE = 0.05  # ~20 messages per second at most, below Telegram's global limit


async def broadcast_once(store: Store, api: BotApi, sleep=asyncio.sleep) -> int:  # type: ignore[no-untyped-def]
    nxt = await store.next_broadcast_batch(BATCH)
    if nxt is None:
        return 0
    b, users = nxt
    if not users:
        await store.advance_broadcast(int(b["id"]), int(b["last_user"]), 0, 0, True)
        log.info("broadcast done", extra={"ctx": {"id": b["id"], "sent": b["sent"], "failed": b["failed"]}})
        return 0
    sent = failed = 0
    last = int(b["last_user"])
    for u in users:
        try:
            await api.send_message(u.telegram_id, str(b["text"]), parse_mode=None)  # type: ignore[arg-type]
            sent += 1
        except TelegramError as exc:
            if exc.retry_after:
                await sleep(min(30.0, float(exc.retry_after)))
                break  # this user is retried in the next round (``last`` not advanced)
            failed += 1
            if exc.blocked:
                await store.set_bot_blocked(u.telegram_id, True)
        last = u.telegram_id
        await sleep(PAUSE)
    await store.advance_broadcast(int(b["id"]), last, sent, failed, False)
    return sent
