# -*- coding: utf-8 -*-
"""Unit-tests for the database build-script (src/build.py)."""

# pylint: disable=protected-access, use-implicit-booleaness-not-comparison

from datetime import datetime
from types import SimpleNamespace

import pytest
from netaddr import IPNetwork

import build


class _FakeQuery:
    """Mimics the peeringdb queryset returned by ``pdb.all(...)``."""

    def __init__(self, result):
        self._result = result

    def filter(self, **_kwargs):
        return self

    def first(self):
        return self._result

    def __iter__(self):
        return iter(self._result)


class FakePDB:
    """Mimics ``peeringdb.client.Client`` well enough for ``ASN``."""

    def __init__(self, network=None, org=None, contacts=None):
        self.network = network
        self.org = org
        self.contacts = contacts or []

    def all(self, resource_type):
        name = resource_type.__name__
        if name == 'Network':
            return _FakeQuery(self.network)
        if name == 'Organization':
            return _FakeQuery(self.org)
        if name == 'NetworkContact':
            return _FakeQuery(self.contacts)
        raise AssertionError(f'unexpected resource type: {resource_type}')


def make_network(**overrides):
    """Create a fake peeringdb ``Network`` row with sensible defaults."""
    attrs = {
        'id': 1,
        'org_id': 10,
        'status': 'ok',
        'name': 'TestNet',
        'aka': 'alias',
        'name_long': 'Test Network',
        'irr_as_set': 'AS-TEST',
        'website': 'https://example.com',
        'social_media': None,
        'looking_glass': None,
        'route_server': None,
        'notes': None,
        'info_traffic': None,
        'info_ratio': None,
        'info_scope': None,
        'info_types': None,
        'info_prefixes4': None,
        'info_prefixes6': None,
        'info_unicast': None,
        'info_multicast': None,
        'info_ipv6': None,
        'info_never_via_route_servers': None,
        'policy_url': None,
        'policy_general': None,
        'policy_locations': None,
        'policy_ratio': None,
        'policy_contracts': None,
        'status_dashboard': None,
        'rir_status': None,
        'rir_status_updated': None,
    }
    attrs.update(overrides)
    return SimpleNamespace(**attrs)


def make_org(**overrides):
    """Create a fake peeringdb ``Organization`` row with sensible defaults."""
    attrs = {
        'status': 'ok',
        'address1': 'Street 1',
        'address2': None,
        'city': 'Vienna',
        'state': None,
        'zipcode': '1010',
        'country': SimpleNamespace(code='AT'),
        'suite': None,
        'floor': None,
        'latitude': '48.2082',
        'longitude': '16.3738',
        'name': 'TestOrg',
        'aka': None,
        'name_long': 'Test Organization',
        'website': 'https://org.example.com',
        'social_media': None,
        'notes': None,
    }
    attrs.update(overrides)
    return SimpleNamespace(**attrs)


def make_contact(role='noc', name='NOC', phone='+1', email='noc@example.com', url=''):
    return SimpleNamespace(role=role, name=name, phone=phone, email=email, url=url)


@pytest.fixture(autouse=True)
def empty_pdb():
    build.pdb = FakePDB()
    yield
    build.pdb = None


def test_env_bool_missing_uses_default():
    assert build._env_bool('GEOIP_TEST_UNSET_XYZ', True) is True
    assert build._env_bool('GEOIP_TEST_UNSET_XYZ', False) is False


@pytest.mark.parametrize('value', ['1', 'true', 'yes', 'on', 'TRUE', ' On '])
def test_env_bool_truthy(value, monkeypatch):
    monkeypatch.setenv('GEOIP_TEST_BOOL', value)
    assert build._env_bool('GEOIP_TEST_BOOL', False) is True


@pytest.mark.parametrize('value', ['0', 'false', 'no', 'off', '', 'random'])
def test_env_bool_falsy(value, monkeypatch):
    monkeypatch.setenv('GEOIP_TEST_BOOL', value)
    assert build._env_bool('GEOIP_TEST_BOOL', True) is False


