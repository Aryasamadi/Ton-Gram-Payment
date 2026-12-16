-- v1.3.2: retention that actually runs (the worker calls it once a day) and covers the operational tables
-- that grow with traffic. Financial records (payment_intents, transactions, sent_reports, payment_events,
-- notifications of payments, audit_logs, support_tickets) are never touched.
CREATE OR REPLACE FUNCTION tongrampayment_purge_operational(keep_days INTEGER DEFAULT 90) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    -- update-id dedup rows are only needed while Telegram can still re-deliver an update (hours, not months)
    DELETE FROM webhook_events WHERE received_at < now() - make_interval(days => LEAST(keep_days, 7))
                                 AND status IN ('done', 'failed');
    DELETE FROM system_events  WHERE at < now() - make_interval(days => keep_days);
    DELETE FROM user_states    WHERE expires_at < now();
    DELETE FROM jobs           WHERE status = 'done' AND updated_at < now() - make_interval(days => keep_days);
    DELETE FROM sign_challenges WHERE expires_at < now() - make_interval(days => keep_days);
    DELETE FROM reconciliation_logs WHERE at < now() - make_interval(days => keep_days * 2);
END $$;

CREATE INDEX IF NOT EXISTS user_states_expires_idx ON user_states (expires_at);
CREATE INDEX IF NOT EXISTS reconciliation_logs_at_idx ON reconciliation_logs (at);
