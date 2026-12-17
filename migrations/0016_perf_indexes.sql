-- v2.0.1: performance indexes for hot bot & worker queries.

-- Open orders per payer: speeds up count_open_intents, find_open_intent and open_intents_for.
CREATE INDEX IF NOT EXISTS payment_intents_open_payer_idx
    ON payment_intents (payer_user_id)
    WHERE status IN ('created', 'awaiting_payment', 'submitted', 'pending_verification');

-- Confirmed income per recipient: speeds up today_income on /start and profile.
CREATE INDEX IF NOT EXISTS payment_intents_recipient_confirmed_idx
    ON payment_intents (recipient_user_id, confirmed_at)
    WHERE status IN ('confirmed', 'overpaid') AND parent_id IS NULL;

-- Paid count per payment link: speeds up count_link_paid when viewing a link.
CREATE INDEX IF NOT EXISTS payment_intents_link_paid_idx
    ON payment_intents (link_id)
    WHERE status IN ('confirmed', 'overpaid');

-- Recent expired orders: speeds up list_scan_accounts in the worker.
CREATE INDEX IF NOT EXISTS payment_intents_expired_recent_idx
    ON payment_intents (updated_at)
    WHERE status = 'expired' AND parent_id IS NULL;

-- Active/disabled links per owner ordered by newest first.
CREATE INDEX IF NOT EXISTS payment_links_owner_active_idx
    ON payment_links (owner_user_id, id DESC)
    WHERE status <> 'deleted';

-- Failed notifications for admin counts and panel views.
CREATE INDEX IF NOT EXISTS notifications_failed_idx
    ON notifications (id DESC)
    WHERE status IN ('failed', 'failed_blocked');
