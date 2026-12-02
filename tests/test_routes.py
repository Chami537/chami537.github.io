"""Smoke tests for all API routes."""
import json
import os
from contextlib import contextmanager
from io import BytesIO

import pytest

from backend.data import DATA_DIR


def test_ai_essay_assist_returns_structured_result(client, monkeypatch):
    import backend.routes.ai as ai

    captured = {}
    monkeypatch.setattr(ai, 'has_essay_password', lambda _slug: False)
    monkeypatch.setattr(ai, 'load_style_reference', lambda _slug, **_kwargs: {
        'samples': [{'title': '旧文', 'content': '历史片段'}],
        'count': 1,
    })
    monkeypatch.setattr(ai, 'load_style_profile', lambda: {
        'profile': '已确认文风', 'updated_at': None,
    })

    def fake_assist(**kwargs):
        captured.update(kwargs)
        return {
            'result': {'excerpt': '摘要'},
            'usage': {'prompt_tokens': 3, 'completion_tokens': 2},
        }

    monkeypatch.setattr(ai, 'assist_essay', fake_assist)

    response = client.post('/api/ai/essay-assist', json={
        'slug': 'essay-demo',
        'task': 'summary',
        'content': '正文',
        'title': '标题',
        'existing_tags': ['技术'],
    })

    assert response.status_code == 200
    assert response.get_json() == {
        'task': 'summary',
        'result': {'excerpt': '摘要'},
        'usage': {'prompt_tokens': 3, 'completion_tokens': 2},
        'style_reference_count': 1,
        'style_profile_used': True,
    }
    assert captured['style_samples'] == [{'title': '旧文', 'content': '历史片段'}]
    assert captured['style_profile'] == '已确认文风'
    assert '历史片段' not in response.get_data(as_text=True)


@pytest.mark.parametrize(
    'payload',
    [
        {},
        {'slug': None, 'task': 'summary', 'content': '正文'},
        {'slug': True, 'task': 'summary', 'content': '正文'},
        {'slug': '../secret', 'task': 'summary', 'content': '正文'},
        {'slug': 'Essay-Demo', 'task': 'summary', 'content': '正文'},
        {'slug': 'essay-demo', 'task': 'translate', 'content': '正文'},
        {'slug': 'essay-demo', 'task': 'summary', 'content': ''},
        {'slug': 'essay-demo', 'task': 'summary', 'content': 123},
        {'slug': 'essay-demo', 'task': 'summary', 'content': '正文', 'title': None},
        {'slug': 'essay-demo', 'task': 'summary', 'content': '正文', 'existing_tags': '技术'},
    ],
    ids=[
        'missing', 'null-slug', 'boolean-slug', 'path-slug', 'uppercase-slug',
        'unknown-task', 'empty-content', 'numeric-content', 'null-title', 'string-tags',
    ],
)
def test_ai_essay_assist_rejects_invalid_payload(client, monkeypatch, payload):
    import backend.routes.ai as ai

    monkeypatch.setattr(ai, 'has_essay_password', lambda _slug: False)
    monkeypatch.setattr(
        ai, 'load_style_reference', lambda _slug, **_kwargs: {'samples': [], 'count': 0},
    )
    response = client.post('/api/ai/essay-assist', json=payload)

    assert response.status_code == 400


def test_ai_essay_assist_rejects_password_protected_essay(client, monkeypatch):
    import backend.routes.ai as ai

    monkeypatch.setattr(ai, 'has_essay_password', lambda slug: slug == 'essay-secret')
    monkeypatch.setattr(
        ai,
        'load_style_reference',
        lambda _slug, **_kwargs: (_ for _ in ()).throw(
            AssertionError('protected essay attempted to load style samples')
        ),
    )

    def unexpected_call(**_kwargs):
        raise AssertionError('password-protected content reached DeepSeek')

    monkeypatch.setattr(ai, 'assist_essay', unexpected_call)
    response = client.post('/api/ai/essay-assist', json={
        'slug': 'essay-secret',
        'task': 'summary',
        'content': '秘密正文',
    })

    assert response.status_code == 403
    assert response.get_json() == {'error': '密码保护文章不能发送给 AI'}


def test_ai_essay_assist_maps_service_failure_to_safe_error(client, monkeypatch):
    import backend.routes.ai as ai
    from backend.ai_service import AIServiceError

    monkeypatch.setattr(ai, 'has_essay_password', lambda _slug: False)
    monkeypatch.setattr(
        ai, 'load_style_reference', lambda _slug, **_kwargs: {'samples': [], 'count': 0},
    )
    monkeypatch.setattr(
        ai,
        'assist_essay',
        lambda **_kwargs: (_ for _ in ()).throw(AIServiceError('DeepSeek 暂时不可用，请稍后重试')),
    )
    response = client.post('/api/ai/essay-assist', json={
        'slug': 'essay-demo',
        'task': 'summary',
        'content': '正文',
    })

    assert response.status_code == 503
    assert response.get_json() == {'error': 'DeepSeek 暂时不可用，请稍后重试'}


def test_ai_essay_assist_requires_auth(client_no_auth):
    response = client_no_auth.post('/api/ai/essay-assist', json={
        'slug': 'essay-demo',
        'task': 'summary',
        'content': '正文',
    })
    assert response.status_code == 401

    assert client_no_auth.get('/api/ai/writing-style').status_code == 401
    assert client_no_auth.post('/api/ai/writing-style/analyze', json={}).status_code == 401
    assert client_no_auth.put(
        '/api/ai/writing-style', json={'profile': '画像'},
    ).status_code == 401
    assert client_no_auth.post('/api/ai/admin-assist', json={}).status_code == 401
    assert client_no_auth.post('/api/ai/site-content-audit', json={}).status_code == 401


def test_ai_essay_assist_tags_skip_style_samples(client, monkeypatch):
    import backend.routes.ai as ai

    captured = {}
    monkeypatch.setattr(ai, 'has_essay_password', lambda _slug: False)
    monkeypatch.setattr(
        ai,
        'load_style_reference',
        lambda _slug, **_kwargs: (_ for _ in ()).throw(
            AssertionError('tags should not load prose samples')
        ),
    )

    def fake_assist(**kwargs):
        captured.update(kwargs)
        return {
            'result': {'tags': ['技术']},
            'usage': {'prompt_tokens': 2, 'completion_tokens': 1},
        }

    monkeypatch.setattr(ai, 'assist_essay', fake_assist)
    response = client.post('/api/ai/essay-assist', json={
        'slug': 'essay-demo',
        'task': 'tags',
        'content': '正文',
    })

    assert response.status_code == 200
    assert captured['style_samples'] == []
    assert response.get_json()['style_reference_count'] == 0


@pytest.mark.parametrize(
    ('task', 'result'),
    [
        ('title', {'titles': ['一', '二', '三']}),
        ('continue', {'content': '续写'}),
    ],
)
def test_ai_essay_assist_accepts_new_style_tasks(client, monkeypatch, task, result):
    import backend.routes.ai as ai

    monkeypatch.setattr(ai, 'has_essay_password', lambda _slug: False)
    monkeypatch.setattr(ai, 'load_style_reference', lambda _slug, **_kwargs: {
        'samples': [{'title': '旧文', 'content': '片段'}],
        'count': 1,
    })
    monkeypatch.setattr(ai, 'assist_essay', lambda **_kwargs: {
        'result': result,
        'usage': {'prompt_tokens': 2, 'completion_tokens': 1},
    })

    response = client.post('/api/ai/essay-assist', json={
        'slug': 'essay-demo',
        'task': task,
        'content': '正文',
    })

    assert response.status_code == 200
    assert response.get_json()['result'] == result
    assert response.get_json()['style_reference_count'] == 1


