"""Rough visitor location and network owner from an IP address, read from local DB-IP Lite databases (docs/web/security.md
→ Rough location and geo-block monitoring). No outside call per request and no new dependency: a standard-library
reader of the MaxMind DB format (`.mmdb`) both DB-IP files come in.

    place(ip)    {'city', 'region', 'country'} ('' each when unknown: no database, a private address, no match)
    country(ip)  the ISO country code, or ''
    network(ip)  {'asn', 'org'}: the autonomous system (network owner) from the "IP to ASN Lite" file (None / '' when
                 unknown), for the visitor journeys' bot score (platform_admin/bot_score.py)
    status()     {'loaded', 'path', 'built', 'month', 'refreshing', 'error', 'asn': {…the same for the ASN file}}

- **The files** (KINDS): `GEOIP_PATH` (default `var/geoip/dbip-city-lite.mmdb`, "IP to City Lite") and
  `GEOIP_ASN_PATH` (default `var/geoip/dbip-asn-lite.mmdb`, "IP to ASN Lite"): the build puts the current month's
  files into the slug (`bin/post_compile`; a failed download never fails a build, the lookups are then empty).
  Locally: `manage.py update_geoip`. Licence: CC BY 4.0 for both, credited "IP geolocation and network owners by
  DB-IP" on the privacy page.
- **Monthly refresh**: the first lookup in a process opens a file; when it was built in an earlier month than now
  (UTC) and this is a server (`attnd.environment`: dev or production, never tests), one background thread downloads
  the current month's file to `GEOIP_REFRESH_DIR` (default the system temp dir) and swaps it in, so a server without
  a deploy for a month still moves on. The next deploy's build carries it anyway.
- **Never kept**: the IP address. Only what a lookup answers (city, region, country; the ASN and its owner's name) is
  stored by the callers (platform_admin/journeys.py on a journey, platform_admin/geo_block.py as daily counts per
  country).
- Lookups are cached per process (`CACHE_SIZE` addresses per file, LRU).
"""
import gzip
import ipaddress
import mmap
import os
import shutil
import struct
import tempfile
import threading
from datetime import datetime, timezone as dt_timezone
from functools import lru_cache

DOWNLOAD_URL = 'https://download.db-ip.com/free/{name}-{month}.mmdb.gz'
# kind → (the setting naming its path, DB-IP's file name)
KINDS = {'city': ('GEOIP_PATH', 'dbip-city-lite'), 'asn': ('GEOIP_ASN_PATH', 'dbip-asn-lite')}
CREDIT = 'IP geolocation and network owners by DB-IP'
CREDIT_URL = 'https://db-ip.com'
CACHE_SIZE = 20000
EMPTY = {'city': '', 'region': '', 'country': ''}
NO_NETWORK = {'asn': None, 'org': ''}
METADATA_MARKER = b'\xab\xcd\xefMaxMind.com'

_lock = threading.Lock()
_states = {kind: {'reader': None, 'tried': False, 'refreshing': False, 'error': ''} for kind in KINDS}


class FormatError(ValueError):
    pass


# ---------------------------------------------------------------------------
# The MaxMind DB format (MaxMind's published "MaxMind DB File Format Specification"): a binary search tree over the
# address bits, then a data section of typed values (maps, strings, numbers…) the leaves point into, then the
# metadata map.
# ---------------------------------------------------------------------------

class Reader:
    def __init__(self, path):
        self.path = path
        with open(path, 'rb') as f:
            self._buf = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        at = self._buf.rfind(METADATA_MARKER)
        if at < 0:
            raise FormatError('no MaxMind DB metadata')
        self.metadata, _ = _Decoder(self._buf, at + len(METADATA_MARKER)).decode(0)
        try:
            self.node_count = int(self.metadata['node_count'])
            self.record_size = int(self.metadata['record_size'])
            self.ip_version = int(self.metadata['ip_version'])
        except (KeyError, TypeError, ValueError) as exc:
            raise FormatError(f'bad metadata: {exc}') from None
        if self.record_size not in (24, 28, 32):
            raise FormatError(f'record size {self.record_size}')
        self._node_bytes = self.record_size // 4
        self._tree_size = self._node_bytes * self.node_count
        self._data = _Decoder(self._buf, self._tree_size + 16)
        self._ipv4_start = None

    @property
    def built(self):
        epoch = self.metadata.get('build_epoch')
        return datetime.fromtimestamp(int(epoch), dt_timezone.utc) if epoch else None

    def close(self):
        self._buf.close()

    def _read_node(self, node, right):
        off = node * self._node_bytes
        b = self._buf[off:off + self._node_bytes]
        if self.record_size == 24:
            return int.from_bytes(b[3:6] if right else b[0:3], 'big')
        if self.record_size == 28:
            if right:
                return ((b[3] & 0x0F) << 24) | int.from_bytes(b[4:7], 'big')
            return ((b[3] & 0xF0) << 20) | int.from_bytes(b[0:3], 'big')
        return int.from_bytes(b[4:8] if right else b[0:4], 'big')

    def _start(self, bits):
        if bits == 128 or self.ip_version == 4:
            return 0
        if self._ipv4_start is None:  # IPv4 lives under ::/96 in an IPv6 tree
            node = 0
            for _ in range(96):
                if node >= self.node_count:
                    break
                node = self._read_node(node, False)
            self._ipv4_start = node
        return self._ipv4_start

    def get(self, ip):
        """The record for an address (a dict), or None."""
        addr = ipaddress.ip_address(ip)
        if addr.version == 6 and self.ip_version == 4:
            return None
        packed, bits = addr.packed, addr.max_prefixlen
        node = self._start(bits)
        for i in range(bits):
            if node >= self.node_count:
                break
            node = self._read_node(node, (packed[i >> 3] >> (7 - (i & 7))) & 1)
        if node <= self.node_count:  # == node_count: no data for this address
            return None
        offset = node - self.node_count - 16
        value, _ = self._data.decode(offset)
        return value


