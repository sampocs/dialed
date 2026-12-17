CREATE TABLE users (
    id uuid PRIMARY KEY,
    apple_sub text NOT NULL UNIQUE,
    email text,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seq bigint NOT NULL DEFAULT 0
);

CREATE TABLE sessions (
    key_hash text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz
);

CREATE TABLE rounds (
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    id text NOT NULL,
    played_at bigint NOT NULL,
    course_mode text NOT NULL,
    hole_count integer NOT NULL,
    course_name text NOT NULL,
    total_score integer NOT NULL,
    differential integer NOT NULL,
    round jsonb NOT NULL,
    deleted boolean NOT NULL DEFAULT false,
    change_seq bigint NOT NULL,
    PRIMARY KEY (user_id, id)
);

CREATE INDEX rounds_seq ON rounds (user_id, change_seq);

CREATE TABLE applied_entries (
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    entry_id text NOT NULL,
    PRIMARY KEY (user_id, entry_id)
);
