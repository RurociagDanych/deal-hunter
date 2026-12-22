"""SQLite schema DDL for the deal-hunter storage layer."""

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS listings (
    profile_id TEXT NOT NULL,
    source TEXT NOT NULL,
    id TEXT NOT NULL,
    title TEXT NOT NULL,
    price REAL,
    currency TEXT NOT NULL DEFAULT 'PLN',
    location TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    images_json TEXT NOT NULL DEFAULT '[]',
    is_business INTEGER,
    condition TEXT,
    raw_params_json TEXT NOT NULL DEFAULT '{}',
    details_fetched INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    previous_price REAL,
    PRIMARY KEY (profile_id, source, id)
);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL,
    source TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    price REAL NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_price_history_key
    ON price_history (profile_id, source, listing_id, recorded_at);

CREATE TABLE IF NOT EXISTS analysis_results (
    profile_id TEXT NOT NULL,
    source TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    analyzed_hash TEXT NOT NULL,
    score INTEGER NOT NULL,
    rejected INTEGER NOT NULL,
    reject_reasons_json TEXT NOT NULL DEFAULT '[]',
    matched_positives_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    score_breakdown_json TEXT NOT NULL DEFAULT '{}',
    vision_note TEXT,
    analyzed_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, source, listing_id)
);

CREATE TABLE IF NOT EXISTS vision_reviews (
    profile_id TEXT NOT NULL,
    source TEXT NOT NULL,
    listing_id TEXT NOT NULL,
    condition_grade TEXT NOT NULL,
    reject INTEGER NOT NULL,
    reject_reason TEXT,
    summary TEXT NOT NULL DEFAULT '',
    detected_issues_json TEXT NOT NULL DEFAULT '[]',
    verified_specs TEXT NOT NULL DEFAULT '',
    images_hash TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, source, listing_id)
);
"""
