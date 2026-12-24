#!/usr/bin/env python3
"""
fe3h_containers.py - extract / repack FE3H (Switch v1.2.0) container files.

Formats (see FE3H-RE_11_FileFormats.md):
  block  entry block: u32 count, {u32 offset, u32 size}[count], slot data
         (fixed_*.bin outer layer, VFX archives, UI stills, stage info, 555 ...)
  kt     KT slot container: RIVER / SCEN / SPKG (0x30 header, offset + size tables)
  mdlk   MDLK0001 model list (.kldm): G1M / G1CO files back to back
  pkg    stage package (985+9m .. 992+9m): u32 n, u32 sizes[n], n MDLK sections
         (monastery .kldm 1318-1376: an entry block holding a 1-section package of a package)
  ktgz   KtGz compressed stream (.gz / .bin.gz)

Usage:
  fe3h_containers.py info    FILE
  fe3h_containers.py tree    FILE                 (show nested containers)
  fe3h_containers.py extract FILE OUTDIR [--type T] [-r]
  fe3h_containers.py repack  OUTDIR NEWFILE
  fe3h_containers.py ktgz-d  FILE OUT          (decompress)
  fe3h_containers.py ktgz-c  FILE OUT          (compress)
  fe3h_containers.py selftest [-r] FILE...     (extract + repack in a temp dir, compare bytes)

extract writes the slots/entries plus manifest.json; edit or replace the slot files,
then run repack on the folder. Unchanged folders repack byte-identically (checked by
selftest). Slot files may change size; offsets, sizes and the file size field are
recomputed with the alignment found in the original file.
With -r, nested containers are unpacked into '<slot>.d' folders and KtGz slots are
decompressed to '<slot>.dec.<ext>'; repack folds them back (a monastery .kldm is
block -> package -> package -> MDLK). Unchanged .dec files keep the original compressed bytes.
"""
import argparse, hashlib, json, os, shutil, struct, sys, tempfile, zlib

U32 = struct.Struct('<I')

def u32(d, o):
    return U32.unpack_from(d, o)[0]

def align(x, a):
    return (x + a - 1) // a * a if a > 1 else x

# ----------------------------------------------------------------- detection
KT_MAGICS = (b'RIVER', b'SCEN', b'SPKG')

def is_pkg(d, base, depth=0):
    """Stage package at d[base:]: u32 n, u32 sizes[n], sections from base + align16(4+4n);
    the first non-empty section is an MDLK list or (monastery 1318-1376) another package."""
    if len(d) < base + 8:
        return False
    n = u32(d, base)
    if not 0 < n <= 64 or len(d) < base + 4 + 4 * n:
        return False
    start = base + align(4 + 4 * n, 16)
    if start + sum(u32(d, base + 4 + 4 * i) for i in range(n)) > len(d):
        return False
    if d[start:start + 4] == b'MDLK':
        return True
    return depth < 2 and is_pkg(d, start, depth + 1)

def detect(d):
    if len(d) >= 12 and u32(d, 0) == 0x10000 and 0 < u32(d, 4) < 0x100000:
        return 'ktgz'
    if d[:4] == b'MDLK':
        return 'mdlk'
    if len(d) >= 0x30 and any(d.startswith(m) for m in KT_MAGICS) and u32(d, 0xC) == 0x30:
        return 'kt'
    if len(d) >= 4:
        n = u32(d, 0)
        # stage package: n sizes, first section (at align16(4+4n)) is an MDLK or another package
        if is_pkg(d, 0):
            return 'pkg'
        if 0 < n < 0x10000 and len(d) >= 4 + 8 * n:
            ok = True
            for i in range(n):
                o, s = struct.unpack_from('<II', d, 4 + 8 * i)
                if o < 4 + 8 * n or o + s > len(d):
                    ok = False
                    break
            if ok:
                return 'block'
    return None

