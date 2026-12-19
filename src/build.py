#!/usr/bin/env python3
# LICENSE: GPLv3
# COPYRIGHT: Rath Pascal

# DATA sources:
#  IP to ASN
#    https://thyme.apnic.net/.combined/
#    https://bgp.nsrc.org/REN/.combined/
#  ASN infos
#    https://www.peeringdb.com/

# NOTE: for automated runs you might want to export the env-var 'PYTHONUNBUFFERED=1' beforehand

import logging
from pathlib import Path
from urllib.request import urlretrieve
from os import remove as remove_file
from os import chdir, environ
from json import dumps as json_dumps
from subprocess import run as subprocess_run
from sys import exit as sys_exit
from datetime import datetime
from zipfile import ZipFile, ZIP_DEFLATED

from anybadge import Badge
from netaddr import IPNetwork, cidr_merge, IPSet
from mmdb_writer import MMDBWriter
from peeringdb import resource
from peeringdb.client import Client as PeeringDBClient

def _env_bool(name: str, default: bool) -> bool:
    val = environ.get(name)
    if val is None:
        return default

    return val.strip().lower() in ('1', 'true', 'yes', 'on')


# main switches
IPv4 = _env_bool('GEOIP_IPV4', True)
IPv6 = _env_bool('GEOIP_IPV6', True)
PROGRESS = _env_bool('GEOIP_PROGRESS', False)  # enable for debugging
REFRESH_DATA = _env_bool('GEOIP_REFRESH', True)
MMDB = _env_bool('GEOIP_MMDB', True)
JSON = _env_bool('GEOIP_JSON', True)

OUT_DIR = Path(environ.get('GEOIP_OUT_DIR', '/var/local/geoip'))

# you may not need to modify those
WORK_DIR = Path(environ.get('GEOIP_WORK_DIR', f"{environ['HOME']}/.local/cache/geoip-asn"))
STATUS_INTERVAL = 10_000
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DESCRIPTION = 'OXL ASN Database - geoip.oxl.app (BSD 3-Clause License)'
BGP_SOURCE = 'https://thyme.apnic.net/.combined'
DATA_FILE_IP4 = WORK_DIR / 'data-raw-table_ip4.tsv'
DATA_FILE_IP6 = WORK_DIR / 'data-raw-table_ip6.tsv'
PDB_FILE = WORK_DIR / 'peeringdb.sqlite3'
DUMP_FILE_IP4_MMDB_FULL = OUT_DIR / 'asn_ipv4_full.mmdb'
DUMP_FILE_IP4_MMDB_SMALL = OUT_DIR / 'asn_ipv4_small.mmdb'
DUMP_FILE_IP6_MMDB_FULL = OUT_DIR / 'asn_ipv6_full.mmdb'
DUMP_FILE_IP6_MMDB_SMALL = OUT_DIR / 'asn_ipv6_small.mmdb'
DUMP_FILE_ALL_JSON_FULL = OUT_DIR / 'asn_full.json'
DUMP_FILE_ALL_JSON_SMALL = OUT_DIR / 'asn_small.json'
DUMP_FILE_IP4_JSON_FULL = OUT_DIR / 'asn_ipv4_full.json'
DUMP_FILE_IP4_JSON_SMALL = OUT_DIR / 'asn_ipv4_small.json'
DUMP_FILE_IP6_JSON_FULL = OUT_DIR / 'asn_ipv6_full.json'
DUMP_FILE_IP6_JSON_SMALL = OUT_DIR / 'asn_ipv6_small.json'


def _empty(v: any) -> any:
    if v is None:
        return ''

    return v


def serialize_nets(networks: list[IPNetwork]) -> list:
    networks = [str(_) for _ in networks]
    networks.sort()
    return networks


