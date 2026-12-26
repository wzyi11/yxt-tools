"""Task 6/7 tests: render every page (and states), check draw budget and text bounds."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness

D24 = 1798070400
OUT = os.path.join(ROOT, 'tests', 'out')
FIX = os.path.join(ROOT, 'tests', 'fixtures')


def _fixture(name):
    with open(os.path.join(FIX, name), encoding='utf-8') as f:
        return f.read()


def _line(word, date='2026-12-24', phon='', tr='', state='ok', times=1, ex=''):
    return '\t'.join([word, date, phon, tr, state, str(times), ex])


def _make(**kw):
    kw.setdefault('now', D24)
    return make_harness('apps/wordbook', **kw)


def _check(h, name):
    """Draw the current screen, assert budget/bounds/no ERR, save a PNG."""
    os.makedirs(OUT, exist_ok=True)
    ops = h.draw()
    texts = [h.text(op[3]) for op in ops if op[0] == 'text']
    assert not any(t.startswith('ERR ') for t in texts), (name, texts)
    assert len(ops) < 1000, (name, len(ops))
    for op in ops:
        if op[0] != 'text':
            continue
        x, y, s, opt = op[1], op[2], op[3], (op[4] if len(op) > 4 else None)
        lh = 24
        if opt is not None:
            try:
                lh = int(opt['font']['line_height'])
            except Exception:
                lh = 24
        w = len(s.encode('latin-1')) * (lh * 52 // 100)
        assert x >= 0 and y >= 0, (name, x, y, h.text(s))
        assert x + w <= 480, (name, 'x overflow', x, w, h.text(s))
        assert y + lh <= 800, (name, 'y overflow', y, lh, h.text(s))
    h.render_png(os.path.join(OUT, name + '.png'))
    return texts


def _seed(h, lines, meta=None):
    h.store_set('v202612.txt', '\n'.join(lines) + '\n')
    if meta:
        h.store_set('meta.txt', meta)
    h.L.execute('on_load(ctx)')


def main():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')
    ab_json = _fixture('youdao_abandon.json')

    # ---- search page: empty
    h = _make()
    texts = _check(h, 'search_empty')
    assert any('今天还没有查过词' in t for t in texts), texts
    assert any('全部生词本' in t for t in texts)

    # ---- search page: today's words (one long translation / one pending)
    h = _make()
    _seed(h, [
        _line('abandon', tr='v. 放弃；抛弃', state='need_ex'),
        _line('ephemeral', phon='ɪˈfemərəl', tr='adj. 短暂的；朝生暮死的；转瞬即逝的', state='ok'),
        _line('zzzz', state='notfound'),
    ], meta='total=3\npending=1\n')
    texts = _check(h, 'search_today')
    assert any('今日生词' in t for t in texts), texts
    assert any(t == 'abandon' for t in texts)
    assert h.has_rect('search', 'item:abandon')
    assert h.has_rect('search', 'settings') and h.has_rect('search', 'vocab')

    # ---- in-app keyboard page
    h = _make()
    h.tap_rect('search', 'search')
    assert h.text(h.api.S.page) == 'kbd'
    texts = _check(h, 'kbd_page')
    assert any('输入单词' in t for t in texts), texts
    h.tap_rect('kbd', 'key:a')
    h.tap_rect('kbd', 'key:b')
    texts = _check(h, 'kbd_typed')
    assert any('ab' == t for t in texts), texts
    h.tap_rect('kbd', 'back')
    assert h.text(h.api.S.page) == 'search'

    # ---- result: ok with examples (Youdao)
    h = _make()
    h.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h.api.query(h.lua('abandon'))
    h.net_flush()
    texts = _check(h, 'result_ok_examples')
    assert any('abandon' == t for t in texts)
    assert any('有道' in t for t in texts), texts
    assert not h.has_rect('result', 'retry')
    assert h.has_rect('result', 'delete') and h.has_rect('result', 'back')

    # ---- result: need_ex (Eudic gave a definition only; retry visible after the request ends)
    h = _make()
    h.net_set({'jsonapi?q=abandon': (500, 'x'), 'dicts/en/abandon': (200, _fixture('eudic_abandon.html'))})
    h.api.query(h.lua('abandon'))
    h.net_flush()
    texts = _check(h, 'result_need_ex')
    assert any('待补全' in t for t in texts), texts
    assert h.has_rect('result', 'retry')

    # ---- result: needed states + long translation (6 lines) + no phonetic
    long_tr = ' / '.join(['v. 这是一个很长很长的释义用来测试六行截断显示是否安全不会超出屏幕边界%d' % i for i in range(8)])
    h = _make()
    _seed(h, [_line('longish', tr=long_tr, state='ok')], meta='total=1\npending=0\n')
    h.api.query(h.lua('longish'))
    texts = _check(h, 'result_long')
    assert any('已加入' in t for t in texts), texts

    # ---- result: need_lookup / ex_fail / notfound (opened from today's list, no fetch)
    for state, fname, needle in [('need_lookup', 'result_need_lookup', '未收录'),
                                 ('ex_fail', 'result_ex_fail', '失败'),
                                 ('notfound', 'result_notfound', '未收录')]:
        h2 = _make()
        _seed(h2, [_line('qwertyy', tr=('n. 某词' if state != 'need_lookup' else ''), state=state)],
              meta='total=1\npending=0\n')
        h2.tap_rect('search', 'item:qwertyy')
        assert h2.text(h2.api.S.page) == 'result'
        texts = _check(h2, fname)
        assert any(needle in t for t in texts), (state, texts)

    # ---- result: dictionary read failure notice
    h = _make(fail_data=['dict-001.txt'])
    h.api.query(h.lua('abandon'))
    texts = _check(h, 'result_dict_error')
    assert any('词典读取失败' in t for t in texts), texts


    # ================= Task 7: vocab page, settings page =================
    lines = []
    for i in range(5):
        lines.append(_line('worda%d' % i, date='2026-12-24', tr='n. 释义A%d' % i, state='ok'))
    for i in range(5):
        lines.append(_line('wordb%d' % i, date='2026-12-23', tr='n. 释义B%d' % i, state='need_ex'))
    for i in range(5):
        lines.append(_line('wordc%d' % i, date='2026-12-22', tr='n. 释义C%d' % i, state='need_lookup'))
    h = _make()
    _seed(h, lines, meta='total=15\npending=10\n')
    h.tap_rect('search', 'vocab')
    assert h.text(h.api.S.page) == 'vocab'
    texts = _check(h, 'vocab_page1')
    assert any('共 15' in t for t in texts), texts
    assert any('2026-12-24' in t for t in texts), texts
    assert any('待补' in t for t in texts), texts
    assert h.has_rect('vocab', 'next') and not h.has_rect('vocab', 'prev')
    assert h.has_rect('vocab', 'item:worda0')
    h.tap_rect('vocab', 'next')
    texts2 = _check(h, 'vocab_page2')
    assert h.has_rect('vocab', 'prev') and not h.has_rect('vocab', 'next')
    assert h.has_rect('vocab', 'item:wordc4')
    h.tap_rect('vocab', 'prev')
    assert int(h.api.S.vocab_page) == 1
    h.tap_rect('vocab', 'item:worda0')
    assert h.text(h.api.S.page) == 'result'
    _check(h, 'result_from_vocab')
    h.tap_rect('result', 'back')
    assert h.text(h.api.S.page) == 'vocab'

    # empty vocab page
    h = _make()
    h.tap_rect('search', 'vocab')
    texts = _check(h, 'vocab_empty')
    assert any('还没有生词' in t for t in texts), texts

    # settings page + clear
    h = _make()
    _seed(h, lines, meta='total=15\npending=10\n')
    h.tap_rect('search', 'settings')
    texts = _check(h, 'settings')
    assert any('0.1.2' in t for t in texts), texts
    assert any('10' in t for t in texts), texts
    assert h.has_rect('settings', 'allfill') and h.has_rect('settings', 'clear')
    h.tap_rect('settings', 'clear')
    assert h.dialogs()
    assert any('已清空' in t for t in h.toasts()), h.toasts()
    assert h.store_get('v202612.txt') is None
    h.tap_rect('settings', 'back')
    assert h.text(h.api.S.page) == 'search'

    print('ok pages (task 6+7)')


if __name__ == '__main__':
    main()
