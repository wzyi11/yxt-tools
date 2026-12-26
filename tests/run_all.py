"""Run every tests/test_*.py script in order and report a summary."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, 'tests')


def main():
    names = sorted(f for f in os.listdir(TESTS) if f.startswith('test_') and f.endswith('.py'))
    failed = []
    for name in names:
        r = subprocess.run([sys.executable, os.path.join(TESTS, name)], cwd=ROOT,
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        out = ((r.stdout or '') + (r.stderr or '')).strip().splitlines()
        tail = out[-1] if out else ''
        if r.returncode == 0:
            print('PASS %-20s %s' % (name, tail))
        else:
            print('FAIL %-20s %s' % (name, tail))
            failed.append((name, '\n'.join(out[-25:])))
    print('\n%d/%d passed' % (len(names) - len(failed), len(names)))
    for name, log in failed:
        print('\n===== %s =====\n%s' % (name, log))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
