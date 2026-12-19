# -*- coding: utf-8 -*-
"""Unit-tests for the HTTP API (src/api/main.py)."""

# pylint: disable=protected-access, redefined-outer-name

from json import loads as json_loads

import pytest

import main


@pytest.fixture(autouse=True)
def _reset_asn_data():
    main.ASN_DATA = {}
    yield


@pytest.fixture
def client():
    main.app.testing = True
    return main.app.test_client()


class _FakeMMDB:
    """Mimics ``maxminddb.open_database`` as a context-manager."""

    def __init__(self, data):
        self._data = data

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, _ip):
        return self._data


def test_response_json():
    resp = main._response_json(code=400, data={'msg': 'Invalid IP provided'})
    assert resp.status_code == 400
    assert resp.mimetype == 'application/json'
    assert json_loads(resp.get_data(as_text=True)) == {'msg': 'Invalid IP provided'}


def test_ip_to_asn_invalid(client, mocker):
    mocker.patch.object(main, 'valid_public_ip', return_value=False)
    resp = client.get('/api/ip/not-an-ip')
    assert resp.status_code == 400
    assert resp.json['msg'] == 'Invalid IP provided'


def test_ip_to_asn_ipv4(client, mocker):
    mocker.patch.object(main, 'valid_public_ip', return_value=True)
    mocker.patch.object(main, 'valid_ip4', return_value=True)
    mocker.patch.object(
        main.maxminddb,
        'open_database',
        return_value=_FakeMMDB({'asn': 13335, 'organization': {'name': 'Cloudflare'}}),
    )

    resp = client.get('/api/ip/1.1.1.1')
    assert resp.status_code == 200
    assert resp.json['asn'] == 13335


def test_ip_to_asn_ipv6(client, mocker):
    mocker.patch.object(main, 'valid_public_ip', return_value=True)
    mocker.patch.object(main, 'valid_ip4', return_value=False)
    mocker.patch.object(
        main.maxminddb,
        'open_database',
        return_value=_FakeMMDB({'asn': 13335}),
    )

    resp = client.get('/api/ip/2606:4700:4700::1111')
    assert resp.status_code == 200
    assert resp.json['asn'] == 13335


def test_ip_to_asn_strips_ipv4_mapped_prefix(client, mocker):
    mocker.patch.object(main, 'valid_public_ip', return_value=True)
    mocker.patch.object(main, 'valid_ip4', return_value=True)
    mocker.patch.object(
        main.maxminddb,
        'open_database',
        return_value=_FakeMMDB({'asn': 13335}),
    )

    resp = client.get('/api/ip/::ffff:1.1.1.1')
    assert resp.status_code == 200
    assert resp.json['asn'] == 13335


def test_asn_lookup_invalid(client, mocker):
    mocker.patch.object(main, 'valid_asn', return_value=False)
    resp = client.get('/api/asn/not-an-asn')
    assert resp.status_code == 400
    assert resp.json['msg'] == 'Invalid ASN provided'


def test_asn_lookup_found(client, mocker):
    mocker.patch.object(main, 'valid_asn', return_value=True)
    main.ASN_DATA = {'13335': {'organization': {'name': 'Cloudflare'}}}

    resp = client.get('/api/asn/13335')
    assert resp.status_code == 200
    assert resp.json['organization']['name'] == 'Cloudflare'


def test_asn_lookup_not_found(client, mocker):
    mocker.patch.object(main, 'valid_asn', return_value=True)
    main.ASN_DATA = {}

    resp = client.get('/api/asn/999999')
    assert resp.status_code == 404
    assert resp.json['msg'] == 'Provided ASN not found'


def test_catch_base_redirects(client):
    resp = client.get('/')
    assert resp.status_code == 302
    assert resp.headers['Location'] == 'https://geoip.oxl.app/api/ip'


def test_catch_all_redirects(client):
    resp = client.get('/some/random/path')
    assert resp.status_code == 302
    assert resp.headers['Location'] == 'https://geoip.oxl.app/api/ip'