class _Decoder:
    def __init__(self, buf, base):
        self.buf, self.base = buf, base

    def decode(self, offset):
        """(value, next offset) of the value at `offset` (relative to the section's base)."""
        buf, pos = self.buf, self.base + offset
        ctrl = buf[pos]
        pos += 1
        kind = ctrl >> 5
        if kind == 1:  # a pointer: its size bits are part of the address
            ss, vvv = (ctrl >> 3) & 3, ctrl & 7
            if ss == 0:
                target = (vvv << 8) | buf[pos]
            elif ss == 1:
                target = ((vvv << 16) | int.from_bytes(buf[pos:pos + 2], 'big')) + 2048
            elif ss == 2:
                target = ((vvv << 24) | int.from_bytes(buf[pos:pos + 3], 'big')) + 526336
            else:
                target = int.from_bytes(buf[pos:pos + 4], 'big')
            value, _ = self.decode(target)
            return value, pos + ss + 1 - self.base
        if kind == 0:  # extended type
            kind = 7 + buf[pos]
            pos += 1
        size = ctrl & 0x1F
        if size >= 29:
            extra = size - 28
            n = int.from_bytes(buf[pos:pos + extra], 'big')
            pos += extra
            size = 29 + n if extra == 1 else (285 + n if extra == 2 else 65821 + n)
        if kind == 2:  # utf-8 string
            return buf[pos:pos + size].decode('utf-8', 'replace'), pos + size - self.base
        if kind == 7:  # map
            out, rel = {}, pos - self.base
            for _ in range(size):
                key, rel = self.decode(rel)
                out[key], rel = self.decode(rel)
            return out, rel
        if kind == 11:  # array
            out, rel = [], pos - self.base
            for _ in range(size):
                item, rel = self.decode(rel)
                out.append(item)
            return out, rel
        if kind == 3:  # double
            return struct.unpack('>d', buf[pos:pos + 8])[0], pos + 8 - self.base
        if kind == 15:  # float
            return struct.unpack('>f', buf[pos:pos + 4])[0], pos + 4 - self.base
        if kind in (5, 6, 9, 10):  # unsigned ints
            return int.from_bytes(buf[pos:pos + size], 'big'), pos + size - self.base
        if kind == 8:  # int32
            return int.from_bytes(buf[pos:pos + size], 'big', signed=size == 4), pos + size - self.base
        if kind == 14:  # boolean: the size is the value
            return bool(size), pos - self.base
        if kind == 4:  # bytes
            return bytes(buf[pos:pos + size]), pos + size - self.base
        if kind in (12, 13):  # data cache container / end marker
            return None, pos - self.base
        raise FormatError(f'unknown type {kind}')


# ---------------------------------------------------------------------------
# The lookups
# ---------------------------------------------------------------------------

def path(kind='city'):
    from django.conf import settings
    return getattr(settings, KINDS[kind][0], '') or ''


def _reader(kind='city'):
    state = _states[kind]
    if state['reader'] is not None or state['tried']:
        return state['reader']
    with _lock:
        if not state['tried']:
            state['tried'] = True
            state['reader'] = _open(path(kind), kind)
            _maybe_refresh(state['reader'], kind)
    return state['reader']


def _open(file_path, kind='city'):
    if not file_path or not os.path.exists(file_path):
        return None
    try:
        return Reader(file_path)
    except (OSError, ValueError) as exc:
        _states[kind]['error'] = str(exc)[:200]
        from diagnostics import log
        log.caught(exc, 'server', where=f'attnd.geoip.open.{kind}', level='warning')
        return None


def reset(file_path=None, asn_path=None):
    """Drop the open readers (tests, after a download): the next lookup opens `file_path` / `asn_path`, or the
    settings' paths when not given."""
    olds = []
    with _lock:
        for kind, given in (('city', file_path), ('asn', asn_path)):
            olds.append(_states[kind]['reader'])
            _states[kind].update(reader=_open(given, kind) if given else None, tried=bool(given), error='')
    _lookup.cache_clear()
    _lookup_network.cache_clear()
    for old in olds:
        if old is not None:
            old.close()