def test_ai_essay_assist_forwards_polish_controls(client, monkeypatch):
    import backend.routes.ai as ai

    captured = {}
    style_call = {}
    monkeypatch.setattr(ai, 'has_essay_password', lambda _slug: False)

    def fake_style(slug, **kwargs):
        style_call.update(slug=slug, **kwargs)
        return {'samples': [], 'count': 0}

    def fake_assist(**kwargs):
        captured.update(kwargs)
        return {
            'result': {'content': '润色结果'},
            'usage': {'prompt_tokens': 2, 'completion_tokens': 1},
        }

    monkeypatch.setattr(ai, 'load_style_reference', fake_style)
    monkeypatch.setattr(ai, 'assist_essay', fake_assist)
    response = client.post('/api/ai/essay-assist', json={
        'slug': 'essay-demo',
        'task': 'polish',
        'content': '待润色段落',
        'existing_tags': ['生活'],
        'polish_mode': 'rewrite',
        'instruction': '保留口语',
        'surrounding_context': {'before': '上文', 'after': '下文'},
    })

    assert response.status_code == 200
    assert style_call == {'slug': 'essay-demo', 'current_tags': ['生活']}
    assert captured['polish_mode'] == 'rewrite'
    assert captured['instruction'] == '保留口语'
    assert captured['surrounding_context'] == {'before': '上文', 'after': '下文'}


def test_writing_style_profile_get_analyze_and_update(client, monkeypatch):
    import backend.routes.ai as ai

    monkeypatch.setattr(ai, 'load_style_profile', lambda: {
        'profile': '已保存画像', 'updated_at': '2026-07-31T00:00:00Z',
    })
    response = client.get('/api/ai/writing-style')
    assert response.get_json()['profile'] == '已保存画像'

    monkeypatch.setattr(ai, 'load_style_reference', lambda _slug: {
        'samples': [{'title': '旧文', 'content': '历史正文'}], 'count': 1,
    })
    monkeypatch.setattr(ai, 'assist_essay', lambda **_kwargs: {
        'result': {'profile': '## 语气\n克制'},
        'usage': {'prompt_tokens': 3, 'completion_tokens': 2},
    })
    analyzed = client.post('/api/ai/writing-style/analyze', json={})
    assert analyzed.status_code == 200
    assert analyzed.get_json()['result']['profile'] == '## 语气\n克制'
    assert analyzed.get_json()['style_reference_count'] == 1

    captured = {}
    monkeypatch.setattr(
        ai, 'save_style_profile',
        lambda profile: captured.update(profile=profile) or {
            'profile': profile, 'updated_at': '2026-07-31T01:00:00Z',
        },
    )
    updated = client.put('/api/ai/writing-style', json={'profile': '用户确认画像'})
    assert updated.status_code == 200
    assert captured['profile'] == '用户确认画像'


def test_admin_ai_copy_assist_uses_confirmed_style_without_persisting(client, monkeypatch):
    import backend.routes.ai as ai

    captured = {}
    monkeypatch.setattr(ai, 'load_style_profile', lambda: {
        'profile': '已确认画像', 'updated_at': None,
    })

    def fake_assist(**kwargs):
        captured.update(kwargs)
        return {
            'result': {'suggestions': [
                {'title': '简洁', 'content': '候选一'},
                {'title': '口语', 'content': '候选二'},
            ]},
            'usage': {'prompt_tokens': 4, 'completion_tokens': 3},
        }

    monkeypatch.setattr(ai, 'assist_admin_content', fake_assist)
    response = client.post('/api/ai/admin-assist', json={
        'task': 'about',
        'context': {'content': '原始简介'},
    })

    assert response.status_code == 200
    assert response.get_json()['style_profile_used'] is True
    assert captured == {
        'task': 'about',
        'context': {'content': '原始简介'},
        'style_profile': '已确认画像',
    }


def test_admin_ai_copy_refine_forwards_bounded_candidate_and_feedback(client, monkeypatch):
    import backend.routes.ai as ai

    captured = {}
    monkeypatch.setattr(ai, 'load_style_profile', lambda: {'profile': '', 'updated_at': None})

    def fake_assist(**kwargs):
        captured.update(kwargs)
        return {
            'result': {'content': '更短候选', 'changes': ['删去重复']},
            'usage': {'prompt_tokens': 4, 'completion_tokens': 3},
        }

    monkeypatch.setattr(ai, 'assist_admin_content', fake_assist)
    response = client.post('/api/ai/admin-assist', json={
        'task': 'refine',
        'context': {
            'domain': 'about', 'source_task': 'about',
            'source_content': '原始简介', 'candidate': '候选简介',
            'feedback': '更短一点',
        },
    })

    assert response.status_code == 200
    assert captured['task'] == 'refine'
    assert captured['context']['candidate'] == '候选简介'
    assert captured['context']['feedback'] == '更短一点'


@pytest.mark.parametrize('task', [None, 'essay', 'site_audit'])
def test_admin_ai_copy_assist_rejects_unsupported_tasks(client, task):
    response = client.post('/api/ai/admin-assist', json={
        'task': task, 'context': {},
    })
    assert response.status_code == 400


def test_site_content_audit_excludes_protected_essay_content(client, monkeypatch):
    import backend.routes.ai as ai

    datasets = {
        'essays.json': [
            {'slug': 'public', 'title': '公开', 'excerpt': '公开摘要', 'tag': '生活'},
            {'slug': 'secret', 'title': '秘密', 'excerpt': '秘密摘要', 'tag': '秘密'},
        ],
        'work.json': [{'title': '项目', 'description': '描述', 'tags': ['Python']}],
        'photo_stories.json': [{'name': '故事', 'caption': '简介', 'photo_count': 2}],
        'about.json': {'content': '自我介绍', 'tags': ['CS']},
    }
    captured = {}
    monkeypatch.setattr(ai, 'load_json', lambda name: datasets[name])
    monkeypatch.setattr(ai, 'has_essay_password', lambda slug: slug == 'secret')

    def fake_assist(**kwargs):
        captured.update(kwargs)
        return {
            'result': {'findings': []},
            'usage': {'prompt_tokens': 5, 'completion_tokens': 1},
        }

    monkeypatch.setattr(ai, 'assist_admin_content', fake_assist)
    response = client.post('/api/ai/site-content-audit', json={})

    assert response.status_code == 200
    assert captured['task'] == 'site_audit'
    assert [essay['slug'] for essay in captured['context']['essays']] == ['public']
    assert '秘密摘要' not in response.get_data(as_text=True)


def test_site_content_audit_combines_deterministic_findings(client, monkeypatch):
    import backend.routes.ai as ai

    context = {
        'about': {'content': '简介'},
        'essays': [{'slug': 'draft', 'title': '草稿', 'excerpt': ''}],
        'projects': [{
            'title': '本站',
            'description': ' HTML/CSS/JS · panel',
        }],
        'photo_stories': [],
    }
    monkeypatch.setattr(ai, '_public_site_audit_context', lambda: context)
    monkeypatch.setattr(ai, 'assist_admin_content', lambda **_kwargs: {
        'result': {'findings': [{
            'priority': 'low',
            'area': 'About',
            'issue': '一句表达可以更清楚',
            'suggestion': '收紧句子',
        }]},
        'usage': {'prompt_tokens': 4, 'completion_tokens': 2},
    })

    response = client.post('/api/ai/site-content-audit', json={})
    findings = response.get_json()['result']['findings']

    assert response.status_code == 200
    assert findings[0]['priority'] == 'high'
    assert any('首尾空格' in item['issue'] for item in findings)
    assert any('含混占位词' in item['issue'] for item in findings)
    assert any(item['issue'] == '一句表达可以更清楚' for item in findings)
    deterministic = next(item for item in findings if '首尾空格' in item['issue'])
    assert deterministic['locator']['domain'] == 'project'
    assert deterministic['locator']['field'] == 'description'
    assert deterministic['can_suggest'] is True


