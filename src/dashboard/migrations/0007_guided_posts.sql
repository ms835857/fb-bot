CREATE TABLE guided_group_posts (
 id INTEGER PRIMARY KEY,
 draft_id INTEGER NOT NULL REFERENCES drafts(id),
 group_id INTEGER NOT NULL REFERENCES groups(id),
 body TEXT NOT NULL,
 outcome TEXT NOT NULL CHECK(outcome IN ('published','pending')),
 confirmed_at REAL NOT NULL
);
CREATE INDEX guided_group_posts_recent ON guided_group_posts(confirmed_at DESC);