def _clean(record):
    if not isinstance(record, dict):
        return dict(EMPTY)

    def name(part):
        names = part.get('names') if isinstance(part, dict) else None
        return str((names or {}).get('en') or '')[:80] if isinstance(names, dict) else ''
    subdivisions = record.get('subdivisions') or []
    country = record.get('country') if isinstance(record.get('country'), dict) else {}
    return {'city': name(record.get('city')),
            'region': name(subdivisions[0]) if isinstance(subdivisions, list) and subdivisions else '',
            'country': str(country.get('iso_code') or '')[:2].upper()}


def _clean_network(record):
    """DB-IP's ASN Lite record (the GeoLite2-ASN layout): autonomous_system_number / _organization."""
    if not isinstance(record, dict):
        return dict(NO_NETWORK)
    number = record.get('autonomous_system_number')
    return {'asn': number if isinstance(number, int) and number > 0 else None,
            'org': str(record.get('autonomous_system_organization') or '')[:120]}


def _get(kind, ip):
    reader = _reader(kind)
    if reader is None:
        return None
    try:
        addr = ipaddress.ip_address(ip)
        if not addr.is_global:
            return None
        return reader.get(addr)
    except ValueError:  # Not logged: not an IP address (a test client, a proxy's placeholder)
        return None


@lru_cache(maxsize=CACHE_SIZE)
def _lookup(ip):
    record = _get('city', ip)
    return None if record is None else _clean(record)


@lru_cache(maxsize=CACHE_SIZE)
def _lookup_network(ip):
    record = _get('asn', ip)
    return None if record is None else _clean_network(record)


def place(ip):
    """{'city', 'region', 'country'} for an address; empty strings when unknown."""
    found = _lookup(str(ip or '').strip()) if ip else None
    return dict(found) if found else dict(EMPTY)


def country(ip):
    return place(ip)['country']


def network(ip):
    """{'asn', 'org'} for an address: the autonomous system number and its owner's name; None / '' when unknown."""
    found = _lookup_network(str(ip or '').strip()) if ip else None
    return dict(found) if found else dict(NO_NETWORK)


def _status(kind):
    reader = _reader(kind)
    built = reader.built if reader is not None else None
    return {'loaded': reader is not None, 'path': reader.path if reader is not None else path(kind),
            'built': built.isoformat() if built else '', 'month': f'{built:%Y-%m}' if built else '',
            'refreshing': _states[kind]['refreshing'], 'error': _states[kind]['error']}


def status():
    return {**_status('city'), 'asn': _status('asn'), 'credit': CREDIT, 'credit_url': CREDIT_URL}


# ---------------------------------------------------------------------------
# Download and the monthly refresh
# ---------------------------------------------------------------------------

def month_now():
    return datetime.now(dt_timezone.utc).strftime('%Y-%m')


def download(dest, month=None, timeout=300, kind='city'):
    """Download one month's DB-IP Lite file of `kind` (city / asn), gunzipped, to `dest`, atomically. Returns `dest`;
    raises on a failure (the caller decides: the command reports it, the refresh logs it)."""
    import urllib.request
    url = DOWNLOAD_URL.format(name=KINDS[kind][1], month=month or month_now())
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    tmp = f'{dest}.part'
    request = urllib.request.Request(url, headers={'User-Agent': 'Attnd geoip refresh'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, gzip.GzipFile(fileobj=response) as gz, \
                open(tmp, 'wb') as out:
            shutil.copyfileobj(gz, out, 1 << 20)
        Reader(tmp).close()  # a file we can read, or it isn't swapped in
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dest


def _maybe_refresh(reader, kind='city'):
    from attnd import environment
    from django.conf import settings
    if getattr(settings, 'TESTING', False) or not os.environ.get('DYNO') \
            or environment.name() not in ('dev', 'production'):
        return  # only a Heroku dyno of dev or production (not tests, local runs or checks that borrow its SITE_URL)
    built = reader.built if reader is not None else None
    if built is not None and f'{built:%Y-%m}' >= month_now():
        return
    _states[kind]['refreshing'] = True
    threading.Thread(target=_refresh, args=(kind,), name=f'geoip-refresh-{kind}', daemon=True).start()


def _refresh(kind='city'):
    from django.conf import settings
    from diagnostics import log
    state = _states[kind]
    dest = os.path.join(getattr(settings, 'GEOIP_REFRESH_DIR', '') or tempfile.gettempdir(),
                        f'{KINDS[kind][1]}-{month_now()}.mmdb')
    try:
        if not os.path.exists(dest):
            download(dest, kind=kind)
        fresh = Reader(dest)
        with _lock:
            old, state['reader'] = state['reader'], fresh
        (_lookup if kind == 'city' else _lookup_network).cache_clear()
        state['error'] = ''
        if old is not None:
            old.close()
    except Exception as exc:
        state['error'] = str(exc)[:200]
        log.caught(exc, 'server', where=f'attnd.geoip.refresh.{kind}', level='warning')
    finally:
        state['refreshing'] = False
        from django.db import connection
        connection.close()  # a failure's log line may have opened one: give it back to the pool