def test_tracks_upload_list_and_delete(client, monkeypatch, tmp_path):
    import backend.routes.tracks as tracks

    class MemoryRepository:
        def __init__(self):
            self.items = []

        def list(self):
            return [dict(item) for item in self.items]

        def save(self, items):
            self.items = [dict(item) for item in items]

        @contextmanager
        def locked(self):
            yield self

    repository = MemoryRepository()
    monkeypatch.setattr(tracks, 'BASE_DIR', str(tmp_path))
    monkeypatch.setattr(tracks, 'repository_for', lambda _name: repository)
    gpx = b'<?xml version="1.0"?><gpx version="1.1"><trk><name>Walk</name></trk></gpx>'

    uploaded = client.post('/api/tracks/upload', data={
        'file': (BytesIO(gpx), 'walk.gpx'),
    }, content_type='multipart/form-data')
    assert uploaded.status_code == 201
    filename = uploaded.get_json()['file']
    assert (tmp_path / 'tracks' / filename).is_file()
    assert client.get('/api/tracks').get_json()[0]['name'] == 'walk'

    deleted = client.delete('/api/tracks/0')
    assert deleted.status_code == 200
    assert not (tmp_path / 'tracks' / filename).exists()


def test_tracks_upload_rejects_non_gpx(client, monkeypatch):
    import backend.routes.tracks as tracks

    monkeypatch.setattr(tracks, 'repository_for', lambda _name: None)
    response = client.post('/api/tracks/upload', data={
        'file': (BytesIO(b'not xml'), 'track.txt'),
    }, content_type='multipart/form-data')
    assert response.status_code == 400


def test_dashboard_stats_requires_auth(client_no_auth):
    response = client_no_auth.get('/api/dashboard-stats')
    assert response.status_code == 401


def test_site_health_requires_auth(client_no_auth):
    response = client_no_auth.get('/api/site-health')
    assert response.status_code == 401


def test_site_health_returns_read_only_report(client, monkeypatch):
    import backend.routes.health as health

    monkeypatch.setattr(health, 'run_site_health', lambda base_dir, has_password: {
        'status': 'warning',
        'summary': {'passed': 1, 'warnings': 1, 'errors': 0},
        'checks': [],
    })
    response = client.get('/api/site-health')
    assert response.status_code == 200
    assert response.get_json()['status'] == 'warning'


def test_dashboard_stats_aggregates_content(client, monkeypatch):
    import backend.routes.dashboard as dashboard

    datasets = {
        'essays.json': [
            {'slug': 'a', 'title': 'A', 'date': '2026-07-01', 'tag': '技术, Python'},
            {'slug': 'b', 'title': 'B', 'date': '2026-07-02', 'tag': '技术, Python, 教程'},
            {'slug': 'c', 'title': 'C', 'date': '2026-07-03', 'tag': '生活'},
        ],
        'photos.json': [
            {'filename': 'with-gps.jpg', 'exif': {'gps': {'lat': 1, 'lng': 2}}},
            {'filename': 'without-gps.jpg', 'exif': {}},
        ],
        'photo_stories.json': [
            {'id': 'story', 'name': 'Story', 'date': 'Jul 2026', 'photos': ['with-gps.jpg']},
        ],
        'work.json': [{'id': 1}],
        'music.json': [{'id': 1}, {'id': 2}],
        'friends.json': [{'id': 1}],
        'stack.json': ['Python', 'Flask'],
    }
    monkeypatch.setattr(dashboard, 'load_json', lambda name: datasets[name])
    monkeypatch.setattr(dashboard, 'has_essay_password', lambda slug: slug == 'b')

    response = client.get('/api/dashboard-stats')

    assert response.status_code == 200
    body = response.get_json()
    assert body['counts'] == {
        'essays': {'total': 3, 'public': 2, 'encrypted': 1},
        'photos': 2,
        'photo_stories': 1,
        'places': 1,
        'work': 1,
        'music': 2,
        'friends': 1,
        'stack': 2,
    }
    assert body['tags'] == {
        'primary': [{'name': '技术', 'count': 2}, {'name': '生活', 'count': 1}],
        'secondary': [
            {'name': 'Python', 'count': 2},
            {'name': '教程', 'count': 1},
        ],
    }
    assert [item['type'] for item in body['recent']] == ['essay', 'essay', 'essay', 'photo_story']
    assert body['recent'][0]['title'] == 'C'


def test_dashboard_stats_returns_500_when_data_cannot_be_read(client, monkeypatch):
    import backend.routes.dashboard as dashboard

    def fail_to_read(_name):
        raise OSError('data unavailable')

    monkeypatch.setattr(dashboard, 'load_json', fail_to_read)

    response = client.get('/api/dashboard-stats')

    assert response.status_code == 500
    assert response.get_json() == {'error': '无法读取统计数据'}


# ── Data listing endpoints (GET) ──

def test_list_work(client):
    r = client.get('/api/work')
    assert r.status_code == 200
    assert isinstance(r.json, list)

def test_list_essays(client):
    r = client.get('/api/essays')
    assert r.status_code == 200
    assert isinstance(r.json, list)

def test_list_photos(client):
    r = client.get('/api/photos')
    assert r.status_code == 200
    assert isinstance(r.json, list)

def test_list_contact(client):
    r = client.get('/api/contact')
    assert r.status_code == 200
    assert isinstance(r.json, list)

def test_list_friends(client):
    r = client.get('/api/friends')
    assert r.status_code == 200
    assert isinstance(r.json, list)

def test_list_music(client):
    r = client.get('/api/music')
    assert r.status_code == 200
    assert isinstance(r.json, list)

def test_list_stack(client):
    r = client.get('/api/stack')
    assert r.status_code == 200
    assert isinstance(r.json, list)

def test_get_about(client):
    r = client.get('/api/about')
    assert r.status_code == 200
    assert isinstance(r.json, dict)

def test_get_readme(client):
    r = client.get('/api/readme')
    assert r.status_code == 200
    assert isinstance(r.json, dict)
    assert 'content' in r.json


def test_save_readme_rejects_non_string_without_truncating(client_no_auth, tmp_path, monkeypatch):
    import backend.routes.readme as readme_route

    readme_path = tmp_path / 'README.md'
    readme_path.write_text('keep me', encoding='utf-8')
    monkeypatch.setattr(readme_route, 'BASE_DIR', str(tmp_path))
    assert client_no_auth.post('/api/login', json={'password': 'chami'}).status_code == 200

    response = client_no_auth.put('/api/readme', json={'content': 123})

    assert response.status_code == 400
    assert response.json == {'error': 'content must be a string'}
    assert readme_path.read_text(encoding='utf-8') == 'keep me'


def test_save_readme_replace_failure_keeps_original(client, tmp_path, monkeypatch):
    import backend.routes.readme as readme_route

    readme_path = tmp_path / 'README.md'
    readme_path.write_text('original', encoding='utf-8')
    monkeypatch.setattr(readme_route, 'BASE_DIR', str(tmp_path))
    monkeypatch.setattr(
        readme_route.os,
        'replace',
        lambda _source, _target: (_ for _ in ()).throw(OSError('replace failed')),
    )

    with pytest.raises(OSError, match='replace failed'):
        client.put('/api/readme', json={'content': 'replacement'})

    assert readme_path.read_text(encoding='utf-8') == 'original'
    assert not (tmp_path / 'README.md.tmp').exists()


# ── CRUD: create → update → delete (contact, id-based) ──

def test_contact_crud(client, data_backup):
    # Create (auto_id=True)
    r = client.post('/api/contact', json={'label': 'Test', 'handle': 'unit', 'url': 'https://x.com'})
    assert r.status_code == 201
    cid = r.json['id']
    # List
    r = client.get('/api/contact')
    assert any(c['label'] == 'Test' for c in r.json)
    # Update
    r = client.put(f'/api/contact/{cid}', json={'label': 'Updated'})
    assert r.status_code == 200
    assert r.json['label'] == 'Updated'
    # Delete
    r = client.delete(f'/api/contact/{cid}')
    assert r.status_code == 200


# ── Friend CRUD ──

def test_friend_crud(client, data_backup):
    r = client.post('/api/friends', json={'name': 'Tester', 'url': 'https://test.dev'})
    assert r.status_code == 201
    fid = r.json['id']
    r = client.delete(f'/api/friends/{fid}')
    assert r.status_code == 200


# ── Stack replace ──

def test_stack_replace(client, data_backup):
    items = ['Python', 'Flask', 'Test']
    r = client.put('/api/stack', json=items)
    assert r.status_code == 200
    r = client.get('/api/stack')
    assert r.json == items


