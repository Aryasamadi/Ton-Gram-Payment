-- v1.3.1: TRON (TRX and USDT TRC-20).
-- * Wallet and recipient addresses may now be TRON base58 addresses (34 chars, start with "T").
-- * Assets TRX and USDT_TRON; payments on TRON carry network 'tron' (TON payments keep '-239').
-- * TRON transaction ids are 64 hex chars, like TON hashes, so the transactions table needs no change.

DO $$
DECLARE r record;
BEGIN
    -- wallets.address_raw: replace the TON-only format check (created unnamed in 0001).
    FOR r IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'wallets'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%address_raw%'
    LOOP
        EXECUTE format('ALTER TABLE wallets DROP CONSTRAINT %I', r.conname);
    END LOOP;
    -- payment_intents.network: the inline CHECK (network = '-239') from 0001.
    FOR r IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'payment_intents'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%network%'
    LOOP
        EXECUTE format('ALTER TABLE payment_intents DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;

ALTER TABLE wallets ADD CONSTRAINT wallets_address_format CHECK (
    address_raw ~ '^-?[0-9]+:[0-9a-f]{64}$' OR address_raw ~ '^T[1-9A-HJ-NP-Za-km-z]{33}$');
ALTER TABLE payment_intents ADD CONSTRAINT payment_intents_network_valid CHECK (network IN ('-239', 'tron'));

ALTER TABLE payment_links DROP CONSTRAINT IF EXISTS payment_links_asset_check;
ALTER TABLE payment_links ADD CONSTRAINT payment_links_asset_check
    CHECK (asset IN ('TON', 'USDT_TON', 'TRX', 'USDT_TRON'));
ALTER TABLE payment_intents DROP CONSTRAINT IF EXISTS payment_intents_asset_check;
ALTER TABLE payment_intents ADD CONSTRAINT payment_intents_asset_check
    CHECK (asset IN ('TON', 'USDT_TON', 'TRX', 'USDT_TRON'));
ALTER TABLE transactions DROP CONSTRAINT IF EXISTS transactions_asset_check;
ALTER TABLE transactions ADD CONSTRAINT transactions_asset_check
    CHECK (asset IN ('TON', 'USDT_TON', 'TRX', 'USDT_TRON'));

-- A TRON asset is only valid with the TRON network and vice versa (defence in depth).
ALTER TABLE payment_intents ADD CONSTRAINT payment_intents_asset_network CHECK (
    (asset IN ('TRX', 'USDT_TRON')) = (network = 'tron'));
