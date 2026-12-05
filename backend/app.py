"""Flask application for the Chami CMS — app creation + static file serving."""

import os
import secrets
from urllib.parse import urlparse
from flask import Flask, abort, request, send_from_directory
from flask import jsonify, session

from backend.data import BASE_DIR, DATA_DIR, ESSAYS_DIR, IMAGES_DIR

app = Flask(__name__)
_secret = os.environ.get('FLASK_SECRET_KEY', '')
if _secret:
    app.secret_key = _secret
else:
    app.secret_key = secrets.token_hex(32)
    if not app.config.get('TESTING'):
        print('WARNING: FLASK_SECRET_KEY not set — using random key (sessions reset on restart)')

app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['PERMANENT_SESSION_LIFETIME'] = 86400  # 24 hours
_secure_cookie = os.environ.get('SESSION_COOKIE_SECURE', '').strip().lower()
app.config['SESSION_COOKIE_SECURE'] = _secure_cookie in ('1', 'true', 'yes', 'on')
_trusted_origin_env = os.environ.get(
    'TRUSTED_ORIGINS',
    'http://localhost,http://localhost:5000,http://127.0.0.1:5000',
)
app.config['TRUSTED_ORIGINS'] = tuple(
    value.strip().rstrip('/')
    for value in _trusted_origin_env.split(',')
    if value.strip()
)

_PUBLIC_DATA_FILES = frozenset({
    'about.json', 'contact.json', 'essays_public.json', 'experience.json', 'friends.json',
    'music.json', 'photos.json', 'photo_stories.json', 'stack.json',
    'tracks.json', 'work.json', 'giscus.css', 'giscus-dark.css',
    'support.json', 'stories.json',
})
_STATIC_MAX_AGE = 31536000


# ── Auth guard: all /api/* requires login except /api/login (skipped in test mode) ──
@app.before_request
def _require_auth():
    if app.config.get('TESTING'):
        return None
    if request.path == '/api/login':
        return None
    if request.path.startswith('/api/') and not session.get('authenticated'):
        return jsonify({"error": "Unauthorized"}), 401


# ── CSRF check: reject cross-origin state-changing requests ──
def _normalize_origin(value):
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.netloc:
        return ''
    return f'{parsed.scheme.lower()}://{parsed.netloc.lower()}'


def _trusted_origins():
    configured = app.config.get('TRUSTED_ORIGINS', ())
    if isinstance(configured, str):
        configured = configured.split(',')
    return frozenset(
        normalized
        for value in configured
        if (normalized := _normalize_origin(str(value).strip()))
    )


@app.before_request
def _csrf_check():
    if request.method in ('POST', 'PUT', 'DELETE', 'PATCH'):
        source = request.headers.get('Origin') or request.headers.get('Referer', '')
        if source and _normalize_origin(source) not in _trusted_origins():
            return jsonify({"error": "CSRF check failed"}), 403


# ── Admin UI ──
@app.route('/')
def admin_panel():
    return send_from_directory(BASE_DIR, 'admin.html')


# ── Static file serving (for index.html preview) ──
@app.route('/assets/<path:filename>')
def serve_assets(filename):
    from backend.asset_cache import asset_fingerprint, asset_path
    path = asset_path(BASE_DIR, '/assets/' + filename)
    fingerprinted = (
        path is not None and path.is_file()
        and request.args.get('v') == asset_fingerprint(path)
    )
    response = send_from_directory(
        os.path.join(BASE_DIR, 'assets'), filename,
        max_age=_STATIC_MAX_AGE if fingerprinted else 0,
    )
    if fingerprinted:
        response.cache_control.immutable = True
    return response


@app.route('/data/<path:filename>')
def serve_data(filename):
    if filename not in _PUBLIC_DATA_FILES:
        abort(404)
    return send_from_directory(DATA_DIR, filename, max_age=300)


@app.route('/images/<path:filename>')
def serve_images(filename):
    return send_from_directory(IMAGES_DIR, filename, max_age=_STATIC_MAX_AGE)


@app.route('/index.html')
def serve_index():
    return send_from_directory(BASE_DIR, 'index.html', max_age=300)


@app.route('/essays/<path:filename>')
def serve_essay(filename):
    # Clean URLs: /essays/<slug> resolves to the generated <slug>.html file.
    if not os.path.isfile(os.path.join(ESSAYS_DIR, filename)) \
            and os.path.isfile(os.path.join(ESSAYS_DIR, filename + '.html')):
        filename += '.html'
    return send_from_directory(ESSAYS_DIR, filename, max_age=300)


@app.route('/music/<path:filename>')
def serve_music(filename):
    return send_from_directory(os.path.join(BASE_DIR, 'music'), filename, max_age=_STATIC_MAX_AGE)


@app.route('/tracks/<path:filename>')
def serve_tracks(filename):
    return send_from_directory(os.path.join(BASE_DIR, 'tracks'), filename, max_age=_STATIC_MAX_AGE)


# Routes for root-level public pages and generated feeds.
_ROOTS = ['rss.xml', 'sitemap.xml', 'archive.html', 'map.html', 'shelf.html']
for _f in _ROOTS:
    _ep = f'serve_{_f.replace(".", "_")}'
    app.add_url_rule(f'/{_f}', _ep, lambda _f=_f: send_from_directory(BASE_DIR, _f, max_age=300))


# Register all API routes after app creation, without route modules importing the app.
from backend import auth  # noqa: E402
from backend.routes import register_blueprints  # noqa: E402

register_blueprints(app)
app.register_blueprint(auth.bp)