def find_align(starts, first, sizes):
    """Alignment that reproduces the original slot starts when the slots are laid out in order.
    Several values can fit (e.g. when every slot size is a multiple of 16), so take the largest
    one up to 16; a larger value is used only when nothing up to 16 fits."""
    fits = []
    for a in (1, 4, 8, 16, 32, 0x40, 0x80, 0x100, 0x200, 0x400, 0x800, 0x1000):
        pos, ok = first, True
        for st, sz in zip(starts, sizes):
            pos = align(pos, a)
            if pos != st:
                ok = False
                break
            pos += sz
        if ok:
            fits.append(a)
    if not fits:
        return None
    small = [a for a in fits if a <= 16]
    return max(small) if small else min(fits)

def ext_for(blob):
    m = blob[:8]
    table = {b'_M1G': 'g1m', b'OC1G': 'g1co', b'GT1G': 'g1t', b'_S2G': 'g2s', b'MDLK': 'kldm',
             b'RIVE': 'river', b'SCEN': 'scen', b'SPKG': 'spkg', b'DCL0': 'dcl', b'_OLS': 'slo',
             b'3SPK': 'kps3', b'INFO': 'info', b'XL\x13\x00': 'xl', b'_COK': 'cok', b'XF1G': 'xf1g'}
    for k, v in table.items():
        if m.startswith(k):
            return v
    if len(blob) >= 12 and u32(blob, 0) == 0x10000:
        return 'ktgz'
    return 'bin'

# ----------------------------------------------------------------- entry block
def extract_block(d, out):
    n = u32(d, 0)
    ents = [struct.unpack_from('<II', d, 4 + 8 * i) for i in range(n)]
    order = sorted(range(n), key=lambda i: (ents[i][0], i))
    starts = [ents[i][0] for i in order]
    sizes = [ents[i][1] for i in order]
    a = find_align(starts, 4 + 8 * n, sizes)
    end = max((o + s for o, s in ents), default=4 + 8 * n)
    files = []
    for i, (o, s) in enumerate(ents):
        blob = d[o:o + s]
        name = 'slot_%03d.%s' % (i, ext_for(blob))
        open(os.path.join(out, name), 'wb').write(blob)
        files.append(name)
    man = {'type': 'block', 'files': files, 'order': order,
           'align': a, 'tail': d[end:].hex()}
    if a is None:  # unusual layout: keep the original offsets
        man['offsets'] = [o for o, s in ents]
    return man

def repack_block(man, src):
    blobs = [open(os.path.join(src, f), 'rb').read() for f in man['files']]
    n = len(blobs)
    offs = [0] * n
    out = bytearray(4 + 8 * n)
    if man.get('align'):
        pos = len(out)
        for i in man['order']:
            pos = align(pos, man['align'])
            offs[i] = pos
            pos += len(blobs[i])
    else:
        offs = man['offsets']
    for i in man['order']:
        if len(out) < offs[i]:
            out += b'\0' * (offs[i] - len(out))
        out[offs[i]:offs[i] + len(blobs[i])] = blobs[i]
    U32.pack_into(out, 0, n)
    for i in range(n):
        struct.pack_into('<II', out, 4 + 8 * i, offs[i], len(blobs[i]))
    return bytes(out) + bytes.fromhex(man['tail'])

# ----------------------------------------------------------------- KT slot container
def extract_kt(d, out):
    n = u32(d, 0x14)
    optr, sptr = u32(d, 0x20), u32(d, 0x24)
    offs = [u32(d, optr + 4 * i) for i in range(n)]
    sizes = [u32(d, sptr + 4 * i) for i in range(n)]
    data_start = align(sptr + 4 * n, 16)
    order = sorted(range(n), key=lambda i: (offs[i], i))
    a = find_align([offs[i] for i in order], data_start, [sizes[i] for i in order])
    end = max((o + s for o, s in zip(offs, sizes)), default=data_start)
    files = []
    for i in range(n):
        blob = d[offs[i]:offs[i] + sizes[i]]
        name = 'slot_%03d.%s' % (i, ext_for(blob))
        open(os.path.join(out, name), 'wb').write(blob)
        files.append(name)
    man = {'type': 'kt', 'files': files, 'order': order, 'align': a,
           'header': d[:0x30].hex(), 'optr': optr, 'sptr': sptr,
           'data_start': data_start, 'gap': d[0x30:data_start].hex(),
           'tail': d[end:].hex(), 'filesize_includes_tail': u32(d, 0x10) == len(d)}
    if a is None:
        man['offsets'] = offs
    return man

