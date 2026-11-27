"""Cross-app links; Pearl and Golf remain independent Flask applications."""
from ipaddress import ip_address
from urllib.parse import urlsplit, urlunsplit

from flask import current_app, request


def golf_entry_url():
    path = '/golf-map/mid-ocean'
    configured_base = current_app.config['GOLF_BASE_URL']
    if configured_base:
        return configured_base.rstrip('/') + path

    hostname = urlsplit(request.host_url).hostname
    local_host = hostname == 'localhost' or hostname.endswith(('.localhost', '.local'))
    try:
        address = ip_address(hostname)
        local_host = address.is_private or address.is_loopback
    except ValueError:
        pass

    if local_host and current_app.config['NAVIGATION_ENV'] == 'development':
        host = f'[{hostname}]' if ':' in hostname else hostname
        return urlunsplit((request.scheme, f"{host}:{current_app.config['GOLF_DEV_PORT']}", path, '', ''))
    return 'https://golf.upwindsports.com' + path