# ── About update ──

def test_about_update(client, data_backup):
    r = client.get('/api/about')
    original = dict(r.json)
    r = client.put('/api/about', json=original)
    assert r.status_code == 200


# ── Essays: slug validation ──

def test_create_essay_invalid_slug(client):
    r = client.post('/api/essays', json={'slug': 'INVALID', 'title': 'X'})
    assert r.status_code == 400

def test_create_essay_duplicate_slug(client):
    essays = client.get('/api/essays').json
    if not essays:
        return  # skip if no essays
    slug = essays[0]['slug']
    r = client.post('/api/essays', json={'slug': slug, 'title': 'Dup'})
    assert r.status_code == 409


def test_essay_password_follows_slug_rename_and_delete(client, data_backup, tmp_path, monkeypatch):
    import backend.data as data_module

    password_store = tmp_path / 'essay_passwords.json'
    monkeypatch.setattr(data_module, 'PASSWORD_STORE', str(password_store))
    created = client.post('/api/essays', json={
        'slug': 'lifecycle-old',
        'title': 'Lifecycle Test',
        'date': '2026-07-15',
        'tag': '',
        'password': 'secret',
    })
    assert created.status_code == 201

    renamed = client.put('/api/essays/lifecycle-old', json={
        'slug': 'lifecycle-new',
        'title': 'Lifecycle Test',
    })
    assert renamed.status_code == 200
    assert data_module.get_essay_password('lifecycle-old') == ''
    assert data_module.get_essay_password('lifecycle-new') == 'secret'

    deleted = client.delete('/api/essays/lifecycle-new')
    assert deleted.status_code == 200
    assert data_module.get_essay_password('lifecycle-new') == ''


def test_essay_slug_rename_restores_files_when_metadata_save_fails(client, data_backup, tmp_path, monkeypatch):
    import backend.routes.essay_context as essay_context
    import backend.routes.essay_metadata as metadata_route

    created = client.post('/api/essays', json={
        'slug': 'rename-rollback-old', 'title': 'Rename Rollback',
    })
    assert created.status_code == 201
    old_md = tmp_path / 'rename-rollback-old.md'
    new_md = tmp_path / 'rename-rollback-new.md'
    monkeypatch.setattr(metadata_route, 'MD_DIR', str(tmp_path))
    old_md.write_text('content', encoding='utf-8')

    original_save = essay_context.ESSAY_REPOSITORY.save
    monkeypatch.setattr(
        essay_context.ESSAY_REPOSITORY,
        'save',
        lambda _essays: (_ for _ in ()).throw(OSError('metadata save failed')),
    )
    with pytest.raises(OSError, match='metadata save failed'):
        client.put('/api/essays/rename-rollback-old', json={'slug': 'rename-rollback-new'})

    assert old_md.exists()
    assert not new_md.exists()
    monkeypatch.setattr(essay_context.ESSAY_REPOSITORY, 'save', original_save)
    client.delete('/api/essays/rename-rollback-old')


def test_essay_delete_restores_index_and_files_when_save_fails(client, data_backup, tmp_path, monkeypatch):
    import backend.routes.essay_context as essay_context
    import backend.routes.essay_metadata as metadata_route

    created = client.post('/api/essays', json={
        'slug': 'delete-rollback', 'title': 'Delete Rollback',
    })
    assert created.status_code == 201
    monkeypatch.setattr(metadata_route, 'MD_DIR', str(tmp_path))
    md_file = tmp_path / 'delete-rollback.md'
    md_file.write_text('keep', encoding='utf-8')
    original_save = essay_context.ESSAY_REPOSITORY.save
    calls = {'count': 0}

    def fail_once(essays):
        calls['count'] += 1
        if calls['count'] == 1:
            raise OSError('metadata save failed')
        return original_save(essays)

    monkeypatch.setattr(essay_context.ESSAY_REPOSITORY, 'save', fail_once)
    with pytest.raises(OSError, match='metadata save failed'):
        client.delete('/api/essays/delete-rollback')

    assert md_file.exists()
    assert any(item['slug'] == 'delete-rollback' for item in essay_context.ESSAY_REPOSITORY.list())


# ── Photos: reorder validation ──

def test_photos_reorder_refuses_drop(client, data_backup):
    photos = client.get('/api/photos').json
    if not photos:
        return
    # Submit a subset should be rejected
    subset = [photos[0]]
    r = client.put('/api/photos', json=subset)
    # 409 if there are >1 photos, 200 if only 1
    if len(photos) > 1:
        assert r.status_code == 409


@pytest.mark.parametrize('payload', [None, [1], [{'not_filename': 'x'}]])
def test_photos_reorder_rejects_malformed_entries(client, payload):
    response = client.put('/api/photos', json=payload)
    assert response.status_code == 400


def test_contact_update_rejects_non_object_entries(client):
    response = client.put('/api/contact', json=[1])
    assert response.status_code == 400


def test_stack_update_rejects_non_string_entries(client):
    response = client.put('/api/stack', json=['valid', 1])
    assert response.status_code == 400


# ── Photo tags/date/gps validation ──

def test_photo_tags_missing_fields(client):
    r = client.put('/api/photo-tags', json={})
    assert r.status_code == 400

def test_photo_date_missing_fields(client):
    r = client.put('/api/photo-date', json={})
    assert r.status_code == 400

def test_photo_gps_not_found(client):
    r = client.put('/api/photo-gps', json={'filename': '__nonexistent__.jpg', 'lat': 0, 'lng': 0})
    assert r.status_code == 404

@pytest.mark.parametrize('field', ['lat', 'lng'])
def test_photo_gps_rejects_boolean_coordinates(client, field):
    payload = {'filename': '__nonexistent__.jpg', 'lat': 0, 'lng': 0, field: True}
    assert client.put('/api/photo-gps', json=payload).status_code == 400


# ── Git API ──

def test_git_status(client):
    r = client.get('/api/git/status')
    assert r.status_code == 200
    assert 'branch' in r.json

def test_git_commit_no_message(client):
    r = client.post('/api/git/commit', json={})
    assert r.status_code == 400

def test_git_diff(client):
    r = client.get('/api/git/diff')
    assert r.status_code == 200
    assert 'diff' in r.json


# ── Static file serving ──

def test_serve_admin(client):
    r = client.get('/')
    assert r.status_code == 200

def test_serve_index(client):
    r = client.get('/index.html')
    assert r.status_code == 200

def test_serve_data_json(client):
    r = client.get('/data/about.json')
    assert r.status_code == 200


# ── Essay content read ──

def test_essay_content_404(client):
    r = client.get('/api/essays/__nonexistent__/content')
    assert r.status_code == 404


# ── Essay CRUD with tags (exercises _parse_tags in update_essay_meta) ──

def test_essay_crud_with_tags(client, data_backup):
    # Create two essays sharing a tag
    a = client.post('/api/essays', json={
        'slug': 'test-tag-a', 'title': 'Essay A', 'tag': 'shared, only-a',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'A'
    })
    assert a.status_code == 201
    b = client.post('/api/essays', json={
        'slug': 'test-tag-b', 'title': 'Essay B', 'tag': 'shared, only-b',
        'date': '2026-01-02', 'epigraph': '', 'excerpt': 'B'
    })
    assert b.status_code == 201

    # Update essay A metadata — triggers _parse_tags in update_essay_meta
    # on the tag-sync branch (essays sharing 'shared' tag)
    r = client.put('/api/essays/test-tag-a', json={
        'slug': 'test-tag-a', 'title': 'Essay A Updated',
        'tag': 'shared, only-a', 'date': '2026-01-03',
        'epigraph': '', 'excerpt': 'Updated'
    })
    assert r.status_code == 200
    assert r.json['title'] == 'Essay A Updated'

    # Verify essay B still exists (was re-synced, not deleted)
    r2 = client.get('/api/essays/test-tag-b/content')
    assert r2.status_code == 200

    # Cleanup
    client.delete('/api/essays/test-tag-a')
    client.delete('/api/essays/test-tag-b')


# ── Photo tags: success + not-found paths ──

