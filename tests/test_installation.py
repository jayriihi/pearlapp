"""Installation identity/assets/navigation; no network, GIS or image dependency."""
import json
from pathlib import Path
from html.parser import HTMLParser
import re
import struct
import unittest
from unittest.mock import patch
from flask import render_template

ROOT = Path(__file__).resolve().parents[1]
IS_PEARL = (ROOT / 'app/templates/base.html').exists()
if IS_PEARL:
    from app import app
else:
    from app import create_app
    app = create_app()


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.source = 'pearl' if IS_PEARL else 'golf'

    def page(self, origin='https://example.test', **settings):
        with patch.dict(app.config, settings), app.test_request_context(base_url=origin):
            if IS_PEARL:
                return render_template('base.html')
            return self.client.get('/golf-map/port-royal?hole=5', base_url=origin).text

    def config(self, html):
        return json.loads(re.search(r'<script id="install-config"[^>]*>(.*?)</script>', html).group(1))

    def test_stable_manifest_and_all_icon_dimensions(self):
        with self.client.get('/manifest.webmanifest') as r:
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.mimetype, 'application/manifest+json')
            m=json.loads(r.data)
        self.assertEqual((m['id'],m['scope'],m['start_url'],m['display']), ('/','/','/','standalone'))
        self.assertEqual(m['name'], 'Live Winds' if IS_PEARL else 'Bermuda Golf')
        self.assertEqual(m['short_name'], 'Live Winds' if IS_PEARL else 'Bermuda Golf')
        self.assertEqual({i['purpose'] for i in m['icons']}, {'any','maskable'})
        self.assertEqual({i['sizes'] for i in m['icons'] if i['purpose']=='any'}, {'192x192','512x512'})
        for icon in m['icons']:
            with self.client.get(icon['src']) as r:
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.mimetype,'image/png')
                self.assertEqual(r.data[:8],b'\x89PNG\r\n\x1a\n')
                size=struct.unpack('>II',r.data[16:24])
                self.assertEqual(icon['sizes'],f'{size[0]}x{size[1]}')
        self.assertNotIn('install=',json.dumps(m))

    def test_apple_touch_and_favicon_dimensions(self):
        expected = ({f'apple-touch-logo-{n}x{n}_v3.png': n for n in [120,152,167,180,1024]}
                    if IS_PEARL else {f'golf-apple-touch-{n}.png': n for n in [120,152,167,180]})
        expected.update({'favicon-16x16.png':16,'favicon-32x32.png':32})
        for filename,size in expected.items():
            with self.client.get('/static/icons/'+filename) as r:
                self.assertEqual(r.status_code,200)
                self.assertEqual(struct.unpack('>II',r.data[16:24]),(size,size))
        with self.client.get('/static/icons/favicon.ico') as r:
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.data[:4],b'\x00\x00\x01\x00')

    def test_ui_and_local_icon_references(self):
        html=self.page()
        self.assertIn('rel="manifest"',html)
        self.assertIn('aria-labelledby="install-title"',html)
        self.assertIn('id="install-close"',html)
        self.assertIn('id="install-handoff" class="install-link" target="_self" rel="noopener"',html)
        c=self.config(html)
        self.assertEqual(c['app'],self.source)
        self.assertEqual(set(c['apps']),{'pearl','golf'})
        self.assertEqual(c['apps']['pearl']['name'], 'Pearl Live Winds')
        self.assertEqual(c['apps']['golf']['name'], 'Bermuda Golf')
        for item in c['apps'].values():
            with self.client.get(item['icon']) as r:self.assertEqual(r.status_code,200)
        if IS_PEARL:
            self.assertLess(html.index('data-install-open'),html.index('>About</a>'))
            self.assertIn('content="Live Winds"',html)
        else:
            self.assertEqual(html.count('<option value="__install__" data-install-entry hidden>Install App</option>'),1)
            self.assertLess(html.index('value="mid-ocean"'),html.index('value="__install__"'))

    def test_visual_guide_has_no_address_or_editable_controls(self):
        html = self.page()
        dialog = html.split('<dialog id="install-dialog"', 1)[1].split('</dialog>', 1)[0]
        for removed in ['<input', 'install-copy', 'install-url', 'Application address']:
            self.assertNotIn(removed, dialog)
        for expected in ['id="install-selection"', 'id="install-back"', 'id="install-ios"',
                         'id="install-ios-title"', 'Look for this option in the Share menu.',
                         'Tap Share', "Can't see Share? Tap the browser menu first.", 'Browser menu',
                         'Scroll down or tap View More to find it.', 'Tap Add to Home Screen',
                         'Tap Add', "You're all set!", "Can't find these options?", '<svg']:
            self.assertIn(expected, dialog)
        self.assertIn('<details id="install-help" hidden>', dialog)

    def test_dialog_icons_are_deferred_and_android_matches_current_chrome(self):
        html=self.page()
        class Images(HTMLParser):
            def __init__(self): super().__init__(); self.icons=[]
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if tag=='img' and 'data-install-icon' in attrs:self.icons.append(attrs)
        parser=Images();parser.feed(html)
        self.assertEqual(len(parser.icons),2)
        self.assertTrue(all('src' not in icon and 'srcset' not in icon for icon in parser.icons))
        android=html.split('<ol id="install-android"',1)[1].split('</ol>',1)[0]
        self.assertIn('Tap More',android)
        self.assertIn('Tap Install and create shortcut',android)
        self.assertIn('Tap Install',android)
        self.assertNotIn('Tap Install app',android)

    def test_handoff_preserves_phase_one_navigation(self):
        settings={'NAVIGATION_ENV':'development'}
        settings.update({'GOLF_BASE_URL':None,'GOLF_DEV_PORT':5002} if IS_PEARL else {'PEARL_BASE_URL':None,'PEARL_DEV_PORT':5001})
        for host in ['localhost','127.0.0.1','10.1.2.3','workstation.local','[::1]']:
            origin=f'http://{host}:{5001 if IS_PEARL else 5002}'
            c=self.config(self.page(origin,**settings))
            self.assertEqual(c['apps']['golf' if IS_PEARL else 'pearl']['url'],
                f'http://{host}:{5002 if IS_PEARL else 5001}'+('/golf-map/mid-ocean' if IS_PEARL else '/winds/1'))
        settings['NAVIGATION_ENV']='production'
        c=self.config(self.page('http://10.1.2.3',**settings))
        expected='https://golf.upwindsports.com/golf-map/mid-ocean' if IS_PEARL else 'https://pearl.upwindsports.com/winds/1'
        self.assertEqual(c['apps']['golf' if IS_PEARL else 'pearl']['url'],expected)
        settings['GOLF_BASE_URL' if IS_PEARL else 'PEARL_BASE_URL']='https://review.example.test/'
        c=self.config(self.page(**settings))
        self.assertTrue(c['apps']['golf' if IS_PEARL else 'pearl']['url'].startswith('https://review.example.test/'))

    def test_launch_and_existing_direct_links(self):
        if IS_PEARL:
            self.assertEqual(self.client.get('/').location,'/winds/1')
            self.assertEqual(self.client.get('/home').location,'/winds/1')
            html=self.client.get('/wind-map').text
            self.assertIn('rel="manifest"',html)
            self.assertIn('name="apple-mobile-web-app-title" content="Live Winds"',html)
            self.assertNotIn('id="install-dialog"',html)
            self.assertNotIn('data-install-open',html)
            for size in [120,152,167,180,1024]:
                with self.client.get(f'/static/icons/apple-touch-logo-{size}x{size}_v3.png') as r:self.assertEqual(r.status_code,200)
        else:
            self.assertEqual(self.client.get('/').location,'/golf-map/mid-ocean')
            for course in ['port-royal','mid-ocean']:
                for suffix in ['', '?hole=5', '?hole=18&install=1']:
                    r=self.client.get('/golf-map/'+course+suffix)
                    self.assertEqual(r.status_code,200)
                    self.assertIn(f'<option value="{course}" selected>',r.text)
