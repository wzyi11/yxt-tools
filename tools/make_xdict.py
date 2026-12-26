"""Generate the EXTERNAL dictionary for the wordbook app (v2).

The mini-app package cannot hold a big dictionary (installer limit ~34 MB, data section <= 128
files and ~45 KB per file). This tool packs the full ECDICT word list (~330k words) into shards
that are copied by hand into the app sandbox over USB:

    F:\\XTApps\\wordbook\\files\\xdict.idx
    F:\\XTApps\\wordbook\\files\\xd-001.txt ...

The app reads them through ctx.storage (quota 128 MB / 512 files). Format of each shard line:
    word \t phonetic \t translation
Records are variable length (the app scans the whole shard text). xdict.idx lists
    file \t first_word \t last_word
one block per line, sorted by word.

    python tools/make_xdict.py OUT_DIR [--ecdict PATH] [--shard-bytes N]
"""
import argparse
import csv
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SHARD_BYTES = 190000   # stay below ~200 KB per file
WORD_RE = re.compile(r'^[a-z]{1,20}$')


def _clean_spaces(s):
    return ' '.join((s or '').replace('\t', ' ').split())


def _clean_translation(s):
    lines = []
    for ln in (s or '').replace('\r', '').split('\n'):
        ln = ' '.join(ln.replace('\t', ' ').split())
        if ln:
            lines.append(ln)
    return ' / '.join(lines)


def select_entries(csv_path):
    """Return [(word, line)] sorted by word bytes. Keeps lowercase a-z words with a translation."""
    seen = {}
    with open(csv_path, encoding='utf-8', errors='ignore', newline='') as f:
        for row in csv.DictReader(f):
            w = (row.get('word') or '').strip()
            if not WORD_RE.match(w):
                continue
            tr = _clean_translation(row.get('translation'))
            if not tr:
                continue
            if w in seen:
                continue
            ph = _clean_spaces(row.get('phonetic'))
            seen[w] = w + '\t' + ph + '\t' + tr
    return sorted(seen.items(), key=lambda kv: kv[0].encode('utf-8'))


def generate(csv_path, out_dir, shard_bytes=DEFAULT_SHARD_BYTES):
    entries = select_entries(csv_path)
    os.makedirs(out_dir, exist_ok=True)
    for fn in os.listdir(out_dir):
        if (fn.startswith('xd-') and fn.endswith('.txt')) or fn == 'xdict.idx':
            os.remove(os.path.join(out_dir, fn))
    shards = []
    cur_lines, cur_bytes, cur_first, cur_last = [], 0, None, None
    for word, line in entries:
        lb = len(line.encode('utf-8')) + 1
        if cur_lines and cur_bytes + lb > shard_bytes:
            shards.append((cur_lines, cur_first, cur_last))
            cur_lines, cur_bytes, cur_first = [], 0, None
        if cur_first is None:
            cur_first = word
        cur_last = word
        cur_lines.append(line)
        cur_bytes += lb
    if cur_lines:
        shards.append((cur_lines, cur_first, cur_last))

    index = []
    total_bytes = 0
    for i, (lines, first, last) in enumerate(shards, 1):
        fn = 'xd-%03d.txt' % i
        body = '\n'.join(lines) + '\n'
        with open(os.path.join(out_dir, fn), 'w', encoding='utf-8', newline='\n') as f:
            f.write(body)
        total_bytes += len(body.encode('utf-8'))
        index.append('%s\t%s\t%s' % (fn, first, last))
    with open(os.path.join(out_dir, 'xdict.idx'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(index) + '\n')
    return {'words': len(entries), 'shards': len(shards), 'bytes': total_bytes}


def find_ecdict():
    env = os.environ.get('ECDICT_CSV')
    cands = [env] if env else []
    cands += [os.path.join(ROOT, '..', 'data-src', 'ecdict.csv'),
              os.path.join(ROOT, 'data-src', 'ecdict.csv')]
    for p in cands:
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    raise SystemExit('make_xdict: ecdict.csv not found; pass --ecdict or set ECDICT_CSV')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out_dir')
    ap.add_argument('--ecdict', default=None)
    ap.add_argument('--shard-bytes', type=int, default=DEFAULT_SHARD_BYTES)
    a = ap.parse_args(argv)
    csv_path = a.ecdict or find_ecdict()
    info = generate(csv_path, a.out_dir, a.shard_bytes)
    print('make_xdict: %d words, %d shards, %.1f MB -> %s' % (
        info['words'], info['shards'], info['bytes'] / 1048576.0, a.out_dir))


if __name__ == '__main__':
    main()