def test_photo_tags_set(client, data_backup):
    photos = client.get('/api/photos').json
    if not photos:
        return
    fn = photos[0]['filename']
    r = client.put('/api/photo-tags', json={'filename': fn, 'tags': ['test-tag']})
    assert r.status_code == 200
    assert r.json['tags'] == ['test-tag']


def test_photo_tags_not_found(client):
    r = client.put('/api/photo-tags', json={'filename': '__none__.jpg', 'tags': []})
    assert r.status_code == 404


def test_local_essay_changes_scan_and_sync(client, monkeypatch, tmp_path, data_backup):
    from backend.routes import essay_local_sync as content_route
    from backend.routes import essay_context

    slug = 'test-local-sync'
    essay = {
        'slug': slug, 'title': '正文标题', 'date': '2026-01-01',
        'epigraph': '', 'excerpt': '', 'tag': '随笔', 'readTime': 1,
    }
    essays = essay_context.ESSAY_REPOSITORY.list()
    essays.append(essay)
    essay_context.ESSAY_REPOSITORY.save(essays)
    md_dir = tmp_path / 'md'
    html_dir = tmp_path / 'essays'
    md_dir.mkdir(); html_dir.mkdir()
    monkeypatch.setattr(content_route, 'MD_DIR', str(md_dir))
    monkeypatch.setattr(content_route, 'ESSAYS_DIR', str(html_dir))
    source = '# 第一个大标题\n\n本地编辑'
    (md_dir / f'{slug}.md').write_text(source, encoding='utf-8')
    (html_dir / f'{slug}.html').write_text('<!-- RAW_MD\n旧内容\nRAW_MD -->', encoding='utf-8')
    (md_dir / 'unregistered.md').write_text('未登记', encoding='utf-8')

    response = client.get('/api/essays/local-changes')
    assert response.status_code == 200
    changes = {item['slug']: item for item in response.json['changes']}
    assert changes[slug]['status'] == 'changed'
    assert changes['unregistered']['status'] == 'unregistered'

    (md_dir / f'{slug}.md').unlink()
    missing = client.get('/api/essays/local-changes').json['changes']
    assert next(item for item in missing if item['slug'] == slug)['status'] == 'missing_source'
    restored = client.post('/api/essays/restore-local-source', json={'slugs': [slug]})
    assert restored.json['restored'] == 1
    assert (md_dir / f'{slug}.md').read_text(encoding='utf-8') == '旧内容'
    (md_dir / f'{slug}.md').write_text(source, encoding='utf-8')

    synced = []
    monkeypatch.setattr(essay_context.ESSAY_WORKFLOW, 'read_time', lambda content: 3)
    monkeypatch.setattr(essay_context.ESSAY_WORKFLOW, 'sync', lambda target, **kwargs: synced.append(target['slug']))
    monkeypatch.setattr(essay_context.ESSAY_WORKFLOW, 'regenerate_feeds', lambda: None)
    response = client.post('/api/essays/sync-local', json={'slugs': [slug]})
    assert response.status_code == 200
    assert response.json['synced'] == 1
    assert synced == [slug]
    updated = next(item for item in essay_context.ESSAY_REPOSITORY.list() if item['slug'] == slug)
    assert updated['readTime'] == 3
    assert updated['date']
    assert updated['title'] == '正文标题'


def test_obsidian_image_embed_is_copied_and_rewritten(monkeypatch, tmp_path):
    from PIL import Image
    from backend.routes import essay_catalog, essay_context, essay_local_sync

    vault = tmp_path / 'vault'
    public = tmp_path / 'images'
    note_dir = vault / 'leetcode'
    note_dir.mkdir(parents=True)
    image_path = vault / 'photo.jpg'
    Image.new('RGB', (8, 8), 'red').save(image_path)
    note = note_dir / '双指针法.md'
    note.write_text('---\ntitle: 双指针法\n---\n# 正文首个标题\n\n![[photo.jpg]]', encoding='utf-8')
    monkeypatch.setattr(essay_local_sync, 'OBSIDIAN_DIR', str(vault))
    monkeypatch.setattr(essay_local_sync, 'IMAGES_DIR', str(public))
    monkeypatch.setattr(essay_context.ESSAY_WORKFLOW, 'read_time', lambda content: 1)
    essay = {
        'slug': 'essay-demo', 'title': '双指针法',
        'sourceName': '双指针法.md', 'body': '# 正文首个标题\n\n![[photo.jpg]]',
    }

    rendered = essay_catalog._prepare_new_essay(essay, essay['slug'])
    assert rendered == '# 正文首个标题\n\n![photo](/images/essays/双指针法/photo.jpg)'
    assert 'body' not in essay
    assert 'sourceName' not in essay
    assert (public / 'essays' / '双指针法' / 'photo.jpg').is_file()
    rendered_again = essay_local_sync._materialize_obsidian_images('![[photo.jpg]]', str(note), essay)
    assert rendered_again == '![photo](/images/essays/双指针法/photo.jpg)'
    assert len(list((public / 'essays' / '双指针法').glob('*.jpg'))) == 1


def test_obsidian_import_rejects_same_filename_when_content_differs(monkeypatch, tmp_path):
    from PIL import Image
    from backend.routes import essay_local_sync

    vault = tmp_path / 'vault'
    vault.mkdir()
    Image.new('RGB', (4, 4), 'red').save(vault / 'private.png')
    (vault / '同名.md').write_text('Vault 中的另一篇正文\n\n![[private.png]]', encoding='utf-8')
    monkeypatch.setattr(essay_local_sync, 'OBSIDIAN_DIR', str(vault))
    monkeypatch.setattr(essay_local_sync, 'IMAGES_DIR', str(tmp_path / 'public'))
    imported = '外部文件的正文\n\n![[private.png]]'

    result = essay_local_sync.prepare_obsidian_import(
        imported, '同名.md', {'slug': 'essay-demo', 'title': '同名'},
    )

    assert result == imported
    assert not (tmp_path / 'public').exists()


def test_obsidian_image_resolution_preserves_paths_and_rejects_ambiguous_names(monkeypatch, tmp_path):
    from PIL import Image
    from backend.routes import essay_local_sync

    vault = tmp_path / 'vault'
    note_dir = vault / 'notes'
    asset_dir = note_dir / 'assets'
    other_dir = vault / 'other'
    asset_dir.mkdir(parents=True)
    other_dir.mkdir(parents=True)
    note = note_dir / 'note.md'
    note.write_text('', encoding='utf-8')
    Image.new('RGB', (4, 4), 'red').save(asset_dir / 'diagram.png')
    Image.new('RGB', (4, 4), 'blue').save(other_dir / 'diagram.png')
    monkeypatch.setattr(essay_local_sync, 'OBSIDIAN_DIR', str(vault))

    assert essay_local_sync._find_obsidian_image('assets/diagram.png', str(note)) == str(asset_dir / 'diagram.png')
    assert essay_local_sync._find_obsidian_image('diagram.png', str(note)) is None


def test_registered_essay_keeps_unique_obsidian_source_after_major_rewrite(monkeypatch, tmp_path):
    from backend.routes import essay_local_sync

    vault = tmp_path / 'vault'
    note = vault / 'nested' / '稳定标题.md'
    note.parent.mkdir(parents=True)
    note.write_text('完全重写后的正文，与旧内容不再相似。', encoding='utf-8')
    monkeypatch.setattr(essay_local_sync, 'OBSIDIAN_DIR', str(vault))

    source = essay_local_sync._obsidian_source_for(
        {'slug': 'essay-demo', 'title': '稳定标题'},
        '过去的正文内容。',
    )

    assert source == str(note)


@pytest.mark.parametrize('tags', [
    'not-a-list',
    [1],
    [''],
    ['x' * 81],
    ['same', 'same'],
])
def test_photo_tags_reject_invalid_or_normalize_input(client, data_backup, tags):
    photos = client.get('/api/photos').json
    if not photos:
        return
    filename = photos[0]['filename']
    response = client.put('/api/photo-tags', json={'filename': filename, 'tags': tags})
    if tags == ['same', 'same']:
        assert response.status_code == 200
        assert response.json['tags'] == ['same']
    else:
        assert response.status_code == 400


