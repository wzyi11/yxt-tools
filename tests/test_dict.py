"""Task 3 tests: offline dict lookup (dict.lua) and ui.lua text helpers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness


def _lua_str(h, s):
    if isinstance(s, str) and s.startswith('_lua_'):
        pass
    return h.lua(s)


def _lookup(h, word):
    r = h.api.dict.lookup(_lua_str(h, word))
    if isinstance(r, tuple):
        entry, err = (r + (None, None))[:2]
    else:
        entry, err = r, None
    return entry, err


def _text(h, s):
    return h.text(s) if s is not None else None


def main():
    r = build_app('apps/wordbook')
    out = (r.stdout or '') + (r.stderr or '')
    assert r.returncode == 0, out
    h = make_harness('apps/wordbook')
    d = h.api.dict
    assert d is not None, 'main.lua must export dict in __TEST.api'

    # normalize / valid
    assert h.text(d.normalize(h.lua('  Abandon  '))) == 'abandon'
    assert h.text(d.normalize(h.lua('ice   cream'))) == 'ice cream'
    assert h.text(d.normalize(h.lua('  don\'t '))) == "don't"
    for bad in ['', '   ', '中文', 'a1', 'a' * 33, 'hello!', 'a/b']:
        assert d.valid(h.lua(bad)) is False, 'should be invalid: %r' % bad
    for good in ['a', 'abandon', "don't", 'ice cream', 'well-known', 'a' * 32]:
        assert d.valid(h.lua(good)) is True, 'should be valid: %r' % good

    # offline hits and clean misses
    e, err = _lookup(h, 'abandon')
    assert e is not None and err is None
    assert h.text(e.word) == 'abandon'
    assert '放弃' in _text(h, e.translation) or '抛弃' in _text(h, e.translation), _text(h, e.translation)
    assert _text(h, e.phonetic), 'phonetic should not be empty'
    e, err = _lookup(h, 'zzzz')
    assert e is None and err is None
    # non-alphabetic (valid input but phrases are not looked up offline)
    e, err = _lookup(h, 'ice cream')
    assert e is None and err is None

    # block boundaries: first word of block 1 and of block 2 (by index) are both found
    blocks = d._blocks
    assert blocks is not None and len(blocks) >= 2
    b1_last = h.text(blocks[1].last)
    b2_first = h.text(blocks[2].first)
    for w in (b1_last, b2_first):
        e, err = _lookup(h, w)
        assert e is not None and err is None, 'boundary word not found: ' + w
        assert h.text(e.word) == w

    # data read failure is surfaced, not silent
    word = h.text(blocks[1].first)
    h2 = make_harness('apps/wordbook', fail_data=['dict-001.txt'])
    e, err = _lookup(h2, word)
    assert e is None and err is not None, (e, err)
    assert 'data_error' in _text(h2, err), _text(h2, err)

    # ui.fit / ui.lines
    ui = h.api.ui
    assert ui is not None
    s = h.lua('这是一个非常长的中文标题需要截断显示')
    fitted = h.text(ui.fit(s, 'medium', 100))
    assert fitted.endswith('…'), fitted
    assert len(fitted.encode('utf-8')) * 12 <= 100, len(fitted.encode('utf-8')) * 12
    short = h.text(ui.fit(h.lua('abc'), 'medium', 200))
    assert short == 'abc'
    lines = ui.lines(h.lua('第一行\n第二行很长很长很长很长很长很长很长很长很长很长很长'), 'small', 120, 3)
    assert len(lines) <= 3, len(lines)
    for i in range(1, len(lines) + 1):
        ln = h.text(lines[i])
        assert len(ln.encode('utf-8')) * 10 <= 120, (ln, len(ln.encode('utf-8')))
    print('ok dict/ui')


if __name__ == '__main__':
    main()