def repack_kt(man, src):
    blobs = [open(os.path.join(src, f), 'rb').read() for f in man['files']]
    n = len(blobs)
    out = bytearray(bytes.fromhex(man['header']) + bytes.fromhex(man['gap']))
    if man.get('align'):
        pos, offs = man['data_start'], [0] * n
        for i in man['order']:
            pos = align(pos, man['align'])
            offs[i] = pos
            pos += len(blobs[i])
    else:
        offs = man['offsets']
    for i in man['order']:
        if len(out) < offs[i]:
            out += b'\0' * (offs[i] - len(out))
        out[offs[i]:offs[i] + len(blobs[i])] = blobs[i]
    for i in range(n):
        U32.pack_into(out, man['optr'] + 4 * i, offs[i])
        U32.pack_into(out, man['sptr'] + 4 * i, len(blobs[i]))
    out += bytes.fromhex(man['tail'])
    U32.pack_into(out, 0x14, n)
    U32.pack_into(out, 0x10, len(out) if man['filesize_includes_tail'] else len(out) - len(bytes.fromhex(man['tail'])))
    return bytes(out)

# ----------------------------------------------------------------- MDLK
def mdlk_entries(d):
    n = u32(d, 8)
    pos, ents = 16, []
    for i in range(n):
        if pos + 12 > len(d):
            raise ValueError('MDLK entry %d runs past the end' % i)
        size = u32(d, pos + 8)
        start = pos
        pos += size
        pad_start = pos
        while pos + 4 <= len(d) and len(ents) < n - 1 and u32(d, pos) == 0:
            pos += 4
        ents.append((start, size, pos - pad_start))
    return ents, pos

def extract_mdlk(d, out):
    ents, end = mdlk_entries(d)
    files, pads = [], []
    for i, (o, s, pad) in enumerate(ents):
        blob = d[o:o + s]
        name = 'entry_%03d.%s' % (i, ext_for(blob))
        open(os.path.join(out, name), 'wb').write(blob)
        files.append(name)
        pads.append(pad)
    tail = d[end:]
    pad16 = len(d) % 16 == 0 and len(tail) < 16 and not any(tail)
    return {'type': 'mdlk', 'files': files, 'header': d[:16].hex(), 'pads': pads,
            'tail': '' if pad16 else tail.hex(), 'pad16': pad16}

def repack_mdlk(man, src):
    out = bytearray(bytes.fromhex(man['header']))
    U32.pack_into(out, 8, len(man['files']))
    for f, pad in zip(man['files'], man['pads']):
        blob = open(os.path.join(src, f), 'rb').read()
        if len(blob) >= 12 and u32(blob, 8) != len(blob):
            print('warning: %s: size field 0x%X != file size 0x%X' % (f, u32(blob, 8), len(blob)))
        out += blob + b'\0' * pad
    if man.get('pad16'):  # package sections keep the list 16-byte aligned
        out += b'\0' * (align(len(out), 16) - len(out))
    return bytes(out) + bytes.fromhex(man['tail'])

# ----------------------------------------------------------------- stage package
def extract_pkg(d, out):
    n = u32(d, 0)
    sizes = [u32(d, 4 + 4 * i) for i in range(n)]
    start = align(4 + 4 * n, 16)
    files, pos, starts = [], start, []
    for i, s in enumerate(sizes):
        if s and d[pos:pos + 4] != b'MDLK' and not is_pkg(d, pos) and d[align(pos, 16):align(pos, 16) + 4] == b'MDLK':
            pos = align(pos, 16)
        starts.append(pos)
        blob = d[pos:pos + s]
        name = 'section_%d.%s' % (i, ext_for(blob) if s else 'bin')
        open(os.path.join(out, name), 'wb').write(blob)
        files.append(name)
        pos += s
    a = find_align(starts, start, sizes)
    return {'type': 'pkg', 'files': files, 'data_start': start, 'align': a,
            'gap': d[4 + 4 * n:start].hex(), 'tail': d[pos:].hex(),
            'starts': starts if a is None else None}

