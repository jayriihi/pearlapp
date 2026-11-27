import unittest
import os
import subprocess
import sys
from unittest.mock import patch

from flask import render_template

from app import app


class NavigationTests(unittest.TestCase):
    def render_nav(self, origin, **settings):
        config = {'NAVIGATION_ENV': 'development', 'GOLF_BASE_URL': None, 'GOLF_DEV_PORT': 5002}
        config.update(settings)
        with patch.dict(app.config, config), app.test_request_context(base_url=origin):
            return render_template('base.html')

    def test_local_hosts_keep_navigation_on_the_same_machine(self):
        for host in ('localhost', '127.0.0.1', '10.1.2.3', 'workstation.local', '[::1]'):
            with self.subTest(host=host):
                html = self.render_nav(f'http://{host}:5001')
                self.assertIn(f'href="http://{host}:5002/golf-map/mid-ocean">Golf</a>', html)

    def test_public_host_retains_production_destination(self):
        html = self.render_nav('https://pearl.upwindsports.com')
        self.assertIn('href="https://golf.upwindsports.com/golf-map/mid-ocean">Golf</a>', html)

    def test_production_and_staging_do_not_infer_local_destinations(self):
        for env in ('production', 'staging'):
            html = self.render_nav('http://localhost:5001', NAVIGATION_ENV=env)
            self.assertIn('href="https://golf.upwindsports.com/golf-map/mid-ocean">Golf</a>', html)

    def test_base_url_override_and_custom_local_port(self):
        html = self.render_nav('http://localhost:5001', GOLF_BASE_URL='https://golf.example.test/')
        self.assertIn('href="https://golf.example.test/golf-map/mid-ocean">Golf</a>', html)
        html = self.render_nav('https://localhost:5001', GOLF_DEV_PORT=5012)
        self.assertIn('href="https://localhost:5012/golf-map/mid-ocean">Golf</a>', html)

    def test_map_branding_and_back_link_use_the_local_dashboard_route(self):
        html = app.test_client().get('/wind-map', base_url='http://10.1.2.3:5001').text
        self.assertIn('class="wordmark" href="/winds/1"', html)
        self.assertIn('id="back-to-pearl" href="/winds/1"', html)

    def test_unset_app_env_defaults_to_production_navigation_even_on_private_host(self):
        environment = {key: value for key, value in os.environ.items()
                       if key not in {'APP_ENV', 'GOLF_BASE_URL'}}
        subprocess.run([sys.executable, '-c', """
from app import app
from app.navigation import golf_entry_url
assert app.config['NAVIGATION_ENV'] == 'production'
with app.test_request_context(base_url='http://127.0.0.1:8000'):
    assert golf_entry_url() == 'https://golf.upwindsports.com/golf-map/mid-ocean'
"""], env=environment, check=True, capture_output=True)
