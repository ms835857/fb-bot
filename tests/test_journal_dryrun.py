import sqlite3
from unittest.mock import patch

import pytest
from src.dashboard.__main__ import Dashboard
from src.dashboard.guided_posts import prepare


def test_group_dry_run_and_immutable_journal(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path))
    monkeypatch.setenv('RUNE_CREDENTIALS', 'memory')
    app = Dashboard(tmp_path / 'db')
    app.group({'name':'Drivers','url':'https://facebook.com/groups/123','rules':'Be helpful'})
    post = app.add_draft({'topic':'Lane','body':'Plan your route'})
    app.update_draft(post, {'action':'approve','body':'Plan your route','group':1})
    with app.connect() as db:
        db.execute('UPDATE settings SET dry_run_mode=1')
    with patch.object(app.browser_manager, 'open') as browser:
        assert prepare(app, {'draft_id':post})['dry_run']
        browser.assert_not_called()
    with app.connect() as db:
        assert db.execute('SELECT count(*) FROM dry_run_audit').fetchone()[0] == 1
        db.execute('UPDATE settings SET dry_run_mode=0')
    app.update_draft(post, {'action':'published','post_url':''})
    with app.connect() as db:
        assert db.execute('SELECT platform FROM post_journal').fetchone()[0] == 'facebook_group'
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('DELETE FROM post_journal')


def test_instagram_dry_run_preserves_queue_and_slot(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path))
    monkeypatch.setenv('RUNE_CREDENTIALS', 'memory')
    app = Dashboard(tmp_path / 'db')
    ig = app.instagram
    ig.token = 'fixture'
    filename = 'a'*32 + '.mp4'
    ig.media.mkdir(exist_ok=True)
    (ig.media / filename).write_bytes(b'fixture')
    with app.connect() as db:
        db.execute('UPDATE settings SET automation_master=1,dry_run_mode=1')
        post = db.execute("INSERT INTO ig_posts(topic,audience,script,caption,audio,media) VALUES('x','x','','caption','',?)", (filename,)).lastrowid
    ig.edit(post, {'action':'approve','caption':'caption'})
    with patch('src.dashboard.instagram.meta') as api:
        assert ig.publish(post)['dry_run']
        api.assert_not_called()
    with app.connect() as db:
        assert db.execute('SELECT last_day FROM ig_settings').fetchone()[0] is None
        assert db.execute('SELECT state FROM ig_posts').fetchone()[0] == 'approved'
        assert db.execute('SELECT count(*) FROM publication_attempts').fetchone()[0] == 0
