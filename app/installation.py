"""Independent manifest and installation metadata; no live-data or caching hooks."""
from flask import send_from_directory, url_for


def register_installation(app, source_app):
    @app.get('/manifest.webmanifest')
    def installation_manifest():
        return send_from_directory(app.static_folder, 'manifest.webmanifest',
                                   mimetype='application/manifest+json', max_age=0)

    @app.context_processor
    def installation_context():
        if source_app == 'pearl':
            from app.navigation import golf_entry_url
            urls = {'pearl': url_for('winds', hours=1), 'golf': golf_entry_url()}
        else:
            from app.navigation import pearl_dashboard_url
            # Pearl's root redirect intentionally does not forward query strings.
            pearl = pearl_dashboard_url().rstrip('/') + '/winds/1'
            urls = {'pearl': pearl, 'golf': url_for('course_map', course_id='mid-ocean')}
        return {'installation': {'app': source_app, 'apps': {
            key: {'name': name, 'url': urls[key],
                  'icon': url_for('static', filename=f'icons/{key}-app-192.png')}
            for key, name in (('pearl', 'Pearl Live Winds'), ('golf', 'Bermuda Golf'))
        }}}
