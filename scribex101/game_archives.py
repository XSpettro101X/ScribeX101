"""Reads files inside game archives: BA2 (Fallout 4, Starfield) and BSA (Fallout 3, New Vegas, Skyrim)."""
import struct
import zlib


def lz4_block(d, out=None):
    """One LZ4 block. `out` holds what is already expanded: a block may refer back to it."""
    out = bytearray() if out is None else out
    i, end = 0, len(d)
    while i < end:
        token = d[i]
        i += 1
        n = token >> 4
        if n == 15:
            while True:
                n += d[i]
                i += 1
                if d[i - 1] != 255:
                    break
        if i + n > end:
            raise ValueError
        out += d[i:i + n]
        i += n
        if i >= end:  # the last sequence has literals only
            break
        offset = d[i] | d[i + 1] << 8
        i += 2
        n = token & 15
        if n == 15:
            while True:
                n += d[i]
                i += 1
                if d[i - 1] != 255:
                    break
        n += 4
        start = len(out) - offset
        if not offset or start < 0:
            raise ValueError
        piece = out[start:start + n]
        out += piece if len(piece) == n else (piece * (n // offset + 1))[:n]
    return out


def lz4_frame(d):
    """An LZ4 frame, as in Skyrim Special Edition BSAs. Checksums are skipped."""
    if d[:4] != b"\x04\x22\x4d\x18" or d[4] >> 6 != 1:
        raise ValueError
    f = d[4]
    i = 7 + (8 if f & 8 else 0) + (4 if f & 1 else 0)
    out = bytearray()
    while True:
        n = struct.unpack_from("<I", d, i)[0]
        i += 4
        if not n:
            return bytes(out)
        uncompressed, n = n >> 31, n & 0x7FFFFFFF
        b = d[i:i + n]
        if len(b) != n:
            raise ValueError
        if uncompressed:
            out += b
        else:
            lz4_block(b, out)
        i += n + (4 if f & 16 else 0)


def read_ba2(path, wanted):
    """{lowercase name with /: bytes} of the files for which wanted(name) is true. General archives only."""
    with open(path, "rb") as f:
        magic, ver, kind, n, names_at = struct.unpack("<4sI4sIQ", f.read(24))
        if magic != b"BTDX" or kind != b"GNRL":
            return {}
        method = 0
        if ver in (2, 3):
            f.read(8)
            method = struct.unpack("<I", f.read(4))[0] if ver == 3 else 0
        entries = [struct.unpack("<I4sIIQIII", f.read(36)) for _ in range(n)]
        f.seek(names_at)
        out = {}
        for v in entries:
            name = f.read(struct.unpack("<H", f.read(2))[0]).decode("utf-8", "replace").lower().replace("\\", "/")
            if not wanted(name):
                continue
            here = f.tell()
            f.seek(v[4])
            d = f.read(v[5] or v[6])
            if v[5]:
                d = bytes(lz4_block(d)) if method == 3 else zlib.decompress(d)
                if len(d) != v[6]:
                    raise ValueError
            out[name] = d
            f.seek(here)
        return out


def read_bsa(path, wanted):
    """Like read_ba2. Versions 103-104 (zlib) and 105 (LZ4)."""
    with open(path, "rb") as f:
        magic, ver, start, flags, folders, count, _, names_length, _ = struct.unpack("<4s8I", f.read(36))
        if magic != b"BSA\0" or ver not in (103, 104, 105) or flags & 3 != 3 or flags & 0x40:
            return {}  # no names, or console archive
        f.seek(start)
        entry_size = 24 if ver == 105 else 16
        counts = [struct.unpack_from("<I", f.read(entry_size), 8)[0] for _ in range(folders)]
        entries = []
        for n in counts:
            name = f.read(f.read(1)[0]).rstrip(b"\0")
            entries += [(name, *struct.unpack("<QII", f.read(16))[1:]) for _ in range(n)]
        names = f.read(names_length).split(b"\0")
        if len(entries) != count or len(names) < count:
            raise ValueError
        out = {}
        for (d, size, offset), n in zip(entries, names):
            name = (d + b"/" + n).decode("cp1252", "replace").lower().replace("\\", "/")
            if not wanted(name):
                continue
            f.seek(offset)
            b = f.read(size & 0x3FFFFFFF)
            if flags & 0x100 and ver > 103:  # the path is repeated before the data
                b = b[1 + b[0]:]
            if bool(flags & 4) != bool(size & 0x40000000):
                n = struct.unpack_from("<I", b)[0]
                b = lz4_frame(b[4:]) if ver == 105 else zlib.decompress(b[4:])
                if len(b) != n:
                    raise ValueError
            out[name] = b
        return out


def read(path, wanted):
    """The wanted files of an archive; {} if it is damaged, since another valid one may sit next to the mod."""
    try:
        return (read_bsa if path.lower().endswith(".bsa") else read_ba2)(path, wanted)
    except (OSError, ValueError, IndexError, struct.error, zlib.error):
        return {}
