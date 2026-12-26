"""Task 2 tests: ECDICT offline dictionary prebuild pipeline (selection, fixed records, blocks, index)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'apps', 'wordbook'))

import prebuild  # noqa: E402

FIX = os.path.join(ROOT, 'tests', 'fixtures', 'ecdict_mini.csv')
REAL = os.path.abspath(os.path.join(ROOT, '..', 'data-src', 'ecdict.csv'))


def test_select_entries():
    entries = prebuild.select_entries(FIX)
    words = [e['word'] for e in entries]
    assert words == ['apple', 'buzz', 'freqword', 'longword', 'tagword'], words
    by = {e['word']: e for e in entries}
    assert by['buzz']['translation'] == 'n. 嗡嗡声 / v. 发出嗡嗡声', by['buzz']['translation']
    assert by['apple']['phonetic'] == "'æpl"
    for e in entries:
        assert '\t' not in e['translation'] and '\n' not in e['translation']


def test_make_record_length_and_truncation():
    entries = prebuild.select_entries(FIX)
    by = {e['word']: e for e in entries}
    for e in entries:
        rec = prebuild.make_record(e)
        raw = rec.encode('utf-8')
        assert len(raw) == 160, (e['word'], len(raw))
        assert '\n' not in rec and '\r' not in rec
        assert rec.startswith(e['word'] + '\t'), rec[:30]
        rec.encode('utf-8').decode('utf-8')  # valid UTF-8
    long_rec = prebuild.make_record(by['longword'])
    assert '…' in long_rec, 'long translation should be truncated with an ellipsis'
    assert len(long_rec.encode('utf-8')) == 160
    assert long_rec.endswith(' ')


def test_build_blocks_sizes_and_limit():
    entries = [{'word': 'w%05d' % i, 'phonetic': 'p', 'translation': 't'} for i in range(500)]
    blocks = prebuild.build_blocks(entries)
    assert [len(b) for b in blocks] == [240, 240, 20]
    too_many = [{'word': 'w%05d' % i, 'phonetic': 'p', 'translation': 't'}
                for i in range(prebuild.MAX_BLOCKS * prebuild.BLOCK_RECORDS + 1)]
    try:
        prebuild.build_blocks(too_many)
    except ValueError:
        pass
    else:
        raise AssertionError('build_blocks should refuse more than MAX_BLOCKS blocks')


def test_write_outputs(tmpdir):
    bdir = os.path.join(str(tmpdir), 'build')
    os.makedirs(os.path.join(bdir, 'src'))
    prebuild.write_outputs(bdir, FIX)
    data = os.path.join(bdir, 'data')
    files = sorted(f for f in os.listdir(data) if f.startswith('dict-'))
    assert files == ['dict-001.txt'], files
    lines = open(os.path.join(data, files[0]), 'rb').read().split(b'\n')
    assert lines[-1] == b''
    lines = lines[:-1]
    assert len(lines) == 5
    assert all(len(l) == 160 for l in lines)
    idx = open(os.path.join(bdir, 'src', 'dict_index.lua'), encoding='utf-8').read()
    assert "file = 'dict-001.txt'" in idx, idx
    assert "first = 'apple'" in idx and "last = 'tagword'" in idx, idx


def test_real_ecdict():
    if not os.path.isfile(REAL):
        print('skip real ecdict (not found):', REAL)
        return
    entries = prebuild.select_entries(REAL)
    assert len(entries) == 29529, len(entries)
    blocks = prebuild.build_blocks(entries)
    assert len(blocks) <= prebuild.MAX_BLOCKS, len(blocks)
    assert len(blocks) == 124, len(blocks)
    assert sum(len(b) for b in blocks) == 29529


def main():
    import tempfile
    test_select_entries()
    test_make_record_length_and_truncation()
    test_build_blocks_sizes_and_limit()
    with tempfile.TemporaryDirectory() as td:
        test_write_outputs(td)
    test_real_ecdict()
    print('ok prebuild')


if __name__ == '__main__':
    main()
