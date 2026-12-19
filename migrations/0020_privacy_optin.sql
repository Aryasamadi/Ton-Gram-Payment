-- v2.1.0: privacy-first counterparty display (alias-only by default; @username shown only if user opts in).
ALTER TABLE users ADD COLUMN IF NOT EXISTS show_username BOOLEAN NOT NULL DEFAULT FALSE;
