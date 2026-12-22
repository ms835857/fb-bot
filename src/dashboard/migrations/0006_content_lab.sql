CREATE TABLE ideas (
 idea_id INTEGER PRIMARY KEY, niche TEXT NOT NULL, title TEXT NOT NULL,
 hook TEXT NOT NULL, angle TEXT NOT NULL, rating INTEGER CHECK(rating BETWEEN 1 AND 5),
 status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','archived')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE groups ADD COLUMN audience TEXT NOT NULL DEFAULT '';
ALTER TABLE groups ADD COLUMN tone TEXT NOT NULL DEFAULT 'Conversational and helpful';
ALTER TABLE drafts ADD COLUMN idea_id INTEGER REFERENCES ideas(idea_id);
ALTER TABLE drafts ADD COLUMN visual_prompt TEXT;
ALTER TABLE ig_posts ADD COLUMN idea_id INTEGER REFERENCES ideas(idea_id);
ALTER TABLE ig_posts ADD COLUMN blueprint_json TEXT;
