-- One row per installation. Country comes from Cloudflare; no IP is stored.
CREATE TABLE IF NOT EXISTS installs (
  install_id  TEXT PRIMARY KEY,
  country     TEXT NOT NULL DEFAULT 'XX',
  version     TEXT NOT NULL DEFAULT '',
  os          TEXT NOT NULL DEFAULT '',
  first_seen  TEXT NOT NULL,             -- YYYY-MM-DD
  last_seen   TEXT NOT NULL,
  last_online TEXT,                      -- ISO timestamp of the latest heartbeat
  widgets     TEXT                       -- JSON counts, e.g. {"folders":3,"media":true}
);
CREATE INDEX IF NOT EXISTS idx_installs_country   ON installs(country);
CREATE INDEX IF NOT EXISTS idx_installs_last_seen ON installs(last_seen);
CREATE INDEX IF NOT EXISTS idx_installs_online ON installs(last_online);

CREATE TABLE IF NOT EXISTS feedback (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  install_id  TEXT NOT NULL,
  version     TEXT NOT NULL DEFAULT '',
  country     TEXT NOT NULL DEFAULT 'XX',
  rating      INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
  text        TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL              -- ISO timestamp
);
CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at);

-- Feedback written in Settings: a problem, an idea or something else.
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

-- Settings the dashboard changes. 'replay': how many times everyone was asked
-- to see the New Year show again. (The Worker also makes this table itself.)
CREATE TABLE IF NOT EXISTS settings (
  key         TEXT PRIMARY KEY,
  value       TEXT NOT NULL
);
