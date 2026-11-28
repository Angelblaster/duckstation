#!/usr/bin/env python3
"""Sanity checks for a built duckstation.nro.

- the NRO was linked against libnx >= 4.10.0 (MOD0 "LNY2" marker, required for Switch firmware 21.0.0+)
- the RomFS contains the given resource files, byte-identical to the repository copies

Usage: verify_nro.py <duckstation.nro> [--expect romfs_path=local_file ...]
"""

import argparse
import struct
import sys


def parse_romfs(blob):
    header = struct.unpack_from('<10Q', blob, 0)
    _, _, _, dir_meta_off, dir_meta_size, _, _, file_meta_off, file_meta_size, data_off = header
    dir_meta = blob[dir_meta_off:dir_meta_off + dir_meta_size]
    file_meta = blob[file_meta_off:file_meta_off + file_meta_size]
    files = {}

    def walk(off, path):
        _, _, child, first_file, _, name_len = struct.unpack_from('<6I', dir_meta, off)
        name = dir_meta[off + 0x18:off + 0x18 + name_len].decode('utf-8')
        cur = f'{path}/{name}' if name else path
        f = first_file
        while f != 0xFFFFFFFF:
            _, sibling, offset, size, _, fname_len = struct.unpack_from('<IIQQII', file_meta, f)
            fname = file_meta[f + 0x20:f + 0x20 + fname_len].decode('utf-8')
            files[f'{cur}/{fname}'.lstrip('/')] = blob[data_off + offset:data_off + offset + size]
            f = sibling
        c = child
        while c != 0xFFFFFFFF:
            walk(c, cur)
            c = struct.unpack_from('<I', dir_meta, c + 4)[0]

    walk(0, '')
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('nro')
    ap.add_argument('--expect', action='append', default=[], help='romfs_path=local_file')
    args = ap.parse_args()

    data = open(args.nro, 'rb').read()
    errors = []
    if data[0x10:0x14] != b'NRO0':
        sys.exit('not an NRO file')

    nro_size = struct.unpack_from('<I', data, 0x18)[0]
    text_off, text_size = struct.unpack_from('<II', data, 0x20)
    mod0 = struct.unpack_from('<I', data, 4)[0]
    if data[mod0:mod0 + 4] != b'MOD0':
        errors.append('MOD0 header not found')
    lny2 = data.find(b'LNY2', mod0, text_off + text_size)
    if lny2 < 0:
        errors.append('LNY2 marker missing: built with libnx < 4.10.0, will corrupt memory on firmware 21.0.0+')
    else:
        print(f'libnx TLS ABI marker LNY2 found (fix level {struct.unpack_from("<I", data, lny2 + 4)[0]})')

    files = {}
    if data[nro_size:nro_size + 4] == b'ASET':
        romfs_off, romfs_size = struct.unpack_from('<QQ', data, nro_size + 0x28)
        if romfs_size:
            files = parse_romfs(data[nro_size + romfs_off:nro_size + romfs_off + romfs_size])
    print(f'RomFS: {len(files)} files')
    for item in args.expect:
        romfs_path, _, local = item.partition('=')
        if romfs_path not in files:
            errors.append(f'missing from RomFS: {romfs_path}')
            continue
        if files[romfs_path] != open(local, 'rb').read():
            errors.append(f'RomFS copy differs from {local}: {romfs_path}')
        else:
            print(f'ok: {romfs_path} ({len(files[romfs_path])} bytes)')

    for e in errors:
        print('error:', e)
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
