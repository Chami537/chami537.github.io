from backend.routes import ai, about, contact, dashboard, experience, essays, friends, git_api, health, music, photos, readme, stack, stories, tracks, work

_BLUEPRINTS = (
    ai.bp, about.bp, contact.bp, dashboard.bp, experience.bp, essays.bp, friends.bp,
    git_api.bp, health.bp, music.bp, photos.bp, readme.bp, stack.bp, stories.bp, tracks.bp, work.bp,
)


def register_blueprints(app):
    """Register all API blueprints on an application instance."""
    for blueprint in _BLUEPRINTS:
        app.register_blueprint(blueprint)