class ASN:
    def __init__(self, asn_id: int):
        # pylint: disable=E1101
        self.id = asn_id
        self.ip4 = []
        self.ip6 = []
        self.ip4_ipset = IPSet()
        self.ip6_ipset = IPSet()
        self.ip4_count = 0
        self.ip6_count = 0
        self._info = pdb.all(resource.Network).filter(asn=asn_id).first()
        if self._info is None:
            self._org = None
            self._contacts = []

        else:
            self._org = pdb.all(resource.Organization).filter(id=self._info.org_id).first()
            self._contacts = list(pdb.all(resource.NetworkContact).filter(net_id=self._info.id))

    @property
    def info(self) -> dict:
        # from django_peeringdb.models.concrete import Network
        if self._info is None:
            return {}

        rir_updated = ''
        if self._info.rir_status_updated is not None:
            rir_updated = self._info.rir_status_updated.strftime(DATETIME_FORMAT)

        return dict(
            status=_empty(self._info.status),
            name=_empty(self._info.name),
            aka=_empty(self._info.aka),
            name_long=_empty(self._info.name_long),
            irr_as_set=_empty(self._info.irr_as_set),
            website=_empty(self._info.website),
            social_media=_empty(self._info.social_media),
            looking_glass=_empty(self._info.looking_glass),
            route_server=_empty(self._info.route_server),
            notes=_empty(self._info.notes),
            info_traffic=_empty(self._info.info_traffic),
            info_ratio=_empty(self._info.info_ratio),
            info_scope=_empty(self._info.info_scope),
            info_types=_empty(self._info.info_types),
            info_prefixes4=_empty(self._info.info_prefixes4),
            info_prefixes6=_empty(self._info.info_prefixes6),
            info_unicast=_empty(self._info.info_unicast),
            info_multicast=_empty(self._info.info_multicast),
            info_ipv6=_empty(self._info.info_ipv6),
            info_never_via_route_servers=_empty(self._info.info_never_via_route_servers),
            policy_url=_empty(self._info.policy_url),
            policy_general=_empty(self._info.policy_general),
            policy_locations=_empty(self._info.policy_locations),
            policy_ratio=_empty(self._info.policy_ratio),
            policy_contracts=_empty(self._info.policy_contracts),
            status_dashboard=_empty(self._info.status_dashboard),
            rir_status=_empty(self._info.rir_status),
            rir_status_updated=rir_updated,
        )

    @property
    def info_small(self) -> dict:
        full = self.info
        if len(full) == 0:
            return full

        return dict(
            name=full['name'],
            name_long=full['name_long'],
            website=full['website'],
        )

    @property
    def organization(self) -> dict:
        # from django_peeringdb.models.abstract import OrganizationBase
        if self._org is None:
            return {}

        lat = 0.0 if self._org.latitude is None else float(self._org.latitude)
        long = 0.0 if self._org.longitude is None else float(self._org.longitude)

        return dict(
            status=_empty(self._org.status),
            address1=_empty(self._org.address1),
            address2=_empty(self._org.address2),
            city=_empty(self._org.city),
            state=_empty(self._org.state),
            zipcode=_empty(self._org.zipcode),
            country=_empty(self._org.country.code),
            suite=_empty(self._org.suite),
            floor=_empty(self._org.floor),
            latitude=lat,
            longitude=long,
            name=_empty(self._org.name),
            aka=_empty(self._org.aka),
            name_long=_empty(self._org.name_long),
            website=_empty(self._org.website),
            social_media=_empty(self._org.social_media),
            notes=_empty(self._org.notes),
        )

    @property
    def organization_small(self) -> dict:
        full = self.organization
        if len(full) == 0:
            return full

        return dict(
            name=full['name'],
            name_long=full['name_long'],
            country=full['country'],
            state=full['state'],
            city=full['city'],
            latitude=full['latitude'],
            longitude=full['longitude'],
            website=full['website'],
        )

    @property
    def contacts(self) -> dict:
        # from django_peeringdb.models.concrete import NetworkContact
        parsed_contacts = {}
        for contact in self._contacts:
            parsed_contacts[contact.role.lower()] = dict(
                name=_empty(contact.name),
                phone=_empty(contact.phone),
                email=_empty(contact.email),
                url=_empty(contact.url),
            )

        return parsed_contacts

    @property
    def contacts_small(self) -> dict:
        full = self.contacts
        if len(full) == 0:
            return full

        return {
            role: dict(
                name=contact['name'],
                email=contact['email'],
            ) for role, contact in full.items()
        }

    def summarize_networks(self):
        self.ip4 = cidr_merge(self.ip4)
        for n in self.ip4:
            self.ip4_ipset.add(n)

        self.ip4_count = sum(n.size for n in self.ip4)

        self.ip6 = cidr_merge(self.ip6)
        for n in self.ip6:
            self.ip6_ipset.add(n)

        self.ip6_count = sum(n.size for n in self.ip6)


