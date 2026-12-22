"""Guided Facebook group handoff keeps operator confirmation and pacing history consistent."""
from unittest.mock import patch

import pytest

from src.dashboard.guided_posts import prepare


def test_guided_handoff_requires_approval_and_records_once(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path))
    monkeypatch.setenv('RUNE_CREDENTIALS', 'memory')
    from src.dashboard.__main__ import Dashboard
    app = Dashboard(tmp_path / 'dispatch.sqlite')
    app.group({'name':'Drivers','url':'https://www.facebook.com/groups/123','rules':'No promotional links',
               'audience':'US drivers','tone':'Helpful'})
    first = app.add_draft({'topic':'Planning','body':'Choose a lane early.'})
    with patch.object(app.browser_manager, 'open', return_value={'state':'ACTIVE'}) as browser:
        with pytest.raises(ValueError, match='Approve'):
            prepare(app, {'draft_id':first})
        browser.assert_not_called()
        app.update_draft(first, {'action':'approve','body':'Choose a lane early.','group':1})
        result = prepare(app, {'draft_id':first})
        assert result['body'] == 'Choose a lane early.' and result['group'] == 'Drivers'
        browser.assert_called_once_with('facebook','https://www.facebook.com/groups/123/')
        app.update_draft(first, {'action':'pending','post_url':''})
        app.update_draft(first, {'action':'published','post_url':''})
        with app.connect() as db:
            assert tuple(db.execute('SELECT outcome,count(*) FROM guided_group_posts').fetchone()) == ('published',1)
        second = app.add_draft({'topic':'Another lane','body':'Choose a lane early.'})
        app.update_draft(second, {'action':'approve','body':'Choose a lane early.','group':1})
        warning = prepare(app, {'draft_id':second})
        assert len(warning['warnings']) == 2
        with app.connect() as db:
            db.execute("UPDATE drafts SET body='Changed' WHERE id=?", (second,))
        with pytest.raises(ValueError, match='APPROVAL_HASH_MISMATCH'):
            prepare(app, {'draft_id':second})
