-- v1.7.0: daily income summary reads confirmed payments by confirmation time.
CREATE INDEX IF NOT EXISTS payment_intents_confirmed_idx ON payment_intents (confirmed_at)
    WHERE status IN ('confirmed', 'overpaid') AND parent_id IS NULL;
