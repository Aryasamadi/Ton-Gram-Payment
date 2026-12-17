-- v2.1.0: Web Checkout, Merchant REST API keys, outgoing HMAC webhooks, and VIP channel paywall.

ALTER TABLE payment_links
    ADD COLUMN IF NOT EXISTS webhook_url TEXT
        CHECK (webhook_url IS NULL OR webhook_url LIKE 'https://%'),
    ADD COLUMN IF NOT EXISTS webhook_secret_enc BYTEA,
    ADD COLUMN IF NOT EXISTS vip_chat_id BIGINT,
    ADD COLUMN IF NOT EXISTS vip_chat_title TEXT;

CREATE TABLE IF NOT EXISTS merchant_api_keys (
    id           BIGSERIAL PRIMARY KEY,
    user_id      BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    label        TEXT NOT NULL DEFAULT 'default' CHECK (char_length(label) BETWEEN 1 AND 40),
    key_hash     TEXT NOT NULL UNIQUE CHECK (key_hash ~ '^[0-9a-f]{64}$'),
    key_hint     TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS merchant_api_keys_user_idx
    ON merchant_api_keys (user_id)
    WHERE status = 'active';

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id          BIGSERIAL PRIMARY KEY,
    intent_id   UUID NOT NULL REFERENCES payment_intents(id) ON DELETE CASCADE,
    link_id     BIGINT NOT NULL REFERENCES payment_links(id) ON DELETE CASCADE,
    event       TEXT NOT NULL,
    url         TEXT NOT NULL CHECK (url LIKE 'https://%'),
    payload     JSONB NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed')),
    attempts    INTEGER NOT NULL DEFAULT 0,
    next_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    http_status INTEGER,
    last_error  TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at     TIMESTAMPTZ,
    UNIQUE (intent_id, event)
);
CREATE INDEX IF NOT EXISTS webhook_deliveries_due_idx
    ON webhook_deliveries (next_at)
    WHERE status = 'pending';
