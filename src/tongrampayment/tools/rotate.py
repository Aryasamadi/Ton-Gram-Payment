"""Re-encrypt all encrypted database secrets with the current MASTER_KEY.

Covers:
- providers.api_key_enc
- payment_links.webhook_secret_enc
- merchant_api_keys.key_enc
- system_settings['trongrid_api_key_enc']

Procedure: set the new key as MASTER_KEY/MASTER_KEY_ID and keep the previous one in
MASTER_KEYS_OLD="oldid=base64key"; run ``python -m tongrampayment rotate-master-key``; then remove MASTER_KEYS_OLD.
"""
from __future__ import annotations

import base64

from ..config import Settings
from ..security.crypto import SecretBox
from ..services.webhooks import webhook_secret_context
from ..store.pg import PgStore
from ..ton.providers.registry import key_context
from ..tron.trongrid import TRONGRID_KEY_CONTEXT, TRONGRID_KEY_SETTING


async def rotate_store(store: PgStore, box: SecretBox, target_key_id: str) -> dict[str, int]:
    """Re-encrypt all SecretBox-protected values in ``store`` to ``target_key_id``."""
    counts = {"providers": 0, "webhooks": 0, "api_keys": 0, "trongrid": 0}

    # 1. Blockchain provider API keys
    for row in await store.list_providers():
        if not row.api_key_enc or box.key_id_of(row.api_key_enc) == target_key_id:
            continue
        plain = box.decrypt(row.api_key_enc, key_context(row.name))
        await store.update_provider(row.id, api_key_enc=box.encrypt(plain, key_context(row.name)))
        await store.audit(None, "master_key.rotate", "provider", str(row.id))
        counts["providers"] += 1

    # 2. Merchant payment link webhook secrets
    link_rows = await store.pool.fetch(
        "SELECT id, code, webhook_secret_enc FROM payment_links WHERE webhook_secret_enc IS NOT NULL"
    )
    for lr in link_rows:
        enc = bytes(lr["webhook_secret_enc"])
        if box.key_id_of(enc) == target_key_id:
            continue
        ctx = webhook_secret_context(lr["code"])
        plain = box.decrypt(enc, ctx)
        await store.pool.execute(
            "UPDATE payment_links SET webhook_secret_enc=$2 WHERE id=$1",
            lr["id"], box.encrypt(plain, ctx),
        )
        await store.audit(None, "master_key.rotate", "payment_link", str(lr["id"]))
        counts["webhooks"] += 1

    # 3. Encrypted merchant API keys
    key_rows = await store.pool.fetch(
        "SELECT id, user_id, key_enc FROM merchant_api_keys WHERE key_enc IS NOT NULL"
    )
    for kr in key_rows:
        enc = bytes(kr["key_enc"])
        if box.key_id_of(enc) == target_key_id:
            continue
        ctx = f"merchant-api-key:{kr['user_id']}"
        plain = box.decrypt(enc, ctx)
        await store.pool.execute(
            "UPDATE merchant_api_keys SET key_enc=$2 WHERE id=$1",
            kr["id"], box.encrypt(plain, ctx),
        )
        await store.audit(None, "master_key.rotate", "api_key", str(kr["id"]))
        counts["api_keys"] += 1

    # 4. Admin-configured TronGrid API key in system_settings
    cfg = await store.get_setting(TRONGRID_KEY_SETTING)
    if isinstance(cfg, dict) and isinstance(cfg.get("enc"), str) and cfg["enc"]:
        enc = base64.b64decode(cfg["enc"])
        if box.key_id_of(enc) != target_key_id:
            plain = box.decrypt(enc, TRONGRID_KEY_CONTEXT)
            new_enc = base64.b64encode(box.encrypt(plain, TRONGRID_KEY_CONTEXT)).decode("ascii")
            updated = dict(cfg)
            updated["enc"] = new_enc
            await store.set_setting(TRONGRID_KEY_SETTING, updated, None)
            await store.audit(None, "master_key.rotate", "system_setting", TRONGRID_KEY_SETTING)
            counts["trongrid"] += 1

    return counts


async def rotate(settings: Settings) -> str:
    box = SecretBox(settings.master_key, settings.master_key_id, settings.old_master_keys)
    store = await PgStore.connect(settings.database_url, min_size=1, max_size=2)
    try:
        c = await rotate_store(store, box, settings.master_key_id)
    finally:
        await store.close()
    total = sum(c.values())
    return (
        f"re-encrypted {total} secret(s) with key id {settings.master_key_id} "
        f"(providers={c['providers']}, webhooks={c['webhooks']}, api_keys={c['api_keys']}, trongrid={c['trongrid']})"
    )