def repack_pkg(man, src):
    blobs = [open(os.path.join(src, f), 'rb').read() for f in man['files']]
    n = len(blobs)
    out = bytearray(struct.pack('<I', n) + b''.join(struct.pack('<I', len(b)) for b in blobs))
    out += bytes.fromhex(man['gap'])
    if len(out) < man['data_start']:
        out += b'\0' * (man['data_start'] - len(out))
    for i, b in enumerate(blobs):
        target = align(len(out), man['align']) if man['align'] else man['starts'][i]
        out += b'\0' * (target - len(out))
        out += b
    return bytes(out) + bytes.fromhex(man['tail'])

# ----------------------------------------------------------------- KtGz
def ktgz_decompress(d):
    # Matches BinGz_DecompressKtGz 0x71004A4200: the size-table entry decides the block type.
    # entry <  expected -> {u32 csize} + zlib (entry = csize + 4)
    # entry >= expected -> stored raw, no csize prefix, memcpy(expected)
    bs, count, total = struct.unpack_from('<iII', d, 0)
    if bs == -1:
        raise NotImplementedError('KtGz without block size is not used in FE3H')
    sizes = [u32(d, 12 + 4 * i) for i in range(count)]
    pos = align(12 + 4 * count, 0x80)
    out = bytearray()
    for i in range(count):
        expected = min(bs, total - i * bs)
        if sizes[i] >= expected:
            out += d[pos:pos + expected]
        else:
            csize = u32(d, pos)
            out += zlib.decompress(d[pos + 4:pos + 4 + csize])
        pos = align(pos + sizes[i], 0x80)
    if len(out) != total:
        raise ValueError('KtGz: got 0x%X bytes, header says 0x%X' % (len(out), total))
    return bytes(out)

def ktgz_compress(raw, bs=0x10000, level=9):
    # A block is stored raw whenever csize + 4 would reach the block's length;
    # the game would otherwise memcpy the zlib bytes as if they were raw.
    chunks = [raw[i:i + bs] for i in range(0, len(raw), bs)] or [b'']
    blobs = []
    for c in chunks:
        z = zlib.compress(c, level)
        blobs.append(struct.pack('<I', len(z)) + z if len(z) + 4 < len(c) else c)
    out = bytearray(struct.pack('<iII', bs, len(chunks), len(raw)))
    out += b''.join(struct.pack('<I', len(b)) for b in blobs)
    for b in blobs:
        out += b'\0' * (align(len(out), 0x80) - len(out))
        out += b
    out += b'\0' * (align(len(out), 0x80) - len(out))
    return bytes(out)

# ----------------------------------------------------------------- commands
EXTRACT = {'block': extract_block, 'kt': extract_kt, 'mdlk': extract_mdlk, 'pkg': extract_pkg}
REPACK = {'block': repack_block, 'kt': repack_kt, 'mdlk': repack_mdlk, 'pkg': repack_pkg}

