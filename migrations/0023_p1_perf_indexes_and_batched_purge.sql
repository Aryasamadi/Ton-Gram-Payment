-- P1 (C-06): targeted performance indexes for hot queries and batched operational retention purge.

-- Speeds up B-04 capacity count inside create_intent FOR UPDATE (open non-expired orders per link).
CREATE INDEX IF NOT EXISTS payment_intents_link_open_idx
    ON payment_intents (link_id, expires_at)
    WHERE parent_id IS NULL
      AND status IN ('created', 'awaiting_payment', 'submitted', 'pending_verification');

-- Speeds up duplicate child lookups and hide_payments parent_id matches.
CREATE INDEX IF NOT EXISTS payment_intents_parent_idx
    ON payment_intents (parent_id)
    WHERE parent_id IS NOT NULL;

-- Speeds up C-02 active-renewal NOT EXISTS check in due_vip_removals & due_vip_reminders.
CREATE INDEX IF NOT EXISTS vip_memberships_chat_user_active_idx
    ON vip_memberships (chat_id, user_id, expires_at DESC)
    WHERE removed_at IS NULL;

-- Speeds up webhook delivery history per link and retention cleanup of finished deliveries.
CREATE INDEX IF NOT EXISTS webhook_deliveries_link_idx
    ON webhook_deliveries (link_id, created_at DESC);

CREATE INDEX IF NOT EXISTS webhook_deliveries_done_created_idx
    ON webhook_deliveries (created_at)
    WHERE status IN ('sent', 'failed');

-- Speeds up retention purge of completed jobs and expired sign challenges.
CREATE INDEX IF NOT EXISTS jobs_done_updated_idx
    ON jobs (updated_at)
    WHERE status = 'done';

CREATE INDEX IF NOT EXISTS sign_challenges_expires_idx
    ON sign_challenges (expires_at);

-- Speeds up admin_list_users("all", offset, limit) ordering by newest first.
CREATE INDEX IF NOT EXISTS users_created_at_idx
    ON users (created_at DESC);

-- Batched operational purge: deletes at most `batch_limit` rows per operational table per call
-- so retention never exceeds statement_timeout or holds long locks on high-traffic databases.
-- Financial records (payment_intents, transactions, sent_reports, payment_events, notifications,
-- audit_logs, support_tickets) are NEVER touched.
CREATE OR REPLACE FUNCTION tongrampayment_purge_operational_batch(
    keep_days INTEGER DEFAULT 90,
    batch_limit INTEGER DEFAULT 5000
) RETURNS INTEGER
LANGUAGE plpgsql AS $$
DECLARE
    total_deleted INTEGER := 0;
    n INTEGER := 0;
BEGIN
    DELETE FROM webhook_events
    WHERE ctid IN (
        SELECT ctid FROM webhook_events
        WHERE received_at < now() - make_interval(days => LEAST(keep_days, 7))
          AND status IN ('done', 'failed')
        LIMIT batch_limit
    );
    GET DIAGNOSTICS n = ROW_COUNT;
    total_deleted := total_deleted + n;

    DELETE FROM system_events
    WHERE ctid IN (
        SELECT ctid FROM system_events
        WHERE at < now() - make_interval(days => keep_days)
        LIMIT batch_limit
    );
    GET DIAGNOSTICS n = ROW_COUNT;
    total_deleted := total_deleted + n;

    DELETE FROM user_states
    WHERE ctid IN (
        SELECT ctid FROM user_states
        WHERE expires_at < now()
        LIMIT batch_limit
    );
    GET DIAGNOSTICS n = ROW_COUNT;
    total_deleted := total_deleted + n;

    DELETE FROM jobs
    WHERE ctid IN (
        SELECT ctid FROM jobs
        WHERE status = 'done' AND updated_at < now() - make_interval(days => keep_days)
        LIMIT batch_limit
    );
    GET DIAGNOSTICS n = ROW_COUNT;
    total_deleted := total_deleted + n;

    DELETE FROM sign_challenges
    WHERE ctid IN (
        SELECT ctid FROM sign_challenges
        WHERE expires_at < now() - make_interval(days => keep_days)
        LIMIT batch_limit
    );
    GET DIAGNOSTICS n = ROW_COUNT;
    total_deleted := total_deleted + n;

    DELETE FROM reconciliation_logs
    WHERE ctid IN (
        SELECT ctid FROM reconciliation_logs
        WHERE at < now() - make_interval(days => keep_days * 2)
        LIMIT batch_limit
    );
    GET DIAGNOSTICS n = ROW_COUNT;
    total_deleted := total_deleted + n;

    DELETE FROM webhook_deliveries
    WHERE ctid IN (
        SELECT ctid FROM webhook_deliveries
        WHERE status IN ('sent', 'failed')
          AND created_at < now() - make_interval(days => keep_days)
        LIMIT batch_limit
    );
    GET DIAGNOSTICS n = ROW_COUNT;
    total_deleted := total_deleted + n;

    RETURN total_deleted;
END $$;

-- Preserve 1-arg void wrapper for backwards compatibility with any direct SQL callers.
CREATE OR REPLACE FUNCTION tongrampayment_purge_operational(keep_days INTEGER DEFAULT 90) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM tongrampayment_purge_operational_batch(keep_days, 5000);
END $$;
