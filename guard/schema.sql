PRAGMA foreign_keys = ON;
CREATE TABLE frames(
  id TEXT PRIMARY KEY,            -- 'D2-111042' = drone 2 at 11:10:42; typed frames 'S-07'
  mode TEXT NOT NULL CHECK(mode IN ('real','simulated')),
  drone TEXT NOT NULL, clip TEXT, frame_no INTEGER,
  t TEXT NOT NULL,                -- local time, ISO: 2018-03-07T11:10:42
  image TEXT,                     -- 'frames/D2-111042.avif', NULL for typed frames
  H TEXT,                         -- JSON 3x3, picture -> site picture; NULL = not placed on the map
  usable INTEGER NOT NULL,        -- 0 = on the ground / sky / not placed
  summary TEXT NOT NULL,          -- one line for people to read
  described_by TEXT NOT NULL CHECK(described_by IN ('ai','template','typed')),
  telemetry TEXT                  -- JSON of the telemetry record closest in time
);
CREATE INDEX frames_t ON frames(mode, t);
CREATE TABLE sightings(
  id INTEGER PRIMARY KEY, frame_id TEXT NOT NULL REFERENCES frames(id),
  kind TEXT NOT NULL,             -- person | car | truck | bus | fire | smoke | animal | object | other; never overwritten
  described_kind TEXT,            -- what the description says it really is, e.g. 'object' for the hydrant; NULL = no description
  zone TEXT, x1 REAL, y1 REAL, x2 REAL, y2 REAL, score REAL,
  site_x REAL, site_y REAL,       -- ground point on the site picture
  colour TEXT, detail TEXT, doing TEXT,   -- from the description step, e.g. 'blue', 'Ford F150 pickup', 'parked'
  source TEXT NOT NULL            -- detector | ai | typed
);
CREATE INDEX sightings_frame ON sightings(frame_id);
CREATE INDEX sightings_kind ON sightings(kind, zone);
CREATE TABLE visible(             -- could this place really be watched in this picture?
  frame_id TEXT NOT NULL REFERENCES frames(id), zone TEXT NOT NULL,
  share REAL NOT NULL, person_px REAL, people_ok INTEGER NOT NULL, vehicles_ok INTEGER NOT NULL,
  PRIMARY KEY(frame_id, zone)
);
CREATE TABLE stays(               -- something that stayed: a car on one spot, people in one zone
  id INTEGER PRIMARY KEY, mode TEXT NOT NULL, kind TEXT NOT NULL, zone TEXT NOT NULL,
  t_from TEXT NOT NULL, t_to TEXT NOT NULL, site_x REAL, site_y REAL,
  people_median REAL, frames_seen INTEGER, frames_covered INTEGER, description TEXT
);
CREATE TABLE alerts(
  id TEXT PRIMARY KEY, mode TEXT NOT NULL, rule TEXT NOT NULL,
  category TEXT NOT NULL CHECK(category IN ('security','safety','drone')),
  severity TEXT NOT NULL CHECK(severity IN ('info','warning','urgent')),
  zone TEXT, raised_at TEXT NOT NULL, t_from TEXT NOT NULL, t_to TEXT NOT NULL,
  text TEXT NOT NULL,             -- 'Person loitering at main gate, 00:01.'
  frame_id TEXT NOT NULL REFERENCES frames(id), stay_id INTEGER REFERENCES stays(id), x REAL, y REAL,
  status TEXT NOT NULL CHECK(status IN ('checking','send','stop','cant_tell')),
  what_i_see TEXT, reason TEXT, settle TEXT, action TEXT, action_note TEXT,
  runs TEXT, agreed INTEGER, seconds REAL, cost_usd REAL
);
CREATE TABLE steps(               -- what the second look did, shown on the page
  alert_id TEXT NOT NULL REFERENCES alerts(id), run INTEGER NOT NULL, n INTEGER NOT NULL,
  tool TEXT NOT NULL, input TEXT NOT NULL, result TEXT, image TEXT, PRIMARY KEY(alert_id, run, n)
);
CREATE TABLE ai_calls(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, purpose TEXT NOT NULL, ref TEXT, model TEXT NOT NULL,
  input_tokens INTEGER, output_tokens INTEGER, cache_read INTEGER, cache_write INTEGER,
  cost_usd REAL NOT NULL, seconds REAL, stop_reason TEXT, error TEXT
);
CREATE VIRTUAL TABLE frames_fts USING fts5(frame_id UNINDEXED, words, tokenize='porter unicode61');
