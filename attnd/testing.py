"""Test helper: a fake Claude for code that goes through attnd/claude.py (never calls the API)."""
import json
from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock


def reply(data, stop='end_turn'):
    text = data if isinstance(data, str) else json.dumps(data)
    return SimpleNamespace(content=[SimpleNamespace(type='text', text=text)], stop_reason=stop,
                           usage=SimpleNamespace(input_tokens=100, output_tokens=50, cache_read_input_tokens=0,
                                                 cache_creation_input_tokens=0))


def tool_reply(data, stop='tool_use'):
    """The model calling attnd.claude's `submit` tool with `data` (the fallback for schemas too large to enforce)."""
    return SimpleNamespace(content=[SimpleNamespace(type='tool_use', name='submit', input=data, id='toolu_1')],
                           stop_reason=stop, usage=SimpleNamespace(input_tokens=100, output_tokens=50,
                                                                   cache_read_input_tokens=0,
                                                                   cache_creation_input_tokens=0))


class FakeClaude:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []
        self.messages = self

    def _next(self, kwargs):
        self.calls.append(kwargs)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer if hasattr(answer, 'stop_reason') else reply(answer)

    def create(self, **kwargs):
        return self._next(kwargs)

    @contextmanager
    def stream(self, **kwargs):
        response = self._next(kwargs)
        yield SimpleNamespace(get_final_message=lambda: response)

    @property
    def last(self):
        return self.calls[-1]


@contextmanager
def fake_claude(*answers):
    """with fake_claude({'name': …}) as claude: … claude.last['messages'] …"""
    fake = FakeClaude(*answers)
    with mock.patch('attnd.claude.client', return_value=fake), mock.patch('attnd.claude.available', return_value=True):
        yield fake


def write_mmdb(path, networks, build_epoch=None):
    """A tiny MaxMind DB file (IPv6 tree, 24-bit records) for attnd/geoip.py's tests and local seeding, since the real
    DB-IP file is downloaded only by the build: `networks` = [('203.0.113.0/24', {'city': {'names': {'en': 'Austin'}},
    'subdivisions': [{'names': {'en': 'Texas'}}], 'country': {'iso_code': 'US'}}), …]."""
    import ipaddress
    import struct
    import time

    def size_bytes(kind, size):
        head = []
        if size < 29:
            bits = size
        elif size < 285:
            bits, head = 29, [size - 29]
        elif size < 65821:
            bits, head = 30, list((size - 285).to_bytes(2, 'big'))
        else:
            bits, head = 31, list((size - 65821).to_bytes(3, 'big'))
        if kind <= 7:
            return bytes([(kind << 5) | bits, *head])
        return bytes([bits, kind - 7, *head])

    def encode(value):
        if isinstance(value, bool):
            return size_bytes(14, int(value))
        if isinstance(value, str):
            raw = value.encode()
            return size_bytes(2, len(raw)) + raw
        if isinstance(value, float):
            return size_bytes(3, 8) + struct.pack('>d', value)
        if isinstance(value, int):
            raw = value.to_bytes(max(1, (value.bit_length() + 7) // 8), 'big') if value else b''
            return size_bytes(6 if len(raw) <= 4 else 9, len(raw)) + raw
        if isinstance(value, dict):
            return size_bytes(7, len(value)) + b''.join(encode(str(k)) + encode(v) for k, v in value.items())
        if isinstance(value, (list, tuple)):
            return size_bytes(11, len(value)) + b''.join(encode(v) for v in value)
        raise TypeError(type(value))

    data, offsets = b'', []
    for _, record in networks:
        offsets.append(len(data))
        data += encode(record)
    nodes = [[None, None]]  # child: None (no data), ('node', i) or ('data', offset)
    for (cidr, _), offset in zip(networks, offsets):
        net = ipaddress.ip_network(cidr)
        bits = int(net.network_address) if net.version == 6 else int(net.network_address)
        total, prefix = (128, net.prefixlen) if net.version == 6 else (128, 96 + net.prefixlen)
        node = 0
        for i in range(prefix):
            bit = (bits >> (total - 1 - i)) & 1
            if i == prefix - 1:
                nodes[node][bit] = ('data', offset)
            else:
                if not isinstance(nodes[node][bit], tuple) or nodes[node][bit][0] != 'node':
                    nodes.append([None, None])
                    nodes[node][bit] = ('node', len(nodes) - 1)
                node = nodes[node][bit][1]
    count = len(nodes)

    def record(child):
        if child is None:
            return count
        return child[1] if child[0] == 'node' else count + 16 + child[1]
    tree = b''.join(record(left).to_bytes(3, 'big') + record(right).to_bytes(3, 'big') for left, right in nodes)
    meta = {'node_count': count, 'record_size': 24, 'ip_version': 6, 'binary_format_major_version': 2,
            'binary_format_minor_version': 0, 'build_epoch': int(build_epoch or time.time()),
            'database_type': 'DBIP-City-Lite (test)', 'languages': ['en'], 'description': {'en': 'test'}}
    with open(path, 'wb') as f:
        f.write(tree + b'\0' * 16 + data + b'\xab\xcd\xefMaxMind.com' + encode(meta))
    return path
