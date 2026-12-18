-- v2.1.0: Webhook retention cleanup, return_url, limited-seats (max_uses), and timed VIP subscriptions.

ALTER TABLE payment_links
    ADD COLUMN IF NOT EXISTS return_url TEXT
        CHECK (return_url IS NULL OR return_url LIKE 'https://%'),
    ADD COLUMN IF NOT EXISTS max_uses INTEGER
        CHECK (max_uses IS NULL OR max_uses > 0),
    ADD COLUMN IF NOT EXISTS vip_duration_days INTEGER
        CHECK (vip_duration_days IS NULL OR vip_duration_days BETWEEN 1 AND 3650);

CREATE TABLE IF NOT EXISTS vip_memberships (
    id          BIGSERIAL PRIMARY KEY,
    intent_id   UUID NOT NULL UNIQUE REFERENCES payment_intents(id) ON DELETE CASCADE,
    link_id     BIGINT NOT NULL REFERENCES payment_links(id) ON DELETE CASCADE,
    chat_id     BIGINT NOT NULL,
    user_id     BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    expires_at  TIMESTAMPTZ NOT NULL,
    reminded_at TIMESTAMPTZ,
    removed_at  TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS vip_memberships_due_idx
    ON vip_memberships (expires_at)
    WHERE removed_at IS NULL;

CREATE OR REPLACE FUNCTION tongrampayment_purge_operational(keep_days INTEGER DEFAULT 90) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM webhook_events WHERE received_at < now() - make_interval(days => LEAST(keep_days, 7))
                                 AND status IN ('done', 'failed');
    DELETE FROM system_events  WHERE at < now() - make_interval(days => keep_days);
    DELETE FROM user_states    WHERE expires_at < now();
    DELETE FROM jobs           WHERE status = 'done' AND updated_at < now() - make_interval(days => keep_days);
    DELETE FROM sign_challenges WHERE expires_at < now() - make_interval(days => keep_days);
    DELETE FROM reconciliation_logs WHERE at < now() - make_interval(days => keep_days * 2);
    DELETE FROM webhook_deliveries WHERE status IN ('sent', 'failed')
                                     AND created_at < now() - make_interval(days => keep_days);
END $$;
