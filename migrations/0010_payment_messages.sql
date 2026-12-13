-- v1.5.0: one clear message per payment and side. Remembers the last outcome each user was told about a payment, so
-- several queued notifications for the same event (receipt + notice + redelivery) produce exactly one chat message.
CREATE TABLE IF NOT EXISTS payment_messages (
    intent_id  UUID NOT NULL REFERENCES payment_intents(id),
    user_id    BIGINT NOT NULL,
    status     TEXT NOT NULL,
    sent_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (intent_id, user_id)
);
