"""Task 3 tests: minimal JSON decoder (json.lua) used for the Youdao response."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness


def _fixture_text(name):
    with open(os.path.join(ROOT, 'tests', 'fixtures', name), encoding='utf-8') as f:
        return f.read()


def main():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')
    h = make_harness('apps/wordbook')
    js = h.api.json
    assert js is not None, 'main.lua must export json in __TEST.api'

    # scalars, arrays, nested objects, empty object, escapes (incl. \uXXXX and surrogate pair)
    src = r'{"a":"x\u4e2d\ud83d\ude00\n\"q\"\/\\","b":[1,2,{"c":null}],"d":{},"e":true,"f":false,"g":-3.5,"h":[]}'
    v = js.decode(h.lua(src))
    assert h.text(v['a']) == 'x中😀\n"q"/\\', repr(h.text(v['a']))
    assert v['b'][1] == 1 and v['b'][2] == 2
    assert v['b'][3]['c'] is None
    assert v['e'] is True and v['f'] is False and abs(v['g'] + 3.5) < 1e-9
    assert len(v['d']) == 0 and len(v['h']) == 0

    # real Youdao fixture: ec.word[0] has usphone/ukphone and trs -> tr -> l -> i (list)
    youdao = js.decode(h.lua(_fixture_text('youdao_abandon.json')))
    w = youdao['ec']['word'][1]
    assert h.text(w['usphone']) == 'əˈbændən'
    assert h.text(w['ukphone']) == 'əˈbændən'
    trs = w['trs'][1]['tr'][1]['l']['i']
    assert '放弃' in h.text(trs[1]) or '抛弃' in h.text(trs[1]), h.text(trs[1])
    pairs = youdao['blng_sents_part']['sentence-pair']
    assert len(pairs) == 3

    # malformed input raises a Lua error
    bad = False
    try:
        js.decode(h.lua('{"a":'))
    except Exception:
        bad = True
    assert bad, 'malformed JSON should raise'
    print('ok json')


if __name__ == '__main__':
    main()
