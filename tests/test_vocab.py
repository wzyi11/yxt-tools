"""Task 4 tests: vocab.lua monthly-files storage, dedupe, meta, pending, date math."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness

D24 = 1798070400   # 2026-12-24 00:00:00 UTC
D23 = 1797984000   # 2026-12-23
JAN02 = 1798848000  # 2027-01-02


def main():
    r = build_app('apps/wordbook')
    assert r.returncode == 0, (r.stdout or '') + (r.stderr or '')
    h = make_harness('apps/wordbook')
    v = h.api.vocab
    assert v is not None, 'main.lua must export vocab in __TEST.api'

    # --- date math
    assert h.text(v.date_of(0)) == '1970-01-01'
    assert h.text(v.date_of(1709164800)) == '2024-02-29'
    assert h.text(v.date_of(D24)) == '2026-12-24'
    assert h.text(v.date_of(JAN02)) == '2027-01-02'
    assert h.text(v.month_of('2026-12-24')) == '202612'
    h.set_now(D24)
    assert h.text(v.now_date()) == '2026-12-24'

    # --- new word + dedupe
    e = v.record_lookup('abandon', h.tab({'phonetic': 'x', 'translation': '放弃'}), h.lua('2026-12-24'))
    e = h.py(e)
    assert e['word'] == 'abandon' and e['state'] == 'need_ex' and e['times'] == 1, e
    assert e['date'] == '2026-12-24' and e['translation'] == '放弃' and e['phonetic'] == 'x'
    raw = h.store_get('v202612.txt')
    assert raw is not None and raw.count('\n') == 1 and len(raw.rstrip('\n').split('\t')) == 7, repr(raw)
    e2 = h.py(v.record_lookup('abandon', h.tab({'phonetic': 'x', 'translation': '放弃'}), h.lua('2026-12-24')))
    assert e2['times'] == 2 and e2['date'] == '2026-12-24'
    assert h.store_get('v202612.txt').count('abandon') == 1

    # --- unknown word (no offline entry)
    e3 = h.py(v.record_lookup('zzz', None, h.lua('2026-12-24')))
    assert e3['state'] == 'need_lookup' and e3['translation'] == '' and e3['times'] == 1, e3

    # --- counts / meta
    total, pending = v.counts()
    assert (total, pending) == (2, 2), (total, pending)
    meta = h.store_get('meta.txt')
    assert 'total=2' in meta and 'pending=2' in meta, repr(meta)

    # --- cross month
    h.set_now(JAN02)
    assert h.text(v.now_date()) == '2027-01-02'
    e4 = h.py(v.record_lookup('newyear', h.tab({'phonetic': 'n', 'translation': '新年'}), h.lua('2027-01-02')))
    assert e4['state'] == 'need_ex'
    assert h.store_get('v202701.txt') is not None and 'newyear' in h.store_get('v202701.txt')
    assert h.store_get('v202612.txt').count('abandon') == 1
    # finding an older word from a new month; re-lookup lands in the original month file
    found = v.find(h.lua('abandon'))
    fe, fm = (found[0], found[1]) if isinstance(found, tuple) else (found, None)
    assert fe is not None and h.text(fm) == '202612', (fe, fm)
    e5 = h.py(v.record_lookup('abandon', None, h.lua('2027-01-02')))
    assert e5['times'] == 3 and e5['date'] == '2026-12-24'
    assert 'abandon' not in h.store_get('v202701.txt')
    # pending list: newest date first, both words in it
    pend = h.py(v.pending())
    assert [p['word'] for p in pend][0] == 'newyear', [p['word'] for p in pend]
    assert set(p['word'] for p in pend) == {'newyear', 'abandon', 'zzz'}, [p['word'] for p in pend]

    # --- update examples / state and round trip
    ex = [{'en': 'He said >> hi', 'zh': '他说"嗨"'}, {'en': 'Second one', 'zh': '第二'}]
    u = h.py(v.update(h.lua('abandon'), h.tab({'examples': ex, 'state': 'ok'})))
    assert u['state'] == 'ok' and len(u['examples']) == 2, u
    assert u['examples'][0]['en'] == 'He said >> hi' and u['examples'][0]['zh'] == '他说"嗨"', u['examples']
    # reload from storage parses identically
    got = h.py(v.find(h.lua('abandon')))
    ge = got[0] if isinstance(got, tuple) else got
    ge = h.py(ge)
    assert ge['state'] == 'ok' and ge['examples'][1]['zh'] == '第二', ge
    # truncation limits: EN 120 chars, ZH 60 chars, max 3 examples
    long_en = 'a' * 200
    long_zh = '字' * 80
    u2 = h.py(v.update(h.lua('abandon'), h.tab({'examples': [
        {'en': long_en, 'zh': long_zh}, {'en': 'b', 'zh': 'b'}, {'en': 'c', 'zh': 'c'}, {'en': 'd', 'zh': 'd'}]})))
    assert len(u2['examples']) == 3, len(u2['examples'])
    assert len(u2['examples'][0]['en']) <= 120 and len(u2['examples'][0]['zh']) <= 60, u2['examples'][0]

    # --- today_entries
    h.set_now(D24)
    tod = h.py(v.today_entries(h.lua('2026-12-24')))
    assert set(t['word'] for t in tod) == {'abandon', 'zzz'}, [t['word'] for t in tod]

    # --- remove and clear
    assert v.remove(h.lua('zzz')) is True
    rz = v.find(h.lua('zzz'))
    assert (rz[0] if isinstance(rz, tuple) else rz) is None
    total, pending = v.counts()
    assert total == 2, (total, pending)
    # missing meta.txt is recomputed
    h.store_del('meta.txt')
    assert tuple(v.counts()) == (2, 1), v.counts()
    v.clear_all()
    assert not h.py(v.months()), h.py(v.months())
    assert h.store_get('v202612.txt') is None and h.store_get('v202701.txt') is None
    assert tuple(v.counts()) == (0, 0), v.counts()
    print('ok vocab')


if __name__ == '__main__':
    main()
