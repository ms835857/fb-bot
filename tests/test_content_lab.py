from unittest.mock import patch

import pytest

from src.dashboard.__main__ import Dashboard
from src.dashboard.content_lab import ContentLab
from src.dashboard.prompt_compiler.packs import Packs
from test_prompt_compiler import make_plan


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path))
    monkeypatch.setenv('RUNE_CREDENTIALS', 'memory')
    app = Dashboard(tmp_path / 'test.sqlite')
    app.ai_connection = ('gemini', 'fixture')
    service = ContentLab(app)
    service.act(dict(action='create', niche='Trucking', title='Planning', hook='Plan your week', angle='Prepare ahead'))
    app.group(dict(name='Drivers', url='https://www.facebook.com/groups/123', rules='No promotion',
                   audience='US owner operators', tone='Friendly'))
    return service


def test_group_required_before_ai_and_context_persisted(lab):
    with patch.object(lab.app, 'request_json') as ai:
        with pytest.raises(ValueError, match='group'):
            lab.act(dict(action='facebook', idea_id=1))
        ai.assert_not_called()
    with patch.object(lab.app, 'request_json', return_value=dict(body='Plan ahead.', visual_prompt='Truck on a highway.')) as ai:
        result = lab.act(dict(action='facebook', idea_id=1, group_id=1))
        group = ai.call_args.args[1]['group']
        assert (group['rules'], group['audience'], group['tone']) == ('No promotion', 'US owner operators', 'Friendly')
    restarted = Dashboard(lab.app.path)
    draft = restarted.snapshot()['drafts'][0]
    assert draft['idea_id'] == 1 and draft['suggestion'] == 1
    assert draft['status'] == 'review' and draft['visual_prompt'] == 'Truck on a highway.'


def test_one_idea_spawns_independent_reel_and_group_drafts(lab):
    plan = make_plan(first_comment='What helps you plan?')
    with patch.object(Packs, 'plan', return_value=plan):
        reel = lab.act(dict(action='instagram', idea_id=1))
    with patch.object(lab.app, 'request_json', return_value=dict(body='Group conversation', visual_prompt='Truck checklist')):
        lab.act(dict(action='facebook', idea_id=1, group_id=1))
        lab.act(dict(action='facebook', idea_id=1, group_id=1))
    with lab.app.connect() as db:
        post = db.execute('SELECT * FROM ig_posts').fetchone()
        assert post['state'] == 'draft' and post['media'] is None
        assert post['idea_id'] == 1 and 'first_comment' in post['blueprint_json']
        assert db.execute('SELECT count(*) FROM drafts WHERE idea_id=1').fetchone()[0] == 2
    lab.act(dict(action='rate', idea_id=1, rating=5))
    lab.act(dict(action='archive', idea_id=1))
    assert lab.index()['ideas'][0]['rating'] == 5
    with pytest.raises(ValueError, match='open idea'):
        lab.act(dict(action='instagram', idea_id=1))
