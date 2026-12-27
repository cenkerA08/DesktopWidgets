-- Feedback written in Settings (run once on an existing database).
CREATE TABLE IF NOT EXISTS messages (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  install_id  TEXT NOT NULL,
  version     TEXT NOT NULL DEFAULT '',
  os          TEXT NOT NULL DEFAULT '',
  country     TEXT NOT NULL DEFAULT 'XX',
  kind        TEXT NOT NULL CHECK (kind IN ('problem', 'idea', 'other')),
  text        TEXT NOT NULL,
  created_at  TEXT NOT NULL              -- ISO timestamp
);
CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at);
