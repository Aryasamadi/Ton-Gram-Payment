"""Factory reset for PostgreSQL: every application table is emptied, the audit log included."""
from __future__ import annotations

from typing import Any

# Every table created by the migrations except schema_migrations. Order does not matter with CASCADE.
TABLES = ("notifications", "jobs", "transactions", "sent_reports", "payment_events", "wallet_observations",
          "payment_intents", "payment_links", "sign_challenges", "wallets", "user_states", "account_cursors",
          "webhook_events", "system_settings", "system_events", "reconciliation_logs", "providers",
          "admin_users", "audit_logs", "users", "jetton_wallets")


async def reset_all(pool: Any) -> None:
    async with pool.acquire() as c, c.transaction():
        existing = {r["tablename"] for r in await c.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")}
        names = [t for t in TABLES if t in existing]
        # The audit log is append-only via a row trigger; TRUNCATE does not fire row triggers, but disable the
        # trigger explicitly so a future statement-level trigger cannot block an intentional reset.
        if "audit_logs" in existing:
            await c.execute("ALTER TABLE audit_logs DISABLE TRIGGER USER")
        await c.execute("TRUNCATE " + ", ".join(names) + " RESTART IDENTITY CASCADE")
        if "audit_logs" in existing:
            await c.execute("ALTER TABLE audit_logs ENABLE TRIGGER USER")
