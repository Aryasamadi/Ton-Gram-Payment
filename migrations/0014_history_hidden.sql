-- v1.7.0: a user can clear payments from their OWN history (one payment, or a date range). The payment and its
-- on-chain evidence stay (the other side keeps their receipt, duplicate/anti-fraud checks keep working); only this
-- user no longer sees it in history, search, reports or daily summaries.
CREATE TABLE IF NOT EXISTS history_hidden (
    user_id    BIGINT NOT NULL,
    intent_id  UUID NOT NULL REFERENCES payment_intents(id) ON DELETE CASCADE,
    hidden_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, intent_id)
);
CREATE TABLE IF NOT EXISTS broadcasts (
    id          BIGSERIAL PRIMARY KEY,
    admin_id    BIGINT NOT NULL,
    text        TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 3500),
    status      TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','sending','done','cancelled')),
    last_user   BIGINT NOT NULL DEFAULT 0,
    sent        INTEGER NOT NULL DEFAULT 0,
    failed      INTEGER NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);
