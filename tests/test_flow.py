"""Task 6 tests: search flow (offline-first, auto vocab entry, online fill, eudic fallback, errors)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness

D24 = 1798070400  # 2026-12-24
FIX = os.path.join(ROOT, 'tests', 'fixtures')


def _fixture(name):
    with open(os.path.join(FIX, name), encoding='utf-8') as f:
        return f.read()



def _line_ok():
    return 'abandon\t2026-12-24\t\tv. 放弃\tok\t1\t\n'


def _type(h, word, ok=True):
    """Type a word on the in-app keyboard page and optionally press 确定."""
    for ch in word:
        name = 'key:space' if ch == ' ' else 'key:' + ch
        h.tap_rect('kbd', name)
    if ok:
        h.tap_rect('kbd', 'key:ok')


def _make(**kw):
    kw.setdefault('now', D24)
    return make_harness('apps/wordbook', **kw)


def main():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')
    ab_json = _fixture('youdao_abandon.json')
    eu_html = _fixture('eudic_abandon.html')
    nf = '<html><head><title>欧路词典</title></head><body>未找到相关词条</body></html>'

    # ---- 1) offline first, auto-add to today's vocab, then online fill
    h = _make()
    h.tap_rect('search', 'search')
    assert h.text(h.api.S.page) == 'kbd', h.text(h.api.S.page)
    _type(h, 'abandon')
    cur = h.py(h.api.S.current)
    assert h.text(h.api.S.page) == 'result', h.text(h.api.S.page)
    assert cur['word'] == 'abandon' and cur['state'] == 'need_ex', cur
    assert cur['date'] == '2026-12-24' and ('放弃' in cur['translation'] or '抛弃' in cur['translation'])
    raw = h.store_get('v202612.txt')
    assert raw is not None and 'abandon' in raw and '2026-12-24' in raw, raw
    meta = h.store_get('meta.txt')
    assert 'total=1' in meta and 'pending=1' in meta, repr(meta)
    assert h.net_pending() == 1, h.net_urls()
    # result page shows offline content before the network answers
    texts = h.texts()
    assert any('abandon' == t for t in texts), texts
    assert any('放弃' in t or '抛弃' in t for t in texts), texts
    # network arrives: Youdao success -> ok + examples, pending cleared
    h.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h.net_flush()
    cur = h.py(h.api.S.current)
    assert cur['state'] == 'ok', cur
    assert len(cur['examples']) == 3, cur['examples']
    meta = h.store_get('meta.txt')
    assert 'pending=0' in meta, repr(meta)
    texts = h.texts()
    assert any('有道' in t for t in texts), texts
    assert any('风暴' in t or '暴风雨' in t for t in texts), texts

    # ---- 2) keyboard page: invalid input, cancel, phrases
    h2 = _make()
    h2.tap_rect('search', 'search')
    assert h2.text(h2.api.S.page) == 'kbd'
    # empty confirm -> toast, stays on the keyboard page, no vocab, no request
    h2.tap_rect('kbd', 'key:ok')
    assert h2.text(h2.api.S.page) == 'kbd'
    assert len(h2.toasts()) == 1
    assert not [k for k in h2.store_keys() if k.startswith('v')], h2.store_keys()
    assert h2.net_pending() == 0
    # validation layer (do_query) still rejects bad input
    for bad in ['   ', '123', '中文', 'a' * 33]:
        n_toasts = len(h2.toasts())
        assert h2.api.query(h2.lua(bad)) is False
        assert len(h2.toasts()) == n_toasts + 1, (bad, h2.toasts())
        assert not [k for k in h2.store_keys() if k.startswith('v')], h2.store_keys()
        assert h2.net_pending() == 0
    # back cancels the keyboard page
    h2.tap_rect('kbd', 'back')
    assert h2.text(h2.api.S.page) == 'search'
    # phrase with a space is typeable and goes online (need_lookup)
    h2.tap_rect('search', 'search')
    _type(h2, 'ice cream')
    assert h2.text(h2.api.S.page) == 'result'
    assert h2.text(h2.api.S.current.state) == 'need_lookup'
    assert h2.text(h2.api.S.current.translation) == ''
    urls = h2.net_urls()
    assert any('jsonapi?q=ice%20cream' in u for u in urls), urls

    # ---- 3) repeat lookup: times increments, single record, first date kept
    h3 = _make()
    h3.api.query(h3.lua('abandon'))
    h3.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h3.net_flush()
    h3.api.query(h3.lua('abandon'))
    cur = h3.py(h3.api.S.current)
    assert cur['times'] == 2 and cur['date'] == '2026-12-24', cur
    lines = [l for l in h3.store_get('v202612.txt').splitlines() if l.startswith('abandon\t')]
    assert len(lines) == 1, lines

    # ---- 4) Youdao fails -> Eudic gives definition only -> need_ex
    h4 = _make()
    h4.net_set({'jsonapi?q=abandon': (500, 'oops'), 'dicts/en/abandon': (200, eu_html)})
    h4.api.query(h4.lua('abandon'))
    h4.net_flush()
    cur = h4.py(h4.api.S.current)
    assert cur['state'] == 'need_ex', (cur['state'], cur['translation'])
    assert '离弃' in cur['translation'] or '舍弃' in cur['translation'], cur['translation']
    assert cur['phonetic'] == "ə'bændən", cur['phonetic']
    assert len(cur['examples']) == 0

    # ---- 5) both sources fail -> ex_fail, status text shows failure
    h5 = _make()
    h5.net_set({'jsonapi?q=abandon': (500, 'x'), 'dicts/en/abandon': (500, 'y')})
    h5.api.query(h5.lua('abandon'))
    h5.net_flush()
    cur = h5.py(h5.api.S.current)
    assert cur['state'] == 'ex_fail', cur
    texts = h5.texts()
    assert any('失败' in t for t in texts), texts
    # retry button exists and works
    assert h5.has_rect('result', 'retry')

    # ---- 6) dictionary data read failure is shown, online can still fill
    h6 = _make(fail_data=['dict-001.txt'])
    h6.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h6.api.query(h6.lua('abandon'))
    texts = h6.texts()
    assert any('词典读取失败' in t for t in texts), texts
    h6.net_flush()
    cur = h6.py(h6.api.S.current)
    assert cur['state'] == 'ok' and cur['translation'] != '', cur

    # ---- 7) both sources say no such word -> notfound
    h7 = _make()
    h7.net_set({'jsonapi?q=qqqq': (200, '{}'), 'dicts/en/qqqq': (200, nf)})
    h7.api.query(h7.lua('qqqq'))
    h7.net_flush()
    cur = h7.py(h7.api.S.current)
    assert cur['state'] == 'notfound', cur

    # ---- 8) delete with confirm
    h8 = _make()
    h8.api.query(h8.lua('abandon'))
    h8.draw()
    assert h8.has_rect('result', 'delete')
    h8.tap_rect('result', 'delete')
    assert h8.dialogs(), 'confirm dialog should be shown'
    assert h8.text(h8.api.S.page) == 'search'
    assert 'abandon' not in (h8.store_get('v202612.txt') or '')


    # ---- 9) cancelling the confirm dialog must NOT delete or clear (device signature fn(ctx, false))
    h9 = _make(auto_confirm=False)
    h9.api.query(h9.lua('abandon'))
    assert h9.text(h9.api.S.page) == 'result'
    h9.tap_rect('result', 'delete')
    assert h9.dialogs(), 'confirm dialog should be shown'
    assert 'abandon' in (h9.store_get('v202612.txt') or ''), 'cancelled delete must keep the word'
    assert h9.text(h9.api.S.page) == 'result'
    _seed = h9.store_get('v202612.txt')
    h9.back()
    h9.tap_rect('search', 'settings') if h9.text(h9.api.S.page) == 'search' else None
    # cancel clear-all from settings
    h9b = _make(auto_confirm=False)
    h9b.store_set('v202612.txt', _seed)
    h9b.store_set('meta.txt', 'total=1\npending=1\n')
    h9b.L.execute('on_load(ctx)')
    h9b.tap_rect('search', 'settings')
    h9b.tap_rect('settings', 'clear')
    assert h9b.store_get('v202612.txt') is not None, 'cancelled clear must keep the file'
    assert 'abandon' in h9b.store_get('v202612.txt')

    # ---- 10) storage write failures are surfaced, not silent
    h10 = _make()
    h10.set_fail_write(True)
    h10.api.query(h10.lua('abandon'))
    assert any('保存失败' in t for t in h10.toasts()), h10.toasts()
    h10.set_fail_write(False)
    # delete failure
    h10b = _make()
    h10b.store_set('v202612.txt', _line_ok())
    h10b.store_set('meta.txt', 'total=1\npending=0\n')
    h10b.L.execute('on_load(ctx)')
    h10b.tap_rect('search', 'item:abandon')
    h10b.set_fail_write(True)
    h10b.tap_rect('result', 'delete')
    assert any('删除失败' in t for t in h10b.toasts()), h10b.toasts()
    assert 'abandon' in (h10b.store_get('v202612.txt') or ''), 'failed delete must keep the word'
    assert h10b.text(h10b.api.S.page) == 'result'
    h10b.set_fail_write(False)
    h10b.tap_rect('result', 'delete')
    assert 'abandon' not in (h10b.store_get('v202612.txt') or '')
    # clear failure
    h10c = _make()
    h10c.store_set('v202612.txt', _line_ok())
    h10c.store_set('meta.txt', 'total=1\npending=0\n')
    h10c.L.execute('on_load(ctx)')
    h10c.tap_rect('search', 'settings')
    h10c.set_fail_write(True)
    h10c.tap_rect('settings', 'clear')
    assert any('清空失败' in t for t in h10c.toasts()), h10c.toasts()
    assert h10c.store_get('v202612.txt') is not None

    print('ok flow')


if __name__ == '__main__':
    main()
