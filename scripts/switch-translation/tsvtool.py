#!/usr/bin/env python3
"""Translation helper for the Nintendo Switch (NoGUI) build.

The Switch frontend reads its UI translation from data/resources/translations/<lang>.tsv:

    context<TAB>source<TAB>translation[<TAB>note]

Commands:
  scan       List every translatable (context, source) pair used by core/util/nogui.
  bootstrap  Create a TSV from a Qt .ts file plus a supplement TSV (one-off; the TSV is the master afterwards).
  check      Validate a TSV: placeholders/format strings, coverage, and (optionally) font glyph coverage.

Only the Python standard library is required, except `check --font`, which needs fontTools.
"""

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET

# ---------------------------------------------------------------------------------------------------------------------
# Source scanning
# ---------------------------------------------------------------------------------------------------------------------

SCAN_DIRS = ('src/core', 'src/util', 'src/duckstation-nogui')
MACROS_WITH_CONTEXT = ['TRANSLATE_NOOP', 'TRANSLATE_STR', 'TRANSLATE_SV', 'TRANSLATE_FS', 'TRANSLATE',
                       'Host::TranslateToCString', 'Host::TranslateToStringView', 'Host::TranslateToString']
MACROS_FULLSCREENUI = ['FSUI_ICONSTR', 'FSUI_STR', 'FSUI_CSTR', 'FSUI_VSTR', 'FSUI_FSTR', 'FSUI_NSTR']
STRING_LITERAL = re.compile(r'(?:u8)?"((?:[^"\\\n]|\\.)*)"')
SIMPLE_ESCAPES = {'n': '\n', 't': '\t', '"': '"', '\\': '\\', "'": "'", 'r': '\r', '0': '\0', '?': '?'}


