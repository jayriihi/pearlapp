"""Browser/app-local analytics preferences; no GA property or filter changes."""
from urllib.parse import unquote, urlsplit

from flask import make_response, render_template, request, url_for


def register_analytics_preferences(app, app_id):
    @app.context_processor
    def analytics_preferences_context():
        return {'analytics_preferences': {
            'key': f'upwind:analytics:excluded:{app_id}:v1',
            'cookie': f'upwind_analytics_excluded_{app_id}',
            'url': url_for('analytics_preferences_page'),
        }}

    @app.get('/analytics-preferences')
    def analytics_preferences_page():
        fallback = url_for('winds', hours=1) if app_id == 'pearl' else url_for('course_map', course_id='mid-ocean')
        return_to = request.args.get('return_to', fallback)
        # Keep the return inside this app's origin/scope, including in standalone.
        try:
            decoded = unquote(return_to)
            parsed = urlsplit(decoded)
            if (not decoded.startswith('/') or decoded.startswith('//') or parsed.scheme or parsed.netloc
                    or '\\' in decoded or any(ord(char) < 32 for char in decoded)
                    or parsed.path == '/analytics-preferences'):
                return_to = fallback
        except ValueError:
            return_to = fallback
        response = make_response(render_template(
            'analytics_preferences.html', return_to=return_to,
            app_name='Live Winds' if app_id == 'pearl' else 'Bermuda Golf',
        ))
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return response
