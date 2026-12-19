"""BPS patches (the format of beat, Floating IPS and RomPatcher.js): the Arabization of a cartridge or
disc game shared as the difference from the original file, never the game itself."""
from __future__ import annotations

import zlib

import numpy as np


def _num(n: int) -> bytes:
    out = bytearray()
    while True:
        x = n & 0x7F
        n >>= 7
        if n == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        n -= 1


def make(source: bytes, target: bytes) -> bytes:
    """A patch that turns source into target: bytes equal at the same place are read from the source,
    the rest is in the patch."""
    out = bytearray(b"BPS1" + _num(len(source)) + _num(len(target)) + _num(0))
    n = len(target)
    same = np.zeros(n, bool)
    m = min(len(source), n)
    if m:
        same[:m] = np.frombuffer(source[:m], np.uint8) == np.frombuffer(target[:m], np.uint8)
    # runs of equal / different bytes; short equal runs inside changes are not worth an action
    edges = np.flatnonzero(np.diff(same.astype(np.int8))) + 1
    starts = np.concatenate(([0], edges))
    ends = np.concatenate((edges, [n]))
    pos = 0
    lit_from = None
    for s, e in zip(starts.tolist(), ends.tolist()):
        if s >= n:
            break
        if same[s] and e - s >= 8:
            if lit_from is not None:
                out += _num(((s - lit_from) - 1) << 2 | 1) + target[lit_from:s]
                lit_from = None
            out += _num(((e - s) - 1) << 2 | 0)
        elif lit_from is None:
            lit_from = s
        pos = e
    if lit_from is not None:
        out += _num(((n - lit_from) - 1) << 2 | 1) + target[lit_from:n]
    out += zlib.crc32(source).to_bytes(4, "little") + zlib.crc32(target).to_bytes(4, "little")
    out += zlib.crc32(bytes(out)).to_bytes(4, "little")
    return bytes(out)


def _read_num(p: bytes, i: int) -> tuple[int, int]:
    data, shift = 0, 1
    while True:
        x = p[i]
        i += 1
        data += (x & 0x7F) * shift
        if x & 0x80:
            return data, i
        shift <<= 7
        data += shift


def apply(source: bytes, patch: bytes) -> bytes:
    """For the tests (and a check before sharing): every action kind of the format."""
    if patch[:4] != b"BPS1":
        raise ValueError("ليس باتش BPS")
    i = 4
    _ss, i = _read_num(patch, i)
    ts, i = _read_num(patch, i)
    ms, i = _read_num(patch, i)
    i += ms
    out = bytearray()
    src_rel = tgt_rel = 0
    end = len(patch) - 12
    while i < end:
        d, i = _read_num(patch, i)
        cmd, ln = d & 3, (d >> 2) + 1
        if cmd == 0:
            out += source[len(out):len(out) + ln]
        elif cmd == 1:
            out += patch[i:i + ln]
            i += ln
        else:
            o, i = _read_num(patch, i)
            o = (-1 if o & 1 else 1) * (o >> 1)
            if cmd == 2:
                src_rel += o
                out += source[src_rel:src_rel + ln]
                src_rel += ln
            else:
                tgt_rel += o
                for _ in range(ln):
                    out.append(out[tgt_rel])
                    tgt_rel += 1
    if len(out) != ts or zlib.crc32(bytes(out)) != int.from_bytes(patch[-8:-4], "little"):
        raise ValueError("الباتش لا يطابق هذا الملف")
    return bytes(out)


def _crc_file(path, chunk: int = 1 << 22) -> int:
    c = 0
    with open(path, "rb") as f:
        while b := f.read(chunk):
            c = zlib.crc32(b, c)
    return c


def make_from_ranges(source, target, changed: list[tuple[int, int]]) -> bytes:
    """A patch for big files (disc images): only the byte ranges known to have changed are stored,
    everything else is read from the source. source/target are paths."""
    import os
    ss, ts = os.path.getsize(source), os.path.getsize(target)
    out = bytearray(b"BPS1" + _num(ss) + _num(ts) + _num(0))
    spans = sorted((o, o + n) for o, n in changed)
    merged: list[list[int]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if ts > ss:
        if merged and merged[-1][1] >= ss:
            merged[-1][1] = ts
        else:
            merged.append([ss, ts])
    pos = 0
    with open(target, "rb") as t:
        for a, b in merged:
            a, b = min(a, ts), min(b, ts)
            if a > pos:
                out += _num(((a - pos) - 1) << 2 | 0)
            if b > a:
                t.seek(a)
                out += _num(((b - a) - 1) << 2 | 1) + t.read(b - a)
            pos = max(pos, b)
    if pos < ts:
        out += _num(((ts - pos) - 1) << 2 | 0)
    out += _crc_file(source).to_bytes(4, "little") + _crc_file(target).to_bytes(4, "little")
    out += zlib.crc32(bytes(out)).to_bytes(4, "little")
    return bytes(out)