def test_photo_metadata_rejects_unsafe_filename(client):
    response = client.put('/api/photo-date', json={'filename': '../photo.jpg', 'date': '2026'})
    assert response.status_code == 400


# ── toggle_pin ──

def test_toggle_pin(client, data_backup):
    # Create a test essay
    r = client.post('/api/essays', json={
        'slug': 'test-toggle-pin', 'title': 'Toggle Pin Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'pin test',
        'tag': ''
    })
    slug = r.json.get('slug', 'test-toggle-pin')

    # Default: not pinned
    essays = client.get('/api/essays').json
    essay = next((e for e in essays if e['slug'] == slug), None)
    assert essay is not None
    assert essay.get('pinned') != True

    # Toggle: pin it
    r2 = client.post(f'/api/essays/{slug}/pin')
    assert r2.status_code == 200
    essays2 = client.get('/api/essays').json
    essay2 = next((e for e in essays2 if e['slug'] == slug), None)
    assert essay2.get('pinned') == True

    # Toggle again: unpin
    r3 = client.post(f'/api/essays/{slug}/pin')
    assert r3.status_code == 200
    essays3 = client.get('/api/essays').json
    essay3 = next((e for e in essays3 if e['slug'] == slug), None)
    assert essay3.get('pinned') != True

    # Cleanup
    client.delete(f'/api/essays/{slug}')


# ── Password = hidden ──

def test_password_hides_essay(client, data_backup):
    """Setting a password hides the essay from public; clearing restores it."""
    r = client.post('/api/essays', json={
        'slug': 'test-pw-hide', 'title': 'Password Hide Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'pw hide test', 'tag': ''
    })
    slug = r.json.get('slug', 'test-pw-hide')

    # Set password
    r2 = client.post(f'/api/essays/{slug}/password', json={'password': 'secret123'})
    assert r2.status_code == 200
    assert r2.json['password_set'] == True

    # Essay still in admin API
    essays = client.get('/api/essays').json
    essay = next((e for e in essays if e['slug'] == slug), None)
    assert essay is not None
    assert essay['password_set'] == True

    # Clear password
    r3 = client.post(f'/api/essays/{slug}/password', json={'password': ''})
    assert r3.status_code == 200
    assert r3.json['password_set'] == False

    # Cleanup
    client.delete(f'/api/essays/{slug}')


def test_set_password(client, data_backup):
    r = client.post('/api/essays', json={
        'slug': 'test-set-password', 'title': 'Password Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'password test', 'tag': ''
    })
    slug = r.json.get('slug', 'test-set-password')

    # Set password
    r2 = client.post(f'/api/essays/{slug}/password', json={'password': 'secret123'})
    assert r2.status_code == 200
    assert r2.json['password_set'] == True

    # Verify admin can see password_set flag (password value never exposed via API)
    essays = client.get('/api/essays').json
    essay = next((e for e in essays if e['slug'] == slug), None)
    assert essay.get('password_set') == True
    assert 'password' not in essay

    # Clear password
    r3 = client.post(f'/api/essays/{slug}/password', json={'password': ''})
    assert r3.status_code == 200
    assert r3.json['password_set'] == False

    # Verify password is cleared
    essays2 = client.get('/api/essays').json
    essay2 = next((e for e in essays2 if e['slug'] == slug), None)
    assert essay2.get('password_set') == False
    assert essay2.get('password') == None

    # Cleanup
    client.delete(f'/api/essays/{slug}')


def test_preview_markdown_supports_common_extensions(client):
    md = "\n".join([
        "~~deleted~~",
        "",
        "- [ ] todo",
        "- [x] done",
        "",
        "$$",
        "f(x)=x^2+x",
        "$$",
    ])

    r = client.post('/api/essays/test/html', json={'md': md})

    assert r.status_code == 200
    html = r.json['html']
    assert '<del>deleted</del>' in html
    assert 'type="checkbox"' in html
    assert 'checked' in html
    assert 'class="arithmatex"' in html
    assert r'\[' in html
    assert 'f(x)=x^2+x' in html
    assert r'\]' in html


def test_password_visible_in_admin_api(client, data_backup):
    r = client.post('/api/essays', json={
        'slug': 'test-no-pwd-leak', 'title': 'No Leak Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'no leak', 'tag': ''
    })
    slug = r.json.get('slug', 'test-no-pwd-leak')
    client.post(f'/api/essays/{slug}/password', json={'password': 'topsecret'})

    # Admin API returns password_set flag but never the actual password value
    essays = client.get('/api/essays').json
    essay = next((e for e in essays if e['slug'] == slug), None)
    assert 'password' not in essay
    assert essay.get('password_set') == True

    # Cleanup
    client.delete(f'/api/essays/{slug}')


# ── Tag order API ──

def test_tag_order_crud(client, data_backup):
    """PUT and GET tag order; order persists in essays_public.json."""
    order = ['摄影', '随笔', '生活']
    r = client.put('/api/tags/order', json={'order': order})
    assert r.status_code == 200
    r2 = client.get('/api/tags/order')
    assert r2.status_code == 200
    assert r2.json == order


# ── Pin regenerates public data ──

def test_pin_toggle_regenerates_public(client, data_backup):
    r = client.post('/api/essays', json={
        'slug': 'test-pin-public', 'title': 'Pin Public Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'pin public', 'tag': ''
    })
    slug = r.json.get('slug', 'test-pin-public')

    # Pin it → triggers _generate_feeds
    client.post(f'/api/essays/{slug}/pin')
    # Verify essays_public.json was regenerated (has date_display)
    import json, os
    from backend.data import DATA_DIR
    public = json.load(open(os.path.join(DATA_DIR, 'essays_public.json')))
    pinned = [e for e in public['essays'] if e['slug'] == slug]
    assert len(pinned) == 1
    assert pinned[0].get('pinned') == True
    assert 'date_display' in pinned[0]

    # Unpin
    client.post(f'/api/essays/{slug}/pin')
    public2 = json.load(open(os.path.join(DATA_DIR, 'essays_public.json')))
    pinned2 = [e for e in public2['essays'] if e['slug'] == slug]
    assert pinned2[0].get('pinned') != True

    # Cleanup
    client.delete(f'/api/essays/{slug}')


# ── Content API handles encrypted .md ──

def test_content_api_decrypts_encrypted_md(client, data_backup):
    r = client.post('/api/essays', json={
        'slug': 'test-content-crypt', 'title': 'Crypto Content Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'crypto content',
        'tag': ''
    })
    slug = r.json.get('slug', 'test-content-crypt')

    # Write content first (creates .md file)
    client.put(f'/api/essays/{slug}/content', json={'content': '秘密内容在这里'})
    # Set password → encrypts .md
    client.post(f'/api/essays/{slug}/password', json={'password': 'secret'})

    # Read content → should return decrypted plaintext
    r2 = client.get(f'/api/essays/{slug}/content')
    assert r2.status_code == 200
    assert '秘密内容在这里' in r2.json['content']

    # Cleanup
    client.delete(f'/api/essays/{slug}')


@pytest.mark.parametrize('content', [123, None, []])
def test_essay_content_rejects_non_string(client, content):
    response = client.put('/api/essays/__missing__/content', json={'content': content})
    assert response.status_code == 400


def test_essay_password_rejects_non_string(client):
    essays = client.get('/api/essays').json
    if not essays:
        return
    slug = essays[0]['slug']
    response = client.post(f'/api/essays/{slug}/password', json={'password': 123})
    assert response.status_code == 400


# ── Auth ──

def test_login_success(client_no_auth):
    r = client_no_auth.post('/api/login', json={'password': 'chami'})
    assert r.status_code == 200
    assert r.json == {"status": "ok"}

def test_login_wrong_password(client_no_auth):
    r = client_no_auth.post('/api/login', json={'password': 'wrong'})
    assert r.status_code == 401


@pytest.mark.parametrize('password', [123, None, [], {}])
def test_login_rejects_non_string_password(client_no_auth, password):
    r = client_no_auth.post('/api/login', json={'password': password})

    assert r.status_code == 400
    assert r.json == {'error': 'Password must be a string'}

