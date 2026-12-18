-- v2.1.1: Store AES-256-GCM encrypted merchant API keys so owners can reveal/hide keys via eye icon.

ALTER TABLE merchant_api_keys
    ADD COLUMN IF NOT EXISTS key_enc BYTEA;