def test_empty_none_returns_empty_string():
    assert build._empty(None) == ''


@pytest.mark.parametrize('value', ['', 0, False, 'x', [], {}])
def test_empty_passthrough(value):
    assert build._empty(value) == value


def test_serialize_nets_sorts_networks():
    networks = [
        IPNetwork('192.168.0.0/16'),
        IPNetwork('10.0.0.0/8'),
    ]
    assert build.serialize_nets(networks) == ['10.0.0.0/8', '192.168.0.0/16']


def test_serialize_nets_empty():
    assert build.serialize_nets([]) == []


def test_asn_without_info():
    asn = build.ASN(13335)
    assert asn.info == {}
    assert asn.info_small == {}
    assert asn.organization == {}
    assert asn.organization_small == {}
    assert asn.contacts == {}
    assert asn.contacts_small == {}


def test_asn_info_full():
    build.pdb = FakePDB(network=make_network(
        rir_status_updated=datetime(2024, 1, 2, 3, 4, 5),
        name='Cloudflare',
        website='https://www.cloudflare.com',
    ))
    info = build.ASN(13335).info
    assert info['name'] == 'Cloudflare'
    assert info['website'] == 'https://www.cloudflare.com'
    assert info['rir_status_updated'] == '2024-01-02 03:04:05'
    assert info['social_media'] == ''
    assert info['notes'] == ''


def test_asn_info_small():
    build.pdb = FakePDB(network=make_network(
        name='Cloudflare',
        name_long='Cloudflare, Inc.',
        website='https://www.cloudflare.com',
    ))
    assert build.ASN(13335).info_small == {
        'name': 'Cloudflare',
        'name_long': 'Cloudflare, Inc.',
        'website': 'https://www.cloudflare.com',
    }


def test_asn_organization():
    build.pdb = FakePDB(network=make_network(), org=make_org())
    org = build.ASN(13335).organization
    assert org['country'] == 'AT'
    assert org['city'] == 'Vienna'
    assert org['latitude'] == 48.2082
    assert org['longitude'] == 16.3738
    assert org['address2'] == ''


def test_asn_organization_none_coordinates():
    build.pdb = FakePDB(network=make_network(), org=make_org(latitude=None, longitude=None))
    org = build.ASN(13335).organization
    assert org['latitude'] == 0.0
    assert org['longitude'] == 0.0


def test_asn_organization_small():
    build.pdb = FakePDB(network=make_network(), org=make_org())
    assert build.ASN(13335).organization_small == {
        'name': 'TestOrg',
        'name_long': 'Test Organization',
        'country': 'AT',
        'state': '',
        'city': 'Vienna',
        'latitude': 48.2082,
        'longitude': 16.3738,
        'website': 'https://org.example.com',
    }


def test_asn_contacts():
    build.pdb = FakePDB(network=make_network(), contacts=[
        make_contact(role='NOC', name='NOC Team', email='noc@example.com'),
        make_contact(role='Abuse', name='Abuse Team', email='abuse@example.com'),
    ])
    contacts = build.ASN(13335).contacts
    assert set(contacts) == {'noc', 'abuse'}
    assert contacts['noc']['name'] == 'NOC Team'
    assert contacts['abuse']['email'] == 'abuse@example.com'


def test_asn_contacts_small():
    build.pdb = FakePDB(network=make_network(), contacts=[
        make_contact(role='NOC', name='NOC Team', email='noc@example.com', phone='+1', url='x'),
    ])
    assert build.ASN(13335).contacts_small == {
        'noc': {'name': 'NOC Team', 'email': 'noc@example.com'},
    }


def test_asn_summarize_networks():
    asn = build.ASN(13335)
    asn.ip4 = [IPNetwork('192.168.0.0/24'), IPNetwork('192.168.1.0/24')]
    asn.ip6 = [IPNetwork('2001:db8::/32')]
    asn.summarize_networks()

    assert asn.ip4 == [IPNetwork('192.168.0.0/23')]
    assert asn.ip4_count == 512
    assert asn.ip6_count == 2 ** 96