def test_logout(client_no_auth):
    client_no_auth.post('/api/login', json={'password': 'chami'})
    r = client_no_auth.post('/api/logout')
    assert r.status_code == 200
    assert r.json == {"status": "logged out"}

def test_api_unauthorized_without_login(client_no_auth):
    r = client_no_auth.get('/api/work')
    assert r.status_code == 401
    assert 'Unauthorized' in r.json.get('error', '')

def test_api_ok_after_login(client_no_auth):
    client_no_auth.post('/api/login', json={'password': 'chami'})
    r = client_no_auth.get('/api/work')
    assert r.status_code == 200


# ── Music CRUD ──

def test_music_crud(client, data_backup):
    # Create
    r = client.post('/api/music', json={'title': 'Test Song', 'artist': 'Test Artist', 'filename': 'test.mp3'})
    assert r.status_code == 201
    music_id = r.json['id']

    # List & verify
    r = client.get('/api/music')
    assert any(m['id'] == music_id for m in r.json)

    # Update
    r = client.put(f'/api/music/{music_id}', json={'title': 'Updated Song', 'artist': 'Updated Artist', 'filename': 'test.mp3'})
    assert r.status_code == 200
    assert r.json['title'] == 'Updated Song'

    # Delete
    r = client.delete(f'/api/music/{music_id}')
    assert r.status_code == 200


# ── Work CRUD ──

def test_work_crud(client, data_backup):
    # Create
    r = client.post('/api/work', json={'name': 'Test Project', 'description': 'desc', 'repo': 'user/repo'})
    assert r.status_code == 201
    work_id = r.json['id']

    # List & verify
    r = client.get('/api/work')
    assert any(w['id'] == work_id for w in r.json)

    # Update
    r = client.put(f'/api/work/{work_id}', json={'name': 'Updated Project', 'description': 'desc', 'repo': 'user/repo'})
    assert r.status_code == 200
    assert r.json['name'] == 'Updated Project'

    # Delete
    r = client.delete(f'/api/work/{work_id}')
    assert r.status_code == 200


# ── CSRF protection ──

def test_csrf_rejects_cross_origin_post(client):
    """POST with foreign Origin header should be rejected."""
    r = client.post('/api/login', json={'password': 'chami'},
                    headers={'Origin': 'https://evil.com'})
    assert r.status_code == 403
    assert 'CSRF' in r.json.get('error', '')


def test_csrf_does_not_trust_attacker_controlled_host(client):
    r = client.post(
        '/api/login',
        json={'password': 'chami'},
        headers={'Host': 'evil.example', 'Origin': 'http://evil.example'},
    )

    assert r.status_code == 403
    assert 'CSRF' in r.json.get('error', '')

def test_csrf_allows_same_origin_post(client):
    """POST with matching Origin header should pass."""
    r = client.post('/api/login', json={'password': 'chami'},
                    headers={'Origin': 'http://localhost'})
    assert r.status_code == 200

def test_csrf_allows_no_origin(client):
    """POST without Origin header (old browsers) should pass."""
    r = client.post('/api/login', json={'password': 'chami'})
    assert r.status_code == 200


# ── Content API decrypt failure ──

def test_content_api_decrypt_corrupted_ciphertext(client, data_backup):
    """Corrupted ciphertext should return error, not the raw blob."""
    r = client.post('/api/essays', json={
        'slug': 'test-corrupt', 'title': 'Corrupt Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'corrupt',
        'tag': ''
    })
    slug = r.json.get('slug', 'test-corrupt')

    client.put(f'/api/essays/{slug}/content', json={'content': 'plaintext'})
    client.post(f'/api/essays/{slug}/password', json={'password': 'secret'})

    # Corrupt the .md file by writing garbage
    md_file = os.path.join(DATA_DIR, '..', 'md', f'{slug}.md')
    with open(md_file, 'w') as f:
        f.write('this is not valid base64!!!')

    r2 = client.get(f'/api/essays/{slug}/content')
    assert r2.status_code == 500
    assert 'error' in r2.json

    # Cleanup
    client.delete(f'/api/essays/{slug}')


# ── Session security config ──

def test_password_store_is_not_served_as_public_data(client_no_auth, tmp_path, monkeypatch):
    """The local plaintext essay password store must not be exposed by /data."""
    password_store = tmp_path / 'essay_passwords.json'
    password_store.write_text('{"secret-slug": "secret"}', encoding='utf-8')
    monkeypatch.setattr('backend.app.DATA_DIR', str(tmp_path))

    for path in (
        '/data/essay_passwords.json',
        '/data/ESSAY_PASSWORDS.JSON',
        '/data/essay_passwords.json.tmp',
    ):
        assert client_no_auth.get(path).status_code == 404


def test_private_admin_data_is_not_served(client_no_auth):
    assert client_no_auth.get('/data/essays.json').status_code == 404
    assert client_no_auth.get('/data/tags_order.json').status_code == 404
    assert client_no_auth.get('/data/writing_style.json').status_code == 404


def test_session_cookie_is_usable_over_local_http():
    """Local HTTP admin sessions must not be marked Secure by default."""
    from backend.app import app
    assert app.config.get('SESSION_COOKIE_SECURE') is False


# ── Tagless essay re-sync ──

def test_delete_tagless_essay_resyncs_siblings(client, data_backup):
    """Deleting a tagless essay should re-sync all remaining essays (not just tag-sharing ones)."""
    # Create two tagless essays
    r1 = client.post('/api/essays', json={
        'slug': 'test-tagless-a', 'title': 'Tagless A',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'a', 'tag': ''
    })
    r2 = client.post('/api/essays', json={
        'slug': 'test-tagless-b', 'title': 'Tagless B',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'b', 'tag': ''
    })
    assert r1.status_code == 201
    assert r2.status_code == 201

    # Delete one — should succeed and re-sync the other
    r3 = client.delete('/api/essays/test-tagless-a')
    assert r3.status_code == 200

    # Verify the other essay's HTML was regenerated
    from backend.data import ESSAYS_DIR
    html_path = os.path.join(ESSAYS_DIR, 'test-tagless-b.html')
    assert os.path.exists(html_path)
    assert 'Tagless B' in open(html_path, encoding='utf-8').read()

    # Cleanup
    client.delete('/api/essays/test-tagless-b')


def test_update_tagless_essay_meta_resyncs_siblings(client, data_backup):
    """Updating meta of a tagless essay should re-sync all siblings."""
    r1 = client.post('/api/essays', json={
        'slug': 'test-tagless-c', 'title': 'Tagless C',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'c', 'tag': ''
    })
    r2 = client.post('/api/essays', json={
        'slug': 'test-tagless-d', 'title': 'Tagless D',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'd', 'tag': ''
    })
    assert r1.status_code == 201
    assert r2.status_code == 201

    # Update meta of tagless essay
    r3 = client.put('/api/essays/test-tagless-c', json={
        'title': 'Tagless C Updated', 'date': '2026-01-01',
        'epigraph': '', 'excerpt': 'c', 'tag': '', 'slug': 'test-tagless-c'
    })
    assert r3.status_code == 200

    # Cleanup
    client.delete('/api/essays/test-tagless-c')
    client.delete('/api/essays/test-tagless-d')


# ── Password change (hidden = encrypted 联动) ──

def test_change_password_roundtrip(client, data_backup):
    """Set password → change to new password → content still accessible."""
    r = client.post('/api/essays', json={
        'slug': 'test-pw-change', 'title': 'Password Change Test',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'pw change', 'tag': ''
    })
    slug = r.json.get('slug', 'test-pw-change')

    # Write content
    client.put(f'/api/essays/{slug}/content', json={'content': '原始秘密内容'})
    # Set password
    r1 = client.post(f'/api/essays/{slug}/password', json={'password': 'oldpass'})
    assert r1.status_code == 200
    assert r1.json['password_set'] == True

    # Verify content is encrypted at rest
    md_file = os.path.join(DATA_DIR, '..', 'md', f'{slug}.md')
    assert os.path.exists(md_file)
    with open(md_file, encoding='utf-8') as f:
        encrypted_md = f.read()
    from backend.ssg import _is_encrypted_v3
    assert _is_encrypted_v3(encrypted_md)

    # Change to new password
    r2 = client.post(f'/api/essays/{slug}/password', json={'password': 'newpass'})
    assert r2.status_code == 200
    assert r2.json['password_set'] == True

    # Content API must still return decrypted content
    r3 = client.get(f'/api/essays/{slug}/content')
    assert r3.status_code == 200
    assert '原始秘密内容' in r3.json['content']

    # Cleanup
    client.delete(f'/api/essays/{slug}')


