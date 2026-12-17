CREATE TABLE users (
    id TEXT PRIMARY KEY,
    apple_sub TEXT NOT NULL UNIQUE,
    email TEXT,
    created_at TEXT NOT NULL,
    last_seq INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE sessions (
    key_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

-- The whole Round is stored as JSON text; the other columns copy the fields worth querying from sqlite3.
CREATE TABLE rounds (
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    played_at INTEGER NOT NULL,
    course_mode TEXT NOT NULL,
    hole_count INTEGER NOT NULL,
    course_name TEXT NOT NULL,
    total_score INTEGER NOT NULL,
    differential INTEGER NOT NULL,
    round TEXT NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0,
    change_seq INTEGER NOT NULL,
    PRIMARY KEY (user_id, id)
);

CREATE INDEX rounds_seq ON rounds (user_id, change_seq);

CREATE TABLE applied_entries (
    user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    entry_id TEXT NOT NULL,
    PRIMARY KEY (user_id, entry_id)
);
