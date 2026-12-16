-- v1.7.0: USD. The rate at the moment a payment was confirmed is stored on the payment (receipts and exports always
-- show that historic value, never today's). A link may be priced in USD; the asset amount is fixed per order.
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS usd_rate NUMERIC(30,12);
ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS usd_price_cents BIGINT;
ALTER TABLE payment_links ADD COLUMN IF NOT EXISTS usd_price_cents BIGINT
    CHECK (usd_price_cents IS NULL OR usd_price_cents BETWEEN 1 AND 10000000000);
