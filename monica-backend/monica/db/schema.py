"""SQLite schema — 8 tables for Monica."""

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL DEFAULT 'default',
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    timestamp TEXT NOT NULL DEFAULT (datetime('now')),
    turn_number INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS persona_snapshot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    persona_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS mood_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    warmth REAL NOT NULL DEFAULT 30.0,
    fatigue REAL NOT NULL DEFAULT 20.0,
    softness REAL NOT NULL DEFAULT 35.0,
    distance REAL NOT NULL DEFAULT 65.0,
    jealous_tension REAL NOT NULL DEFAULT 0.0,
    sadness REAL NOT NULL DEFAULT 10.0,
    calmness REAL NOT NULL DEFAULT 70.0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS short_term_context (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    context_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    importance INTEGER NOT NULL DEFAULT 5,
    summary TEXT NOT NULL DEFAULT '',
    related_message_ids TEXT NOT NULL DEFAULT '[]',
    emotion_weight REAL NOT NULL DEFAULT 0.5,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    possible_followup TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS long_term_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    source_turn_ids TEXT NOT NULL DEFAULT '[]',
    confidence REAL NOT NULL DEFAULT 0.7,
    emotional_weight REAL NOT NULL DEFAULT 0.5,
    last_used_at TEXT NOT NULL DEFAULT (datetime('now')),
    decay_score REAL NOT NULL DEFAULT 1.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS relationship_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    closeness REAL NOT NULL DEFAULT 5.0,
    trust REAL NOT NULL DEFAULT 5.0,
    possessiveness REAL NOT NULL DEFAULT 0.0,
    guardedness REAL NOT NULL DEFAULT 60.0,
    dependency REAL NOT NULL DEFAULT 0.0,
    stage TEXT NOT NULL DEFAULT 'polite_distant',
    residue TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settlement_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_number INTEGER NOT NULL,
    settlement_type TEXT NOT NULL CHECK(settlement_type IN ('light', 'heavy')),
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS daily_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL UNIQUE,
    is_workday INTEGER NOT NULL DEFAULT 1,
    schedule_json TEXT NOT NULL DEFAULT '[]',
    important_events_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_daily_schedules_date ON daily_schedules(date);

CREATE TABLE IF NOT EXISTS user_impression (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    impression_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS narrative_state (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    script_name TEXT NOT NULL DEFAULT 'canvas',
    current_beat INTEGER NOT NULL DEFAULT 0,
    triggered_beats TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS game_clock (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    game_time TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    total_days INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Ensure singleton rows exist for mood, context, relationship, narrative, game_clock
INSERT OR IGNORE INTO mood_state (id) VALUES (1);
INSERT OR IGNORE INTO short_term_context (id, context_json) VALUES (1, '{}');
INSERT OR IGNORE INTO relationship_state (id) VALUES (1);
INSERT OR IGNORE INTO user_impression (id, impression_json) VALUES (1, '{}');
INSERT OR IGNORE INTO narrative_state (id) VALUES (1);
INSERT OR IGNORE INTO game_clock (id) VALUES (1);
"""
