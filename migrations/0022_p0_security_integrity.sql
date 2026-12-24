-- v2.2.0 P0 security & integrity migration:
-- 1. Allow 'tonconnect' as an unverified wallet method in wallets_method_valid (C-01).
-- 2. Support TRON multi-recipient batch TRC-20 transactions by scoping tx uniqueness
--    to (tx_hash, account_raw) / (matched_tx_hash, recipient_address_raw) while keeping
--    per-recipient double-spend protection strictly enforced (B-05).

ALTER TABLE wallets DROP CONSTRAINT IF EXISTS wallets_method_valid;
ALTER TABLE wallets ADD CONSTRAINT wallets_method_valid
    CHECK (method IN ('manual', 'sign_data', 'micro_payment', 'tonconnect'));

ALTER TABLE transactions DROP CONSTRAINT IF EXISTS transactions_pkey;
ALTER TABLE transactions ADD PRIMARY KEY (tx_hash, account_raw);
CREATE INDEX IF NOT EXISTS transactions_tx_hash_idx ON transactions (tx_hash);

DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'payment_intents'::regclass AND contype = 'u'
               AND pg_get_constraintdef(oid) LIKE '%matched_tx_hash%'
    LOOP
        EXECUTE format('ALTER TABLE payment_intents DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS payment_intents_matched_tx_recipient_uidx
    ON payment_intents (matched_tx_hash, recipient_address_raw)
    WHERE matched_tx_hash IS NOT NULL;
