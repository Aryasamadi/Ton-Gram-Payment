-- v1.3.0: multi-asset core. Amounts stay NUMERIC(40,0) in the asset's smallest unit (nanoton for TON,
-- 10^-6 for USDT). Existing rows are TON.
ALTER TABLE payment_links ADD COLUMN IF NOT EXISTS asset TEXT NOT NULL DEFAULT 'TON';
ALTER TABLE payment_links DROP CONSTRAINT IF EXISTS payment_links_asset_check;
ALTER TABLE payment_links ADD CONSTRAINT payment_links_asset_check CHECK (asset IN ('TON', 'USDT_TON'));

-- The v1 inline CHECK (asset IN ('TON')) has a generated name: drop every CHECK on payment_intents that
-- mentions the asset column, then add the new one.
DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'payment_intents'::regclass AND contype = 'c'
               AND pg_get_constraintdef(oid) ILIKE '%asset%'
    LOOP
        EXECUTE format('ALTER TABLE payment_intents DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;
ALTER TABLE payment_intents ADD CONSTRAINT payment_intents_asset_check CHECK (asset IN ('TON', 'USDT_TON'));

ALTER TABLE transactions ADD COLUMN IF NOT EXISTS asset TEXT NOT NULL DEFAULT 'TON';
ALTER TABLE transactions DROP CONSTRAINT IF EXISTS transactions_asset_check;
ALTER TABLE transactions ADD CONSTRAINT transactions_asset_check CHECK (asset IN ('TON', 'USDT_TON'));

-- Recipient jetton wallets as reported by the official master's get_wallet_address (cache, evidence).
CREATE TABLE IF NOT EXISTS jetton_wallets (
    master_raw   TEXT NOT NULL,
    owner_raw    TEXT NOT NULL,
    wallet_raw   TEXT NOT NULL,
    resolved_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (master_raw, owner_raw)
);