def cmd_info(path):
    d = open(path, 'rb').read()
    t = detect(d)
    print('%s: %d bytes, type %s' % (path, len(d), t))
    if t == 'block':
        for i in range(u32(d, 0)):
            o, s = struct.unpack_from('<II', d, 4 + 8 * i)
            print('  slot %3d  off 0x%08X  size 0x%08X  %s' % (i, o, s, ext_for(d[o:o + s])))
    elif t == 'kt':
        n, optr, sptr = u32(d, 0x14), u32(d, 0x20), u32(d, 0x24)
        print('  magic %s, %d slots' % (d[:8].split(b'\0')[0].decode(errors='replace'), n))
        for i in range(n):
            o, s = u32(d, optr + 4 * i), u32(d, sptr + 4 * i)
            print('  slot %3d  off 0x%08X  size 0x%08X  %s' % (i, o, s, ext_for(d[o:o + s])))
    elif t == 'mdlk':
        ents, _ = mdlk_entries(d)
        for i, (o, s, pad) in enumerate(ents):
            print('  entry %3d  off 0x%08X  size 0x%08X  %s' % (i, o, s, d[o:o + 8]))
    elif t == 'pkg':
        n = u32(d, 0)
        print('  %d sections, sizes %s' % (n, [hex(u32(d, 4 + 4 * i)) for i in range(n)]))
    elif t == 'ktgz':
        print('  block 0x%X, %d blocks, total 0x%X' % struct.unpack_from('<iII', d, 0))

CONTAINERS = ('block', 'kt', 'mdlk', 'pkg')

def extract_tree(d, out, typ=None, recursive=False, depth=0):
    """Extract d into out (manifest.json + slot files). With recursive, nested containers are
    unpacked into '<slot>.d' folders and KtGz slots are decompressed to '<slot>.dec.<ext>'.
    A nested folder is kept only if it repacks to the same bytes, so unpacking never loses data."""
    t = typ or detect(d)
    if t not in EXTRACT:
        raise ValueError('cannot extract type %r' % t)
    os.makedirs(out, exist_ok=True)
    man = EXTRACT[t](d, out)
    nested = {}
    if recursive and depth < 8:
        for f in list(man['files']):
            blob = open(os.path.join(out, f), 'rb').read()
            target, raw = f, blob
            if detect(blob) == 'ktgz':
                try:
                    raw = ktgz_decompress(blob)
                except Exception:
                    continue
                stem = f.rsplit('.', 1)[0]
                target = '%s.dec.%s' % (stem, ext_for(raw))
                open(os.path.join(out, target), 'wb').write(raw)
                nested[f] = {'ktgz': target, 'sha1': hashlib.sha1(raw).hexdigest()}
            if detect(raw) in CONTAINERS:
                sub = os.path.join(out, target + '.d')
                try:
                    extract_tree(raw, sub, None, True, depth + 1)
                    ok = pack_tree(sub) == raw
                except Exception:
                    ok = False
                if ok:
                    nested[target] = {'dir': target + '.d'}
                else:
                    shutil.rmtree(sub, ignore_errors=True)
    if nested:
        man['nested'] = nested
    json.dump(man, open(os.path.join(out, 'manifest.json'), 'w'), indent=1)
    return man

def pack_tree(src):
    """Repack a folder made by extract_tree; nested folders and .dec files are folded back first.
    A .dec file that is unchanged keeps the original compressed slot byte for byte."""
    man = json.load(open(os.path.join(src, 'manifest.json')))
    nested = man.get('nested', {})
    for f, info in nested.items():      # folders first: a .dec file can itself have a folder
        if 'dir' in info:
            open(os.path.join(src, f), 'wb').write(pack_tree(os.path.join(src, info['dir'])))
    for f, info in nested.items():
        if 'ktgz' in info:
            raw = open(os.path.join(src, info['ktgz']), 'rb').read()
            if hashlib.sha1(raw).hexdigest() != info['sha1']:
                open(os.path.join(src, f), 'wb').write(ktgz_compress(raw))
    return REPACK[man['type']](man, src)

def cmd_extract(path, out, typ=None, recursive=False):
    d = open(path, 'rb').read()
    t = typ or detect(d)
    if t not in EXTRACT:
        sys.exit('cannot extract type %r (use ktgz-d for KtGz)' % t)
    man = extract_tree(d, out, t, recursive)
    man['source'] = os.path.basename(path)
    json.dump(man, open(os.path.join(out, 'manifest.json'), 'w'), indent=1)
    print('%s -> %s (%s, %d files%s)' % (path, out, t, len(man['files']),
                                         ', %d nested' % len(man['nested']) if man.get('nested') else ''))

