"""Task 1 smoke test: the project builds (no-pack) and renders in the PC harness."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness_ext import ROOT, build_app, make_harness


def main():
    r = build_app('apps/wordbook')
    out = (r.stdout or '') + (r.stderr or '')
    assert r.returncode == 0, 'build failed:\n' + out
    assert 'Lua 5.5 compile index.lua: ok' in out, out
    h = make_harness('apps/wordbook')
    png = os.path.join(ROOT, 'tests', 'out', 'smoke.png')
    n = h.render_png(png)
    assert n < 1000, 'too many draw commands: %d' % n
    from PIL import Image
    im = Image.open(png)
    assert im.size == (480, 800), im.size
    assert os.path.isfile(png)
    # back key on the placeholder page returns false (lets the host close the app)
    ret = h.L.eval('on_input(ctx, { type = "key", key = "back", phase = "down" })')
    assert ret is False or ret == False, 'back on search page should return false, got %r' % (ret,)
    print('ok smoke: %d draw commands, screenshot at %s' % (n, png))


if __name__ == '__main__':
    main()
