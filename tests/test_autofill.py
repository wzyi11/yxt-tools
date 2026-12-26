"""Task 7 tests: background fill queue (startup auto queue, stop on first failure, 5/session, preemption, manual)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness

D24 = 1798070400  # 2026-12-24


def _youdao(word, trans):
    return json.dumps({'ec': {'word': [{'usphone': 'ph_' + word, 'trs': [
        {'tr': [{'l': {'i': [trans]}}]}]}]}})


def _line(word, state, date='2026-12-24', tr='离线释义', phon='', ex='', times=1):
    return '\t'.join([word, date, phon, tr, state, str(times), ex])


def _pending_store(words, state='need_ex'):
    lines = [_line(w, state) for w in words]
    return {'v202612.txt': '\n'.join(lines) + '\n',
            'meta.txt': 'total=%d\npending=%d\n' % (len(words), len(words))}


def _states(h):
    text = h.store_get('v202612.txt') or ''
    out = {}
    for ln in text.splitlines():
        f = ln.split('\t')
        if f and f[0]:
            out[f[0]] = f[4]
    return out


def _make(store=None, **kw):
    kw.setdefault('now', D24)
    return make_harness('apps/wordbook', store=store, **kw)


def main():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')

    # ---- 1) startup auto queue fills all pending words (<= 5)
    words = ['alpha', 'beta', 'gamma']
    h = _make(store=_pending_store(words))
    assert h.net_pending() == 1, h.net_urls()  # on_load started the queue
    h.net_set({'jsonapi?q=' + w: (200, _youdao(w, 'n. 测试' + w)) for w in words})
    h.net_flush()
    st = _states(h)
    assert st == {w: 'ok' for w in words}, st
    assert h.api.S.queue is None
    assert h.text(h.api.online.in_flight()) is None
    assert h.net_pending() == 0

    # ---- 2) first failure stops the auto queue for this session
    h = _make(store=_pending_store(['aaa', 'bbb', 'ccc']))
    assert h.net_pending() == 1
    h.pump()  # 15 s guard -> fail
    st = _states(h)
    # pending order is date desc, then file order reversed -> 'ccc' is tried first
    assert st['ccc'] == 'ex_fail' and st['aaa'] == 'need_ex' and st['bbb'] == 'need_ex', st
    assert h.api.S.queue is None
    assert len(h.net_urls()) == 1, h.net_urls()  # no further requests were made

    # ---- 3) at most 5 automatic per session
    seven = ['w1', 'w2', 'w3', 'w4', 'w5', 'w6', 'w7']
    h = _make(store=_pending_store(seven))
    h.net_set({'jsonapi?q=' + w: (200, _youdao(w, 'n. 词')) for w in seven})
    h.net_flush()
    st = _states(h)
    assert sum(1 for w in seven if st[w] == 'ok') == 5, st
    assert sum(1 for w in seven if st[w] == 'need_ex') == 2, st
    assert h.api.S.queue is None

    # ---- 4) a user query preempts the auto queue; old callbacks ignored
    h = _make(store=_pending_store(['aaa', 'bbb', 'ccc']))
    assert h.net_pending() == 1
    h.net_set({'jsonapi?q=apple': (200, _youdao('apple', 'n. 苹果')),
               'jsonapi?q=aaa': (200, _youdao('aaa', 'n. 甲'))})
    h.api.query(h.lua('apple'))
    assert h.api.S.queue is None
    h.net_flush()
    st = _states(h)
    assert st['apple'] == 'ok', st
    assert st['aaa'] == 'need_ex' and st['bbb'] == 'need_ex', st  # queue stayed paused
    assert h.py(h.api.S.current)['word'] == 'apple'

    # ---- 5) manual "fill all" from settings: no 5 cap, fills every pending word
    h = _make()
    store = _pending_store(seven)
    # seed as ok first so on_load does not auto-start, then make them pending again
    ok_store = {'v202612.txt': '\n'.join(_line(w, 'ok') for w in seven) + '\n',
                'meta.txt': 'total=0\npending=0\n'}
    h = _make(store=ok_store)
    assert h.net_pending() == 0
    h.store_set('v202612.txt', store['v202612.txt'])
    h.store_set('meta.txt', store['meta.txt'])
    h.tap_rect('search', 'settings')
    assert h.text(h.api.S.page) == 'settings'
    h.net_set({'jsonapi?q=' + w: (200, _youdao(w, 'n. 词')) for w in seven})
    h.tap_rect('settings', 'allfill')
    assert h.api.S.queue is not None
    h.net_flush()
    st = _states(h)
    assert all(st[w] == 'ok' for w in seven), st
    assert h.api.S.queue is None

    # ---- 6) manual fill-all stops on first failure with a toast
    h = _make(store=ok_store)
    h.store_set('v202612.txt', store['v202612.txt'])
    h.store_set('meta.txt', store['meta.txt'])
    h.tap_rect('search', 'settings')
    # pending order: w7 first, then w6 ...; only w7 answers, w6 times out
    h.net_set({'jsonapi?q=w7': (200, _youdao('w7', 'n. 词'))})
    h.tap_rect('settings', 'allfill')
    h.net_flush()          # w7 succeeds, next request (w6) has no pattern -> pending
    assert h.net_pending() == 1, h.net_urls()
    h.pump()               # timeout on w6 -> fail -> stop
    st = _states(h)
    assert st['w7'] == 'ok', st
    assert st['w6'] == 'ex_fail', st
    assert st['w5'] == 'need_ex' and st['w1'] == 'need_ex', st
    assert h.api.S.queue is None
    assert any('联网失败' in t or '已停止' in t for t in h.toasts()), h.toasts()

    # ---- 7) result page retry fires a new request and succeeds
    h = _make()
    h.net_set({'jsonapi?q=abandon': (500, 'x'), 'dicts/en/abandon': (500, 'y')})
    h.api.query(h.lua('abandon'))
    h.net_flush()
    assert h.text(h.api.S.current.state) == 'ex_fail'
    h.draw()
    assert h.has_rect('result', 'retry')
    ab_json = open(os.path.join(ROOT, 'tests', 'fixtures', 'youdao_abandon.json'), encoding='utf-8').read()
    h.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h.tap_rect('result', 'retry')
    h.net_flush()
    assert h.text(h.api.S.current.state) == 'ok'
    assert len(h.py(h.api.S.current)['examples']) == 3

    # ---- 8) on_leave cancels in-flight queue and releases wifi
    h = _make(store=_pending_store(['aaa', 'bbb']))
    assert h.net_pending() == 1
    h.L.execute('on_leave()')
    assert h.api.S.queue is None
    h.net_flush()
    st = _states(h)
    assert st['aaa'] == 'need_ex' and st['bbb'] == 'need_ex', st
    assert h.keep_wifi_calls()[-1] == 1, h.keep_wifi_calls()

    print('ok autofill')


if __name__ == '__main__':
    main()