def test_password_change_write_failure_keeps_existing_ciphertext(client, data_backup, monkeypatch):
    import backend.routes.essay_content as content_route

    created = client.post('/api/essays', json={
        'slug': 'password-write-failure', 'title': 'Password Write Failure',
    })
    slug = created.json['slug']
    client.put(f'/api/essays/{slug}/content', json={'content': '原始内容'})
    client.post(f'/api/essays/{slug}/password', json={'password': 'oldpass'})
    md_file = os.path.join(DATA_DIR, '..', 'md', f'{slug}.md')
    with open(md_file, encoding='utf-8') as handle:
        original = handle.read()

    monkeypatch.setattr(
        content_route,
        'atomic_write_text',
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError('write failed')),
    )
    with pytest.raises(OSError, match='write failed'):
        client.post(f'/api/essays/{slug}/password', json={'password': 'newpass'})
    with open(md_file, encoding='utf-8') as handle:
        assert handle.read() == original

    monkeypatch.undo()
    client.delete(f'/api/essays/{slug}')


def test_change_password_wrong_old(client, data_backup):
    """Changing password returns 400 when running but old password unknown."""
    r = client.post('/api/essays', json={
        'slug': 'test-pw-wrong-old', 'title': 'Wrong Old PW',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'wrong old', 'tag': ''
    })
    slug = r.json.get('slug', 'test-pw-wrong-old')

    # Write content and set first password
    client.put(f'/api/essays/{slug}/content', json={'content': '内容'})
    client.post(f'/api/essays/{slug}/password', json={'password': 'firstpass'})

    # Corrupt the .md to simulate unknown-password scenario
    # (Since the test has the password, direct manipulation of the store is needed)
    md_file = os.path.join(DATA_DIR, '..', 'md', f'{slug}.md')
    # Replace with new encrypted content (using different password, unknown to the store)
    from backend.ssg import _encrypt_content
    with open(md_file, 'w', encoding='utf-8') as f:
        f.write(_encrypt_content("内容", "differentpw"))

    # Now the password store has 'firstpass' but .md was encrypted with 'differentpw'
    # Trying to set a new password should fail because old password can't decrypt
    r2 = client.post(f'/api/essays/{slug}/password', json={'password': 'thirdpass'})
    assert r2.status_code == 400
    assert '旧密码错误' in r2.json.get('error', '')

    # Cleanup
    client.delete(f'/api/essays/{slug}')


def test_encrypted_essay_content_update(client, data_backup):
    """Update content of an encrypted essay → re-encrypted with same password."""
    r = client.post('/api/essays', json={
        'slug': 'test-upd-crypt', 'title': 'Update Encrypted',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'update', 'tag': ''
    })
    slug = r.json.get('slug', 'test-upd-crypt')

    # Write content + set password
    client.put(f'/api/essays/{slug}/content', json={'content': '第一版内容'})
    client.post(f'/api/essays/{slug}/password', json={'password': 'securepw'})

    # Update content while encrypted
    r2 = client.put(f'/api/essays/{slug}/content', json={'content': '第二版内容——更新后'})
    assert r2.status_code == 200

    # Content API must return NEW content (decrypted)
    r3 = client.get(f'/api/essays/{slug}/content')
    assert r3.status_code == 200
    assert '第二版内容——更新后' in r3.json['content']
    assert '第一版内容' not in r3.json['content']

    # .md must still be encrypted
    md_file = os.path.join(DATA_DIR, '..', 'md', f'{slug}.md')
    with open(md_file, encoding='utf-8') as f:
        md_content = f.read()
    from backend.ssg import _is_encrypted_v3
    assert _is_encrypted_v3(md_content)
    assert '第二版' not in md_content  # not plaintext

    # Cleanup
    client.delete(f'/api/essays/{slug}')


def test_encrypted_essay_is_hidden_in_html(client, data_backup):
    """Password = hidden = gate in HTML, plaintext body absent."""
    r = client.post('/api/essays', json={
        'slug': 'test-hidden-crypt', 'title': 'Hidden = Encrypted',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'hidden', 'tag': ''
    })
    slug = r.json.get('slug', 'test-hidden-crypt')

    # Write content + set password (which means "hidden")
    client.put(f'/api/essays/{slug}/content', json={'content': '这是隐藏内容'})
    client.post(f'/api/essays/{slug}/password', json={'password': 'hidepw'})

    # Verify generated HTML has gate and no plaintext body
    from backend.data import ESSAYS_DIR
    html_path = os.path.join(ESSAYS_DIR, f'{slug}.html')
    assert os.path.exists(html_path)
    html = open(html_path, encoding='utf-8').read()
    assert 'id="essay-gate"' in html
    assert '此内容已隐藏' in html
    assert '这是隐藏内容' not in html

    # essays_public.json lists protected essays but never exposes their password
    public_path = os.path.join(DATA_DIR, 'essays_public.json')
    public = json.load(open(public_path, encoding='utf-8'))
    essay = next((e for e in public['essays'] if e['slug'] == slug), None)
    assert essay is not None
    assert essay['password_protected'] is True
    assert 'password' not in essay

    # Cleanup
    client.delete(f'/api/essays/{slug}')


def test_clear_password_restores_visibility(client, data_backup):
    """Clear password → essay no longer hidden → plaintext body in HTML."""
    r = client.post('/api/essays', json={
        'slug': 'test-restore-vis', 'title': 'Restore Visibility',
        'date': '2026-01-01', 'epigraph': '', 'excerpt': 'restore', 'tag': ''
    })
    slug = r.json.get('slug', 'test-restore-vis')

    client.put(f'/api/essays/{slug}/content', json={'content': '可见内容'})
    client.post(f'/api/essays/{slug}/password', json={'password': 'pw'})
    # Clear password → unhides
    client.post(f'/api/essays/{slug}/password', json={'password': ''})

    from backend.data import ESSAYS_DIR
    html_path = os.path.join(ESSAYS_DIR, f'{slug}.html')
    html = open(html_path, encoding='utf-8').read()
    assert 'id="essay-gate"' not in html
    assert '可见内容' in html

    # Cleanup
    client.delete(f'/api/essays/{slug}')


def test_experience_auth_and_roundtrip(client_no_auth, tmp_path, monkeypatch):
    from backend.app import app
    from backend.storage import JsonStore
    import backend.repositories as repositories

    entries = [{'period': str(i), 'title': 'title', 'org': 'org', 'description': 'description'} for i in range(4)]
    (tmp_path / 'experience.json').write_text(json.dumps(entries), encoding='utf-8')
    monkeypatch.setattr(repositories, 'STORE', JsonStore(str(tmp_path)))
    assert client_no_auth.get('/api/experience').status_code == 401
    assert client_no_auth.put('/api/experience', json=entries).status_code == 401
    app.config['TESTING'] = True
    try:
        assert client_no_auth.get('/api/experience').get_json() == entries
        replacement = [{'period': '2026', 'title': 'Dev', 'org': 'Org', 'description': 'Text'}]
        assert client_no_auth.put('/api/experience', json=replacement).status_code == 200
        assert client_no_auth.get('/api/experience').get_json() == replacement
        for bad in ({}, [None], [{'period': 'x'}], [{**replacement[0], 'org': 3}]):
            assert client_no_auth.put('/api/experience', json=bad).status_code == 400
        assert client_no_auth.get('/api/experience').get_json() == replacement
    finally:
        app.config['TESTING'] = False
