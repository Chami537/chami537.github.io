"""Contracts for homepage experience and project metadata."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]


def load_data(name):
    with (ROOT / 'data' / name).open(encoding='utf-8') as source:
        return json.load(source)


def test_experience_fields_and_reverse_chronological_order():
    experience = load_data('experience.json')
    assert isinstance(experience, list)
    dates = []
    for entry in experience:
        assert set(entry) == {'period', 'title', 'org', 'description'}
        assert all(isinstance(value, str) for value in entry.values())
        assert all(entry[field].strip() for field in ('period', 'title', 'org'))
        match = re.match(r'^(\d{4})(?:\.(\d{2}))?\s+—', entry['period'])
        assert match, entry['period']
        dates.append((int(match.group(1)), int(match.group(2) or 0)))
    assert dates == sorted(dates, reverse=True)


def test_built_homepage_contains_experience_and_titles():
    homepage = (ROOT / 'index.html').read_text(encoding='utf-8')
    assert homepage.index('id="work"') < homepage.index('id="experience"') < homepage.index('id="stack"')
    assert 'EXPERIENCE' in homepage
    for entry in load_data('experience.json'):
        assert entry['title'] in homepage


def test_new_projects_have_repository_identifiers():
    projects = {entry['title']: entry for entry in load_data('work.json')}
    for name in ('meeting-assistant', 'summary-citation-check', 'multi-agent-core'):
        assert projects[name]['repo'] == 'Chami537/' + name


def test_local_preview_serves_experience_and_homepage_navigation():
    from backend.app import app

    with app.test_client() as client:
        response = client.get('/data/experience.json')
        assert response.status_code == 200
        assert response.get_json() == load_data('experience.json')
        homepage = client.get('/index.html')
        assert homepage.status_code == 200
        assert re.search(r'<a\s+[^>]*href=["\']#experience["\']', homepage.get_data(as_text=True))
