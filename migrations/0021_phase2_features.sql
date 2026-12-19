-- Phase 2: Public Donate / Support pages (donate_slug, donate_bio) and merchant Promo/Discount codes.
ALTER TABLE users ADD COLUMN IF NOT EXISTS donate_slug TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS donate_bio TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS users_donate_slug_uq
    ON users (lower(donate_slug)) WHERE donate_slug IS NOT NULL;

CREATE TABLE IF NOT EXISTS promo_codes (
    id BIGSERIAL PRIMARY KEY,
    owner_user_id BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    discount_percent INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 95),
    max_uses INTEGER CHECK (max_uses IS NULL OR max_uses > 0),
    used_count INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    expires_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (owner_user_id, code)
);
CREATE INDEX IF NOT EXISTS promo_codes_owner_idx
    ON promo_codes (owner_user_id, status, id DESC);

ALTER TABLE payment_intents ADD COLUMN IF NOT EXISTS promo_code TEXT;
