CREATE TABLE IF NOT EXISTS render_runs (
    id INTEGER PRIMARY KEY,
    pack_id TEXT NOT NULL UNIQUE,
    scene_plan_json TEXT NOT NULL,
    scene_plan_hash TEXT NOT NULL,
    models_json TEXT NOT NULL,
    pack_path TEXT NOT NULL,
    lint_json TEXT NOT NULL,
    rating INTEGER CHECK (rating BETWEEN 1 AND 5),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_render_runs_created ON render_runs(created_at DESC);

-- Keep artifact ratings within the range used by the Content Studio.