def clean_file(_f: Path):
    if _f.is_file():
        remove_file(_f)


def cleanup():
    try:
        if IPv4:
            clean_file(DATA_FILE_IP4)

        if IPv6:
            clean_file(DATA_FILE_IP6)

    except FileNotFoundError:
        pass


if __name__ == '__main__':
    if not WORK_DIR.is_dir():
        WORK_DIR.mkdir(parents=True)

    chdir(WORK_DIR)

    mmdb_ip4_full = MMDBWriter(ip_version=4, description=DESCRIPTION)
    mmdb_ip6_full = MMDBWriter(ip_version=6, description=DESCRIPTION)
    mmdb_ip4_small = MMDBWriter(ip_version=4, description=DESCRIPTION)
    mmdb_ip6_small = MMDBWriter(ip_version=6, description=DESCRIPTION)
    json_all_full = {}
    json_all_small = {}
    json_ip4_full = {}
    json_ip4_small = {}
    json_ip6_full = {}
    json_ip6_small = {}


    if REFRESH_DATA or (not PDB_FILE.is_file() or PDB_FILE.stat().st_size < 10_000_000):
        print('\n### SYNCING PEERINGDB ###')
        if subprocess_run(['peeringdb', 'sync', '-q'], check=False).returncode != 0:
            print('FAILED TO SYNC PEERINGDB')
            sys_exit(1)


    if REFRESH_DATA or \
            (IPv4 and not Path(DATA_FILE_IP4).is_file()) or \
            (IPv6 and not Path(DATA_FILE_IP6).is_file()):
        print('\n### DOWNLOADING BGP-DATA ###')
        cleanup()

        if IPv4:
            urlretrieve(f'{BGP_SOURCE}/data-raw-table', DATA_FILE_IP4)

        if IPv6:
            urlretrieve(f'{BGP_SOURCE}/ipv6-raw-table', DATA_FILE_IP6)

    pdb = PeeringDBClient()
    asn_nets = {}
    if IPv4:
        c = 0
        print('\n### PARSING IPv4 ###')
        with open(DATA_FILE_IP4, 'r', encoding='utf8') as f:
            for line in f.readlines():
                if PROGRESS and c % STATUS_INTERVAL == 0:
                    print('PARSING', c)

                net, asn = line.strip().split('\t')
                asn = int(asn)
                if asn not in asn_nets:
                    asn_nets[asn] = ASN(asn)

                asn_nets[asn].ip4.append(IPNetwork(net))
                c += 1


    if IPv6:
        c = 0
        print('\n### PARSING IPv6 ###')
        with open(DATA_FILE_IP6, 'r', encoding='utf8') as f:
            for line in f.readlines():
                if PROGRESS and c % STATUS_INTERVAL == 0:
                    print('PARSING', c)

                # not tab separated :(
                net, asn = line.strip().split(' ', 1)
                asn = asn.strip()

                if not asn.isdigit():
                    # some bad data
                    continue

                asn = int(asn)

                if asn not in asn_nets:
                    asn_nets[asn] = ASN(asn)

                asn_nets[asn].ip6.append(IPNetwork(net))
                c += 1

    for asn in asn_nets.values():
        asn.summarize_networks()

    print('\n### ADDING ###')
    logging.getLogger('mmdb_writer').setLevel(logging.WARNING)
    c = 0
    for asn, data in asn_nets.items():
        if PROGRESS and c % STATUS_INTERVAL == 0:
            print('ADDING', c)

        # add additional ASN info below
        dump_ip_count = {
            'ipv4_count': data.ip4_count,
            'ipv6_count': data.ip6_count,
        }
        dump_full_data = {
            **dump_ip_count,
            'organization': data.organization,
            'info': data.info,
            'contacts': data.contacts,
        }
        dump_small_data = {
            **dump_ip_count,
            'organization': data.organization_small,
            'info': data.info_small,
            'contacts': data.contacts_small,
        }
        dump_mmdb_full = {'asn': asn, **dump_full_data}
        dump_mmdb_small = {'asn': asn, **dump_small_data}
        if IPv4:
            if MMDB:
                mmdb_ip4_full.insert_network(data.ip4_ipset, dump_mmdb_full)
                mmdb_ip4_small.insert_network(data.ip4_ipset, dump_mmdb_small)

            if JSON:
                json_ip4_full[asn] = {'ipv4': serialize_nets(data.ip4), **dump_full_data}
                json_ip4_small[asn] = {'ipv4': serialize_nets(data.ip4), **dump_small_data}

        if IPv6:
            if MMDB:
                mmdb_ip6_full.insert_network(data.ip6_ipset, dump_mmdb_full)
                mmdb_ip6_small.insert_network(data.ip6_ipset, dump_mmdb_small)

            if JSON:
                json_ip6_full[asn] = {'ipv6': serialize_nets(data.ip6), **dump_full_data}
                json_ip6_small[asn] = {'ipv6': serialize_nets(data.ip6), **dump_small_data}

        if IPv4 and IPv6 and JSON:
            json_all_full[asn] = {
                'ipv4': json_ip4_small[asn]['ipv4'],
                'ipv6': json_ip6_small[asn]['ipv6'],
                **dump_full_data,
            }
            json_all_small[asn] = {
                'ipv4': json_ip4_small[asn]['ipv4'],
                'ipv6': json_ip6_small[asn]['ipv6'],
                **dump_small_data,
            }

        c += 1

    print('\n### WRITING ###')

    if IPv4 and IPv6 and JSON:
        with open(DUMP_FILE_ALL_JSON_FULL, 'w', encoding='utf-8') as f:
            f.write(json_dumps(json_all_full))

        with open(DUMP_FILE_ALL_JSON_SMALL, 'w', encoding='utf-8') as f:
            f.write(json_dumps(json_all_small))

    if IPv4:
        if MMDB:
            clean_file(DUMP_FILE_IP4_MMDB_FULL)
            mmdb_ip4_full.to_db_file(str(DUMP_FILE_IP4_MMDB_FULL))
            del mmdb_ip4_full

            clean_file(DUMP_FILE_IP4_MMDB_SMALL)
            mmdb_ip4_small.to_db_file(str(DUMP_FILE_IP4_MMDB_SMALL))
            del mmdb_ip4_small

        if JSON:
            with open(DUMP_FILE_IP4_JSON_FULL, 'w', encoding='utf-8') as f:
                f.write(json_dumps(json_ip4_full))
                del json_ip4_full

            with open(DUMP_FILE_IP4_JSON_SMALL, 'w', encoding='utf-8') as f:
                f.write(json_dumps(json_ip4_small))
                del json_ip4_small

    if IPv6:
        if MMDB:
            clean_file(DUMP_FILE_IP6_MMDB_FULL)
            mmdb_ip6_full.to_db_file(str(DUMP_FILE_IP6_MMDB_FULL))
            del mmdb_ip6_full

            clean_file(DUMP_FILE_IP6_MMDB_SMALL)
            mmdb_ip6_small.to_db_file(str(DUMP_FILE_IP6_MMDB_SMALL))
            del mmdb_ip6_small

        if JSON:
            with open(DUMP_FILE_IP6_JSON_FULL, 'w', encoding='utf-8') as f:
                f.write(json_dumps(json_ip6_full))
                del json_ip6_full

            with open(DUMP_FILE_IP6_JSON_SMALL, 'w', encoding='utf-8') as f:
                f.write(json_dumps(json_ip6_small))
                del json_ip6_small

    print('\n### WRITING BADGE ###')
    badge = Badge('updated', datetime.now().strftime('%Y-%m-%d'), default_color='green')
    badge.write_badge(str(OUT_DIR / 'updated.svg'), overwrite=True)

    print('\n### ZIPPING ###')
    for _file in sorted(OUT_DIR.iterdir()):
        if _file.is_file() and _file.suffix in ('.mmdb', '.json'):
            with ZipFile(f'{_file}.zip', 'w', ZIP_DEFLATED) as _zip:
                _zip.write(_file, arcname=_file.name)

    print('\n### DONE ###')
