"""Tests for the external dictionary (v2): generator tools/make_xdict.py + dict.lua external lookup."""
import csv
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from harness_ext import build_app, make_harness

import make_xdict

D24 = 1798070400


def _write_csv(path, rows):
    fields = ['word', 'phonetic', 'definition', 'translation', 'pos', 'collins', 'oxford', 'tag',
              'bnc', 'frq', 'exchange', 'detail', 'audio']
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in fields})


def _sample_rows(n_extra=6):
    rows = [
        {'word': 'zzzyx', 'phonetic': 'ˈzɪks', 'translation': 'n. 测试生词'},
        {'word': 'Zebra', 'phonetic': 'z', 'translation': 'excluded uppercase'},
        {'word': 'no-trans', 'phonetic': 'x', 'translation': 'excluded hyphen'},
        {'word': 'emptytr', 'phonetic': 'x', 'translation': ''},
        {'word': 'zzzya', 'phonetic': '', 'translation': 'n. 无音标也行\nv. 第二行'},
    ]
    for i in range(n_extra):
        rows.append({'word': 'zzy' + chr(97 + i), 'phonetic': 'p', 'translation': 'n. 补充词%d' % i})
    return rows


def _lookup(h, word):
    r = h.api.dict.lookup(h.lua(word))
    if isinstance(r, tuple):
        return (r + (None, None))[:2]
    return r, None


def test_generator():
    with tempfile.TemporaryDirectory() as td:
        csvp = os.path.join(td, 'mini.csv')
        _write_csv(csvp, _sample_rows(8))
        out = os.path.join(td, 'xdict')
        info = make_xdict.generate(csv_path=csvp, out_dir=out, shard_bytes=120)
        idx_path = os.path.join(out, 'xdict.idx')
        assert os.path.isfile(idx_path)
        assert info['shards'] >= 2, info
        idx_lines = open(idx_path, encoding='utf-8').read().splitlines()
        assert len(idx_lines) == info['shards'], (len(idx_lines), info)
        words = []
        for ln in idx_lines:
            parts = ln.split('\t')
            assert len(parts) == 3, ln
            fn, first, last = parts
            body = open(os.path.join(out, fn), encoding='utf-8').read()
            assert len(body.encode('utf-8')) <= 120, (fn, len(body.encode('utf-8')))
            lines = [l for l in body.splitlines() if l]
            assert lines[0].startswith(first + '\t') and lines[-1].startswith(last + '\t'), (fn, first, last)
            for l in lines:
                f = l.split('\t')
                assert len(f) == 3, l
                words.append(f[0])
        assert words == sorted(words), 'words must be in byte order'
        assert 'zzzyx' in words and 'zzzya' in words
        assert 'Zebra' not in words and 'no-trans' not in words and 'emptytr' not in words
        assert info['words'] == len(words), (info, len(words))
        # multi-line translation joined with ' / '
        body = open(os.path.join(out, 'xdict.idx'), encoding='utf-8').read()
        joined = ''
        for fn in sorted(os.listdir(out)):
            if fn.endswith('.txt'):
                joined += open(os.path.join(out, fn), encoding='utf-8').read()
        assert 'n. 无音标也行 / v. 第二行' in joined, joined


def test_external_lookup_in_app():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')
    with tempfile.TemporaryDirectory() as td:
        csvp = os.path.join(td, 'mini.csv')
        _write_csv(csvp, _sample_rows(4))
        out = os.path.join(td, 'xdict')
        make_xdict.generate(csv_path=csvp, out_dir=out, shard_bytes=120)
        files = {}
        for fn in os.listdir(out):
            files[fn] = open(os.path.join(out, fn), encoding='utf-8').read()

        # without external dict: status says not installed
        h0 = make_harness('apps/wordbook', now=D24)
        assert '未安装' in h0.text(h0.api.dict.external_status()), h0.text(h0.api.dict.external_status())

        h = make_harness('apps/wordbook', now=D24, store=files)
        d = h.api.dict
        assert '已安装' in h.text(d.external_status()), h.text(d.external_status())
        e, err = _lookup(h, 'zzzyx')
        assert e is not None and err is None, (e, err)
        assert h.text(e.translation) == 'n. 测试生词' and h.text(e.phonetic) == 'ˈzɪks'
        # embedded dictionary still works (fallback after external miss)
        e, err = _lookup(h, 'abandon')
        assert e is not None and err is None
        assert '放弃' in h.text(e.translation) or '抛弃' in h.text(e.translation)
        # miss in both
        e, err = _lookup(h, 'qqqqzz')
        assert e is None and err is None
        # a phrase is still not looked up offline
        e, err = _lookup(h, 'ice cream')
        assert e is None and err is None

        # settings page shows external dictionary status
        h.tap_rect('search', 'settings')
        texts = h.texts()
        assert any('外置词库' in t and '已安装' in t for t in texts), texts

    # corrupted external shard: falls back to embedded instead of failing
    with tempfile.TemporaryDirectory() as td:
        csvp = os.path.join(td, 'mini.csv')
        _write_csv(csvp, _sample_rows(3))
        out = os.path.join(td, 'xdict')
        make_xdict.generate(csv_path=csvp, out_dir=out, shard_bytes=120)
        files = {fn: open(os.path.join(out, fn), encoding='utf-8').read()
                 for fn in os.listdir(out)}
        for fn in list(files):
            if fn.endswith('.txt'):
                files[fn] = 'garbage that is not a record\n'
        h = make_harness('apps/wordbook', now=D24, store=files)
        e, err = _lookup(h, 'zzzyx')
        assert e is None and err is None, (e, err)
        e, err = _lookup(h, 'abandon')
        assert e is not None and err is None
    print('ok xdict')


def main():
    test_generator()
    test_external_lookup_in_app()
    print('ok xdict')


if __name__ == '__main__':
    main()
