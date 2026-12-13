-- v1.3.2: /man — messages from users to the bot admins (one open ticket per user).
CREATE TABLE support_tickets (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users(telegram_id),
    body        TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 1000),
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'answered', 'closed')),
    answer      TEXT CHECK (answer IS NULL OR char_length(answer) BETWEEN 1 AND 2000),
    answered_by BIGINT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    answered_at TIMESTAMPTZ
);
-- at most one open ticket per user (enforced by the database, not only by the bot)
CREATE UNIQUE INDEX support_tickets_one_open_idx ON support_tickets (user_id) WHERE status = 'open';
CREATE INDEX support_tickets_status_idx ON support_tickets (status, created_at DESC);
CREATE INDEX support_tickets_user_idx ON support_tickets (user_id, created_at DESC);