def c_unescape(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == '\\' and i + 1 < len(s):
            n = s[i + 1]
            if n == 'x':
                m = re.match(r'[0-9a-fA-F]+', s[i + 2:])
                out.append(chr(int(m.group(0), 16)))
                i += 2 + len(m.group(0))
                continue
            if n == 'u':
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
                continue
            out.append(SIMPLE_ESCAPES.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def strip_comments(src):
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c in '"\'':
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == '\\' else 1
            out.append(src[i:j + 1])
            i = j + 1
        elif src.startswith('//', i):
            j = src.find('\n', i)
            i = n if j < 0 else j
        elif src.startswith('/*', i):
            j = src.find('*/', i + 2)
            # keep line numbers stable
            out.append('\n' * src.count('\n', i, n if j < 0 else j + 2))
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def split_args(text, pos):
    depth, args, cur, i, quote = 1, [], [], pos, None
    while i < len(text):
        c = text[i]
        if quote:
            cur.append(c)
            if c == '\\':
                cur.append(text[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in '"\'':
            quote = c
            cur.append(c)
        elif c in '([{':
            depth += 1
            cur.append(c)
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                args.append(''.join(cur))
                return args
            cur.append(c)
        elif c == ',' and depth == 1:
            args.append(''.join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    return args


def literal(arg):
    arg = arg.strip()
    if not arg or STRING_LITERAL.sub('', arg).strip():
        return None
    parts = STRING_LITERAL.findall(arg)
    return c_unescape(''.join(parts)) if parts else None


def scan_sources(root):
    names = sorted(MACROS_WITH_CONTEXT + MACROS_FULLSCREENUI, key=len, reverse=True)
    pattern = re.compile(r'(?<![A-Za-z0-9_])(' + '|'.join(re.escape(n) for n in names) + r')\s*\(')
    found = {}
    for sub in SCAN_DIRS:
        base = os.path.join(root, sub)
        for dirpath, _, filenames in sorted(os.walk(base)):
            for fn in sorted(filenames):
                if not fn.endswith(('.cpp', '.h', '.inl')):
                    continue
                path = os.path.join(dirpath, fn)
                src = strip_comments(open(path, encoding='utf-8', errors='replace').read())
                for m in pattern.finditer(src):
                    if src[max(0, m.start() - 8):m.start()].rstrip().endswith('#define'):
                        continue
                    name = m.group(1)
                    args = split_args(src, m.end())
                    if name in MACROS_FULLSCREENUI:
                        idx = 1 if name == 'FSUI_ICONSTR' else 0
                        if len(args) <= idx:
                            continue
                        ctx, msg = 'FullscreenUI', literal(args[idx])
                    else:
                        if len(args) < 2:
                            continue
                        ctx, msg = literal(args[0]), literal(args[1])
                    if not ctx or msg is None or msg == '':
                        continue
                    line = src.count('\n', 0, m.start()) + 1
                    found.setdefault((ctx, msg), []).append((os.path.relpath(path, root), line))
    return found


# ---------------------------------------------------------------------------------------------------------------------
# File formats
# ---------------------------------------------------------------------------------------------------------------------

def load_ts(path):
    root = ET.parse(path).getroot()
    result = {}
    for ctx in root.findall('context'):
        name = ctx.findtext('name')
        for msg in ctx.findall('message'):
            tr = msg.find('translation')
            if tr is None or tr.get('type') in ('unfinished', 'obsolete', 'vanished') or tr.findall('numerusform'):
                continue
            text = ''.join(tr.itertext())
            if text:
                result[(name, msg.findtext('source') or '')] = text
    return result


def tsv_escape(s):
    return s.replace('\\', '\\\\').replace('\t', '\\t').replace('\r', '\\r').replace('\n', '\\n')


def tsv_unescape(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == '\\' and i + 1 < len(s):
            n = s[i + 1]
            mapped = {'n': '\n', 't': '\t', 'r': '\r', '\\': '\\'}.get(n)
            out.append(mapped if mapped is not None else '\\' + n)
            i += 2
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def load_tsv(path):
    """Returns a list of (line_number, context, source, translation, note)."""
    rows = []
    with open(path, encoding='utf-8-sig') as f:
        for lineno, line in enumerate(f, 1):
            line = line.rstrip('\r\n')
            if not line or line.startswith('#'):
                continue
            fields = line.split('\t')
            if len(fields) < 3:
                rows.append((lineno, None, line, None, 'malformed'))
                continue
            note = fields[3] if len(fields) > 3 else ''
            rows.append((lineno, tsv_unescape(fields[0]), tsv_unescape(fields[1]), tsv_unescape(fields[2]), note))
    return rows


# ---------------------------------------------------------------------------------------------------------------------
# Placeholder validation
# ---------------------------------------------------------------------------------------------------------------------

PRINTF_SPEC = re.compile(r'%(?:%|[-+#0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|ll|l|z|j|t|L)?[diouxXeEfFgGaAcspn])')
FMT_FIELD = re.compile(r'\{\{|\}\}|\{([^{}]*)\}|[{}]')


def strip_fmt_fields(s):
    """Removes {...} replacement fields (e.g. fmt chrono specs like {0:%H:%M}) before printf analysis."""
    return re.sub(r'\{[^{}]*\}', '', s.replace('{{', '').replace('}}', ''))


def printf_specs(s):
    return [m.group(0) for m in PRINTF_SPEC.finditer(strip_fmt_fields(s)) if m.group(0) != '%%']


def fmt_fields(s):
    """Returns (fields, error). fields = list of field strings (between braces)."""
    fields = []
    for m in FMT_FIELD.finditer(s):
        tok = m.group(0)
        if tok in ('{{', '}}'):
            continue
        if m.group(1) is None:
            return None, 'unbalanced brace'
        fields.append(m.group(1))
    return fields, None


def normalize_fmt(fields):
    """Turns fields into a sorted list of (index, spec). Auto-numbered fields get sequential indices."""
    auto = [f for f in fields if f == '' or f.startswith(':')]
    manual = [f for f in fields if not (f == '' or f.startswith(':'))]
    if auto and manual:
        return None, 'mixes automatic {} and manual {0} indexing'
    result = []
    if auto:
        for i, f in enumerate(fields):
            result.append((i, f[1:] if f.startswith(':') else ''))
    else:
        for f in fields:
            idx, _, spec = f.partition(':')
            if not idx.isdigit():
                return None, f'named/invalid field {{{f}}}'
            result.append((int(idx), spec))
    return sorted(result), None


def check_placeholders(src, tr):
    problems = []
    # printf style
    sp, tp = printf_specs(src), printf_specs(tr)
    if sp or tp:
        if sp != tp:
            problems.append(f'printf specifiers differ: {sp} vs {tp}')
    if sp:
        # In printf-style strings every '%' must start a conversion (or be escaped as %%).
        i, stripped = 0, strip_fmt_fields(tr)
        while True:
            i = stripped.find('%', i)
            if i < 0:
                break
            m = PRINTF_SPEC.match(stripped, i)
            if not m:
                problems.append(f'stray % at offset {i} (use %% for a literal percent sign)')
                break
            i = m.end()
    # fmt style
    sf, serr = fmt_fields(src)
    tf, terr = fmt_fields(tr)
    if serr is None and sf:
        if terr:
            problems.append(f'translation has {terr}')
        else:
            sn, e1 = normalize_fmt(sf)
            tn, e2 = normalize_fmt(tf)
            if e2:
                problems.append(f'translation {e2}')
            elif sn is not None and sorted(set(sn)) != sorted(set(tn)):
                problems.append(f'fmt fields differ: {sf} vs {tf}')
            elif sn is not None and len(sn) != len(tn) and sf and all(f == '' or f.startswith(':') for f in sf) \
                    and all(f == '' or f.startswith(':') for f in tf):
                problems.append(f'fmt field count differs: {sf} vs {tf}')
    elif serr is None and not sf and tf:
        problems.append(f'translation adds format fields {tf}')
    elif serr is None and not sf and terr:
        problems.append('translation contains an unbalanced brace')
    # whitespace that matters for layout
    if src.endswith('\n') != tr.endswith('\n'):
        problems.append('trailing newline differs')
    return problems


# ---------------------------------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------------------------------

CONTEXT_ORDER = ['FullscreenUI', 'OSDMessage', 'System', 'NoGUIHost', 'Settings']

HEADER = """# DuckStation (Nintendo Switch) - Korean UI translation
# Format : context<TAB>source<TAB>translation<TAB>note
# Escapes: \\n = newline, \\t = tab, \\\\ = backslash. Lines starting with # are comments.
# Keep {{}}, {{0}}, %s, %d ... placeholders exactly as in the source column (order included for % placeholders).
# Empty translation = the English source text is shown.
# note: new = translated for the Switch build, fix = corrected from the original translation,
#       (empty) = from the official DuckStation Korean translation by Hackjjang (duckstation-qt_ko.ts, GPL-3.0 era).
# This file can be overridden without rebuilding: copy it to sdmc:/switch/duckstation/resources/translations/{lang}.tsv
"""


def cmd_scan(args):
    found = scan_sources(args.root)
    for (ctx, msg), locs in sorted(found.items()):
        print(f'{ctx}\t{tsv_escape(msg)}\t{locs[0][0]}:{locs[0][1]}')
    print(f'# {len(found)} pairs', file=sys.stderr)


def sort_key(found):
    def key(item):
        (ctx, msg) = item
        order = CONTEXT_ORDER.index(ctx) if ctx in CONTEXT_ORDER else len(CONTEXT_ORDER)
        loc = found.get((ctx, msg), [('~', 0)])[0]
        return (order, ctx if order == len(CONTEXT_ORDER) else '', loc[0], loc[1], msg)
    return key


def cmd_bootstrap(args):
    found = scan_sources(args.root)
    ts = load_ts(args.ts)
    supplement = {}
    if args.supplement:
        for _, ctx, src, tr, note in load_tsv(args.supplement):
            if ctx is None:
                sys.exit(f'malformed supplement line: {src}')
            supplement[(ctx, src)] = (tr, note or 'new')
    keys = set(found) | set(supplement)
    rows = []
    for key in sorted(keys, key=sort_key(found)):
        if key in supplement:
            tr, note = supplement[key]
        elif key in ts:
            tr, note = ts[key], ''
        else:
            tr, note = '', ''
        rows.append((key[0], key[1], tr, note))
    with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(HEADER.format(lang=args.lang))
        for ctx, src, tr, note in rows:
            f.write(f'{tsv_escape(ctx)}\t{tsv_escape(src)}\t{tsv_escape(tr)}\t{note}\n')
    done = sum(1 for r in rows if r[2])
    print(f'wrote {len(rows)} entries ({done} translated) to {args.out}')
    unused = [k for k in supplement if k not in found]
    for k in unused:
        print(f'note: supplement entry not found in sources: {k}', file=sys.stderr)


def cmd_check(args):
    rows = load_tsv(args.tsv)
    errors, warnings = [], []
    seen = {}
    for lineno, ctx, src, tr, note in rows:
        if ctx is None:
            errors.append(f'{lineno}: malformed line (needs at least 3 tab separated columns)')
            continue
        if (ctx, src) in seen:
            warnings.append(f'{lineno}: duplicate of line {seen[(ctx, src)]} ({ctx}: {src[:40]!r})')
        seen[(ctx, src)] = lineno
        if not tr:
            continue
        for p in check_placeholders(src, tr):
            errors.append(f'{lineno}: [{ctx}] {src[:50]!r}: {p}')
    if args.root:
        found = scan_sources(args.root)
        translated_keys = {(r[1], r[2]) for r in rows if r[1] is not None and r[3]}
        missing = [k for k in found if k not in seen]
        untranslated = [k for k in found if k in seen and k not in translated_keys]
        stale = [k for k in seen if k not in found]
        print(f'sources: {len(found)} pairs, in tsv: {len(found) - len(missing)}, '
              f'translated: {len(found) - len(missing) - len(untranslated)}, missing from tsv: {len(missing)}, '
              f'tsv entries not in sources: {len(stale)}')
        for k in missing[:50]:
            warnings.append(f'missing from tsv: [{k[0]}] {k[1][:60]!r}')
    if args.font:
        from fontTools.ttLib import TTFont
        cmap = TTFont(args.font).getBestCmap()
        chars = set()
        for _, ctx, src, tr, note in rows:
            if tr:
                chars.update(c for c in tr if ord(c) >= 0x80)
        icon_ranges = [(0x2196, 0x2199), (0x219e, 0x21a1), (0x21b0, 0x21b3), (0x21ba, 0x21c3), (0x21c7, 0x21ca),
                       (0x21d0, 0x21d4), (0x21dc, 0x21dd), (0x21e0, 0x21e3), (0x21ed, 0x21ee), (0x21f7, 0x21f8),
                       (0x21fa, 0x21fb), (0x21fd, 0x21fe), (0x227a, 0x227f), (0x2284, 0x2284), (0x235e, 0x235e),
                       (0x2360, 0x2361), (0x2364, 0x2366), (0x23b2, 0x23b4), (0x23f4, 0x23f7), (0x2427, 0x243a),
                       (0x243c, 0x243e), (0x2460, 0x246b), (0x24f5, 0x24fd), (0x24ff, 0x24ff), (0x278a, 0x278e),
                       (0x27fc, 0x27fc), (0xe000, 0xf8ff), (0xff21, 0xff3a)]
        lacking = sorted(c for c in chars if ord(c) not in cmap)
        icons = sorted(c for c in chars if any(a <= ord(c) <= b for a, b in icon_ranges))
        if lacking:
            errors.append('font lacks glyphs: ' + ''.join(lacking))
        if icons:
            warnings.append('these characters are drawn by the icon fonts, not the text font: ' + ''.join(icons))
        print(f'font covers {len(chars) - len(lacking)}/{len(chars)} non-ASCII characters used by the translation')
    for w in warnings:
        print('warning:', w)
    for e in errors:
        print('error:', e)
    print(f'{len(rows)} entries, {len(errors)} errors, {len(warnings)} warnings')
    return 1 if errors else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('scan')
    p.add_argument('--root', default='.')
    p = sub.add_parser('bootstrap')
    p.add_argument('--root', default='.')
    p.add_argument('--ts', required=True)
    p.add_argument('--supplement')
    p.add_argument('--lang', default='ko')
    p.add_argument('--out', required=True)
    p = sub.add_parser('check')
    p.add_argument('tsv')
    p.add_argument('--root', help='repository root, to report coverage against the sources')
    p.add_argument('--font', help='font file to verify glyph coverage (needs fontTools)')
    args = ap.parse_args()
    if args.cmd == 'scan':
        cmd_scan(args)
    elif args.cmd == 'bootstrap':
        cmd_bootstrap(args)
    else:
        sys.exit(cmd_check(args))


if __name__ == '__main__':
    main()
