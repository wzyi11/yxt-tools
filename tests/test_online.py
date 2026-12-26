"""Task 5 tests: online.lua parsers (Youdao JSON / Eudic HTML) and the request scheduler."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness

FIX = os.path.join(ROOT, 'tests', 'fixtures')


def _fixture(name):
    with open(os.path.join(FIX, name), encoding='utf-8') as f:
        return f.read()


def main():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')
    h = make_harness('apps/wordbook')
    on = h.api.online
    assert on is not None, 'main.lua must export online in __TEST.api'

    # ---------- pure parsers
    ab = on.parse_youdao(h.lua(_fixture('youdao_abandon.json')))
    ab = h.py(ab)
    assert isinstance(ab, dict), ab
    assert ab['usphone'] == 'əˈbændən' and ab['ukphone'] == 'əˈbændən', ab
    assert '放弃' in ab['translation'] or '抛弃' in ab['translation'], ab['translation']
    assert len(ab['examples']) == 3, ab['examples']
    assert '<b>' not in ab['examples'][0]['en'] and 'abandon' in ab['examples'][0]['en']
    assert '风暴' in ab['examples'][0]['zh'] or '暴风雨' in ab['examples'][0]['zh'], ab['examples'][0]

    # synthetic: valid response with no example sentences
    noex = json.dumps({'ec': {'word': [{'usphone': 'test', 'trs': [
        {'tr': [{'l': {'i': ['n. 测试']}}]}]}]}})
    r2 = h.py(on.parse_youdao(h.lua(noex)))
    assert isinstance(r2, dict) and r2['translation'] == 'n. 测试' and len(r2['examples']) == 0, r2

    # legacy shape: tr with string l.i
    legacy = json.dumps({'ec': {'word': [{'ukphone': 'x', 'tr': [
        {'tr': [{'l': {'i': 'v. 旧格式'}}]}]}]}})
    r3 = h.py(on.parse_youdao(h.lua(legacy)))
    assert r3['translation'] == 'v. 旧格式' and r3['phonetic'] == 'x', r3

    assert on.parse_youdao(h.lua('<html>nope</html>')) is None
    assert on.parse_youdao(h.lua('{}')) == 'notfound'

    eu = h.py(on.parse_eudic(h.lua(_fixture('eudic_abandon.html'))))
    assert isinstance(eu, dict), eu
    assert '放弃' in eu['translation'] and '离弃' in eu['translation'], eu['translation']
    assert eu['phonetic'] == "ə'bændən", repr(eu['phonetic'])
    assert len(eu['examples']) == 0
    assert on.parse_eudic(h.lua('<html><body>没有</body></html>')) is None
    nf = '<html><head><title>欧路词典</title></head><body>未找到相关词条</body></html>'
    assert on.parse_eudic(h.lua(nf)) == 'notfound'

    # ---------- scheduler with the fake net
    ab_json = _fixture('youdao_abandon.json')
    eu_html = _fixture('eudic_abandon.html')

    # 1) Youdao success
    h.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h.fetch('abandon')
    assert h.net_pending() == 1, h.net_pending()
    h.net_flush()
    res = h.last_result()
    assert res['kind'] == 'youdao' and res['word'] == 'abandon', res
    assert res['entry']['translation'], res
    assert len(res['entry']['examples']) == 3
    assert h.result_count() == 1
    assert 300000 in h.keep_wifi_calls(), h.keep_wifi_calls()
    assert h.net_pending() == 0

    # 2) Youdao fails -> Eudic fallback
    h.net_set({'jsonapi?q=abandon': (500, 'oops'), 'dicts/en/abandon': (200, eu_html)})
    h.reset_result_count()
    h.fetch('abandon')
    h.net_flush()
    res = h.last_result()
    assert res['kind'] == 'eudic', res
    assert '舍弃' in res['entry']['translation'] or '离弃' in res['entry']['translation']
    assert len(res['entry']['examples']) == 0
    assert h.result_count() == 1

    # 3) Timeout: no response -> guard timer fires -> fail; late response ignored
    h.net_set({})
    h.reset_result_count()
    h.fetch('abandon')
    h.net_flush()  # nothing matches, request stays pending
    assert h.net_pending() == 1
    h.pump()        # 15 s guard fires
    res = h.last_result()
    assert res['kind'] == 'fail', res
    assert h.result_count() == 1
    h.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h.net_flush()   # late response: must be ignored
    assert h.result_count() == 1, 'late callback must be ignored'

    # 4) A new fetch invalidates the older one (ordering)
    h.net_set({'jsonapi?q=abandon': (200, ab_json), 'jsonapi?q=hello': (200, _fixture('youdao_hello.json'))})
    h.reset_result_count()
    h.fetch('abandon')
    h.fetch('hello')
    h.net_flush()
    assert h.result_count() == 1, h.result_count()
    assert h.last_result()['word'] == 'hello', h.last_result()
    assert h.last_result()['kind'] == 'youdao'

    # 5) cancel(): no callback at all
    h.net_set({'jsonapi?q=abandon': (200, ab_json)})
    h.reset_result_count()
    h.fetch('abandon')
    on.cancel()
    h.net_flush()
    assert h.result_count() == 0, h.result_count()

    # 6) both sources answer "no such word" -> notfound
    h.net_set({'jsonapi?q=qqq': (200, '{}'),
               'dicts/en/qqq': (200, nf)})
    h.reset_result_count()
    h.fetch('qqq')
    h.net_flush()
    assert h.last_result()['kind'] == 'notfound', h.last_result()

    # 7) Youdao bad JSON + Eudic also garbage -> fail
    h.net_set({'jsonapi?q=zzz': (200, '<html>x</html>'), 'dicts/en/zzz': (200, '<html>y</html>')})
    h.reset_result_count()
    h.fetch('zzz')
    h.net_flush()
    assert h.last_result()['kind'] == 'fail', h.last_result()

    # 8) release() calls keep_wifi(1)
    on.release()
    assert h.keep_wifi_calls()[-1] == 1, h.keep_wifi_calls()

    # in_flight reporting
    h.net_set({})
    h.fetch('abandon')
    assert h.text(on.in_flight()) == 'abandon'
    on.cancel()
    assert on.in_flight() is None
    print('ok online')


if __name__ == '__main__':
    main()
