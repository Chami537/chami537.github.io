"""Real Git hooks must use the admin server's Python without shell activation."""
import os
import sys
from types import SimpleNamespace

import pytest
from flask import Flask

from backend.routes import git_api


@pytest.fixture
def git_client():
    app = Flask(__name__)
    app.register_blueprint(git_api.bp)
    return app.test_client()


@pytest.mark.parametrize('layout', ['ordinary', 'bare-root', 'linked'])
def test_panel_commits_in_its_own_work_tree(tmp_path, monkeypatch, git_client, layout):
    root = tmp_path / 'repo'
    root.mkdir()
    monkeypatch.setattr(git_api, 'BASE_DIR', str(root))
    for name in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE'):
        monkeypatch.setenv(name, str(tmp_path / 'unrelated'))
    run = git_api._run_git
    assert run(['init', '-b', 'main']).returncode == 0
    for key, value in (
        ('user.name', 'Panel Test'), ('user.email', 'panel@example.invalid'),
        ('commit.gpgsign', 'false'),
    ):
        assert run(['config', key, value]).returncode == 0
    (root / 'content.txt').write_text('original\n')
    assert run(['add', 'content.txt']).returncode == 0
    assert run(['commit', '-m', 'Initial']).returncode == 0
    original_head = run(['rev-parse', 'HEAD']).stdout.strip()
    if layout == 'bare-root':
        assert run(['config', 'core.bare', 'true']).returncode == 0
    elif layout == 'linked':
        linked = tmp_path / 'linked'
        assert run(['worktree', 'add', '-b', 'panel', str(linked)]).returncode == 0
        root = linked
        monkeypatch.setattr(git_api, 'BASE_DIR', str(root))
    # The panel must use BASE_DIR even when launched from another directory.
    monkeypatch.chdir(tmp_path)
    (root / 'content.txt').write_text('updated\n')

    status = git_client.get('/api/git/status')
    assert status.status_code == 200
    assert status.json['clean'] is False
    assert any('content.txt' in name for name in status.json['files'])
    diff = git_client.get('/api/git/diff')
    assert diff.status_code == 200
    assert '+updated' in diff.json['diff']
    commit = git_client.post('/api/git/commit', json={'message': 'Panel update'})
    assert commit.status_code == 200, commit.json
    assert run(['show', 'HEAD:content.txt']).stdout == 'updated\n'
    assert git_client.get('/api/git/status').json['clean'] is True
    if layout == 'linked':
        assert run(['rev-parse', 'main']).stdout.strip() == original_head
        assert (tmp_path / 'repo' / 'content.txt').read_text() == 'original\n'


@pytest.mark.parametrize(('endpoint', 'method', 'failed_args'), [
    ('status', 'get', ['status', '--short']),
    ('status', 'get', ['diff', '--stat']),
    ('status', 'get', ['branch', '--show-current']),
    ('diff', 'get', ['diff', '--color=never']),
    ('diff', 'get', ['diff', '--cached', '--color=never']),
    ('push', 'post', ['status', '-sb']),
])
def test_git_command_errors_are_not_reported_as_success(
    monkeypatch, git_client, endpoint, method, failed_args,
):
    calls = []

    def fake_run(args):
        calls.append(args)
        failed = args == failed_args
        return SimpleNamespace(
            returncode=128 if failed else 0, stdout='',
            stderr='fatal: git probe failed' if failed else '',
        )

    monkeypatch.setattr(git_api, '_run_git', fake_run)
    response = getattr(git_client, method)(f'/api/git/{endpoint}')
    assert response.status_code == 500
    assert 'fatal: git probe failed' in response.json['error']
    assert calls[-1] == failed_args
    assert ['push'] not in calls
    assert 'clean' not in response.json


@pytest.mark.parametrize('hook_exit', [0, 1])
def test_commit_hook_uses_server_python_and_still_blocks_failures(tmp_path, monkeypatch, hook_exit):
    monkeypatch.setattr(git_api, 'BASE_DIR', str(tmp_path))
    # Match launching the venv interpreter directly from an unactivated shell.
    monkeypatch.setenv('PATH', '/usr/bin:/bin')
    parent_path = os.environ['PATH']
    assert git_api._run_git(['init']).returncode == 0
    (tmp_path / 'content.txt').write_text('test content\n', encoding='utf-8')
    assert git_api._run_git(['add', 'content.txt']).returncode == 0
    hook = tmp_path / '.git' / 'hooks' / 'pre-commit'
    hook.write_text(
        '#!/bin/sh\n'
        f"python -c 'import sys; print(sys.prefix); sys.exit({hook_exit})'\n",
        encoding='utf-8',
    )
    hook.chmod(0o755)

    result = git_api._run_git([
        '-c', 'user.name=Hook Test', '-c', 'user.email=hook@example.invalid',
        '-c', 'commit.gpgsign=false', 'commit', '-m', 'Test hook interpreter',
    ])

    assert sys.prefix in result.stdout + result.stderr
    assert (result.returncode == 0) is (hook_exit == 0)
    head = git_api._run_git(['rev-parse', '--verify', 'HEAD'])
    assert (head.returncode == 0) is (hook_exit == 0)
    assert os.environ['PATH'] == parent_path
