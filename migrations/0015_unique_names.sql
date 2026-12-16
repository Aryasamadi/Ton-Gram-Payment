-- v1.8.0: one display name per user and no two users with the same name (case and spaces ignored); a name can be
-- changed at most once every 14 days (name_changed_at). Existing duplicates keep the oldest owner; later ones get
-- a numeric suffix once, so the unique index can be created.
ALTER TABLE users ADD COLUMN IF NOT EXISTS name_changed_at TIMESTAMPTZ;
WITH d AS (
    SELECT telegram_id, display_name,
           row_number() OVER (PARTITION BY lower(btrim(display_name)) ORDER BY registered_at NULLS LAST, telegram_id) AS n
    FROM users WHERE display_name IS NOT NULL
)
UPDATE users u SET display_name = left(d.display_name, 26) || '-' || right(u.telegram_id::text, 5)
FROM d WHERE d.telegram_id = u.telegram_id AND d.n > 1;
CREATE UNIQUE INDEX IF NOT EXISTS users_display_name_unique ON users (lower(btrim(display_name)))
    WHERE display_name IS NOT NULL;
