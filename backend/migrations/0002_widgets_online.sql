-- Adds widget usage and "online now" to an existing database (run once).
ALTER TABLE installs ADD COLUMN last_online TEXT;
ALTER TABLE installs ADD COLUMN widgets TEXT;
CREATE INDEX IF NOT EXISTS idx_installs_online ON installs(last_online);
