"""Task 8 tests: click fuzzer, tap-cost budget (<=150k Lua steps), text bounds sweep."""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness

D24 = 1798070400
FIX = os.path.join(ROOT, 'tests', 'fixtures')
BUDGET = 150000


def _fixture(name):
    with open(os.path.join(FIX, name), encoding='utf-8') as f:
        return f.read()


def _line(word, date='2026-12-24', phon='', tr='', state='ok', times=1, ex=''):
    return '\t'.join([word, date, phon, tr, state, str(times), ex])


def _texts(h):
    return [h.text(op[3]) for op in h.draw() if op[0] == 'text']


def _check_ops(h, where):
    ops = h.draw()
    texts = [h.text(op[3]) for op in ops if op[0] == 'text']
    assert not any(t.startswith('ERR ') for t in texts), (where, texts)
    assert len(ops) < 1000, (where, len(ops))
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
        assert x >= 0 and y >= 0 and x + w <= 480 and y + lh <= 800, (where, x, y, w, lh, h.text(s))


def _current_rects(h):
    page = h.text(h.api.S.page)
    r = h.py(h.api.R[page])
    if not r:
        return page, []
    return page, r


def main():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')
    ab = _fixture('youdao_abandon.json')
    hello = _fixture('youdao_hello.json')

    # ---------- 1) fuzzer: 2000 random steps, never a crash / ERR / draw overflow
    rng = random.Random(12345)
    store = {
        'v202612.txt': '\n'.join([
            _line('abandon', tr='v. 放弃；抛弃', state='need_ex'),
            _line('hello', tr='int. 喂，你好', state='need_ex'),
            _line('ephemeral', tr='adj. 短暂的', state='ok'),
            _line('a' * 32, tr='n. 长单词测试', state='need_lookup'),
            _line('zzzz', tr='', state='notfound'),
        ]) + '\n',
        'v202611.txt': '\n'.join([
            _line('oldword', date='2026-11-30', tr='n. 旧词', state='ok'),
            _line('broken', date='2026-11-29', tr='n. 失败词', state='ex_fail'),
        ]) + '\n',
        'meta.txt': 'total=7\npending=4\n',
    }
    h = make_harness('apps/wordbook', now=D24, store=store)
    h.net_set({'jsonapi?q=abandon': (200, ab), 'jsonapi?q=hello': (200, hello)})
    actions = 0
    for step in range(2000):
        h.draw()
        page, rects = _current_rects(h)
        roll = rng.random()
        if roll < 0.12:
            if any(x['name'] == 'search' for x in rects):
                h.tap_rect(page, 'search')   # opens the in-app keyboard page
                actions += 1
            else:
                h.back()
        elif roll < 0.75 and rects:
            names = [x['name'] for x in rects]
            name = rng.choice(names)
            try:
                h.tap_rect(page, name)
                actions += 1
            except KeyError:
                pass
        elif roll < 0.85:
            h.tap(rng.randrange(0, 480), rng.randrange(0, 800))
        elif roll < 0.95:
            h.back()
        else:
            if rng.random() < 0.5:
                h.net_flush()
            else:
                h.pump()
        if step % 50 == 0:
            _check_ops(h, 'fuzz step %d page %s' % (step, h.text(h.api.S.page)))
    _check_ops(h, 'fuzz end')
    assert actions > 500, actions  # the fuzzer actually interacted with the UI

    # ---------- 2) tap-cost budget
    store2 = {
        'v202612.txt': '\n'.join([
            _line('abandon', tr='v. 放弃；抛弃；遗弃；离弃', state='ok',
                  ex='The storm got worse. Finally I was obliged to abandon the car. >> 暴风雨越来越猛。'),
            _line('hello', tr='int. 喂，你好', state='ok'),
        ] + [_line('word%02d' % i, tr='n. 词%d' % i, state='ok') for i in range(20)]) + '\n',
        'meta.txt': 'total=22\npending=0\n',
    }
    h = make_harness('apps/wordbook', now=D24, store=store2)
    h.draw()
    c = h.cost(lambda: h.tap_rect('search', 'search'))
    assert c <= BUDGET, ('open keyboard', c)
    print('cost open keyboard:', c)
    for ch in 'abandon':
        c = h.cost(lambda: h.tap_rect('kbd', 'key:' + ch))
        assert c <= BUDGET, ('key tap', ch, c)
    c = h.cost(lambda: h.tap_rect('kbd', 'key:ok'))
    assert c <= BUDGET, ('query tap', c)
    print('cost query (keyboard ok):', c)
    h.net_flush()
    c = h.cost(lambda: h.tap_rect('result', 'back'))
    assert c <= BUDGET, ('back tap', c)
    print('cost back:', c)
    c = h.cost(lambda: h.tap_rect('search', 'vocab'))
    assert c <= BUDGET, ('open vocab', c)
    print('cost vocab page:', c)
    c = h.cost(lambda: h.tap_rect('vocab', 'next'))
    assert c <= BUDGET, ('vocab next', c)
    print('cost vocab next:', c)
    c = h.cost(lambda: h.tap_rect('vocab', 'prev'))
    assert c <= BUDGET, ('vocab prev', c)
    print('cost vocab prev:', c)
    c = h.cost(lambda: h.tap_rect('vocab', 'item:abandon'))
    assert c <= BUDGET, ('open item', c)
    print('cost open item:', c)
    h.draw()
    c = h.cost(lambda: h.tap_rect('result', 'back'))
    assert c <= BUDGET, ('back to vocab', c)
    h.draw()
    c = h.cost(lambda: h.tap_rect('vocab', 'back'))
    assert c <= BUDGET, ('vocab back', c)
    h.draw()
    c = h.cost(lambda: h.tap_rect('search', 'settings'))
    assert c <= BUDGET, ('open settings', c)
    print('cost settings:', c)

    # ---------- 3) text bounds sweep with pathological content
    long_word = 'a' * 32
    long_tr = ' / '.join(['v. 超长释义%d：这是一段很长的中文解释用来撑满整行并测试截断是否安全' % i for i in range(9)])
    long_ex = 'EN >> ' + 'x' * 500 + ' || ' + 'En2 >> ' + 'y' * 200
    store3 = {
        'v202612.txt': '\n'.join([
            _line(long_word, phon='ˌɪntərˌnæʃənəlɪ' * 3, tr=long_tr, state='ok', ex=long_ex),
            _line('missingphon', tr='n. 无音标', state='need_lookup'),
        ]) + '\n',
        'meta.txt': 'total=2\npending=1\n',
    }
    h = make_harness('apps/wordbook', now=D24, store=store3)
    _check_ops(h, 'sweep search')
    h.tap_rect('search', 'item:' + long_word)
    _check_ops(h, 'sweep result long')
    h.tap_rect('result', 'back')
    h.tap_rect('search', 'vocab')
    _check_ops(h, 'sweep vocab')
    h.tap_rect('vocab', 'back')
    h.tap_rect('search', 'settings')
    _check_ops(h, 'sweep settings')


    # ---------- 4) query cost stays within budget with 400 stored words (no full rescan per save)
    big = [_line('w%04d' % i, tr='n. 释义%d' % i, state='ok') for i in range(400)]
    big.insert(0, _line('abandon', tr='v. 放弃', state='ok'))
    store4 = {'v202612.txt': '\n'.join(big) + '\n', 'meta.txt': 'total=401\npending=0\n'}
    h = make_harness('apps/wordbook', now=D24, store=store4)
    h.draw()
    h.tap_rect('search', 'search')
    for ch in 'abandon':
        h.tap_rect('kbd', 'key:' + ch)
    c = h.cost(lambda: h.tap_rect('kbd', 'key:ok'))
    assert c <= BUDGET, ('query tap with 400 stored words', c)
    print('cost query (401 words stored):', c)

    print('ok budget')


if __name__ == '__main__':
    main()
