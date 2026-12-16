-- v1.5.1: the payment link a payer opened is remembered durably (not only in the short-lived screen state), so the
-- payer always reaches that payment: after language, rules, channel and name steps, and when Telegram later sends a
-- plain /start without the link parameter.
CREATE TABLE IF NOT EXISTS pending_links (
    telegram_id BIGINT PRIMARY KEY REFERENCES users(telegram_id) ON DELETE CASCADE,
    code        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