def cmd_repack(src, outpath):
    data = pack_tree(src)
    open(outpath, 'wb').write(data)
    print('%s -> %s (%d bytes)' % (src, outpath, len(data)))

def cmd_tree(path):
    """Print the container tree of a file (nested packages, KtGz slots...)."""
    def walk(d, ind, depth):
        t = detect(d)
        if t == 'ktgz':
            raw = ktgz_decompress(d)
            print('%sKtGz -> 0x%X bytes, %s' % (ind, len(raw), detect(raw) or ext_for(raw)))
            walk(raw, ind + '  ', depth + 1)
            return
        if t not in CONTAINERS or depth > 8:
            return
        tmp = tempfile.mkdtemp()
        try:
            man = EXTRACT[t](d, tmp)
            print('%s%s, %d %s' % (ind, t, len(man['files']), 'entries' if t == 'mdlk' else 'slots'))
            for f in man['files']:
                blob = open(os.path.join(tmp, f), 'rb').read()
                print('%s  %-22s 0x%08X  %s' % (ind, f, len(blob), blob[:8]))
                if detect(blob) in CONTAINERS + ('ktgz',):
                    walk(blob, ind + '    ', depth + 1)
        finally:
            shutil.rmtree(tmp)
    walk(open(path, 'rb').read(), '', 0)

def cmd_selftest(paths, recursive=False):
    bad = 0
    for p in paths:
        d = open(p, 'rb').read()
        t = detect(d)
        if t == 'ktgz':
            raw = ktgz_decompress(d)
            again = ktgz_decompress(ktgz_compress(raw))
            ok = raw == again
            print('%-40s ktgz  %s (0x%X bytes raw)' % (p, 'OK' if ok else 'FAIL', len(raw)))
        elif t in EXTRACT:
            tmp = tempfile.mkdtemp()
            try:
                man = extract_tree(d, tmp, t, recursive)
                ok = pack_tree(tmp) == d
            finally:
                shutil.rmtree(tmp)
            print('%-40s %-5s %s%s' % (p, t, 'OK' if ok else 'FAIL',
                                       ' (%d nested)' % len(man['nested']) if man.get('nested') else ''))
        else:
            print('%-40s skipped (type %s)' % (p, t))
            continue
        bad += not ok
    sys.exit(1 if bad else 0)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('info'); s.add_argument('file')
    s = sub.add_parser('extract'); s.add_argument('file'); s.add_argument('outdir')
    s.add_argument('--type', choices=sorted(EXTRACT))
    s.add_argument('-r', '--recursive', action='store_true',
                   help='also unpack nested containers and decompress KtGz slots')
    s = sub.add_parser('tree'); s.add_argument('file')
    s = sub.add_parser('repack'); s.add_argument('dir'); s.add_argument('out')
    s = sub.add_parser('ktgz-d'); s.add_argument('file'); s.add_argument('out')
    s = sub.add_parser('ktgz-c'); s.add_argument('file'); s.add_argument('out')
    s = sub.add_parser('selftest'); s.add_argument('files', nargs='+')
    s.add_argument('-r', '--recursive', action='store_true')
    a = ap.parse_args()
    if a.cmd == 'info':
        cmd_info(a.file)
    elif a.cmd == 'extract':
        cmd_extract(a.file, a.outdir, a.type, a.recursive)
    elif a.cmd == 'repack':
        cmd_repack(a.dir, a.out)
    elif a.cmd == 'ktgz-d':
        open(a.out, 'wb').write(ktgz_decompress(open(a.file, 'rb').read()))
    elif a.cmd == 'ktgz-c':
        open(a.out, 'wb').write(ktgz_compress(open(a.file, 'rb').read()))
    elif a.cmd == 'tree':
        cmd_tree(a.file)
    elif a.cmd == 'selftest':
        cmd_selftest(a.files, a.recursive)

if __name__ == '__main__':
    main()
