"""Generate the wordbook app icon: 96x96, 1-bit, thin line art per XteinkStuff docs/icon-style.md.

Draws an open book at 4x supersampling then thresholds to pure 1-bit. Run once:
    python tools/make_icon.py apps/wordbook/app/icon.png
"""
import sys
from PIL import Image, ImageDraw

S = 4                 # supersample factor
SIZE = 96 * S
W = int(3.6 * S)      # stroke: 2.4 units of the 64 viewBox -> 3.6 px


def main(out):
    im = Image.new('L', (SIZE, SIZE), 255)
    d = ImageDraw.Draw(im)

    def poly(pts):
        p = [(x * S, y * S) for x, y in pts]
        d.line(p + [p[0]], fill=0, width=W, joint='curve')

    # open book: two page outlines meeting at the spine
    poly([(20, 28), (46, 33), (46, 72), (20, 66)])
    poly([(46, 33), (76, 28), (76, 66), (46, 72)])
    # spine
    d.line([(46 * S, 33 * S), (46 * S, 72 * S)], fill=0, width=W)
    # two short text lines on each page
    for x1, x2, y1, y2 in [(26, 40, 42, 44), (26, 40, 51, 53),
                           (52, 70, 42, 40), (52, 70, 51, 49)]:
        d.line([(x1 * S, y1 * S), (x2 * S, y2 * S)], fill=0, width=W)
    # book cover bottom edge
    d.line([(18 * S, 68 * S), (46 * S, 74 * S)], fill=0, width=W)
    d.line([(46 * S, 74 * S), (78 * S, 68 * S)], fill=0, width=W)

    small = im.resize((96, 96), Image.LANCZOS)
    bw = small.point(lambda v: 255 if v > 140 else 0, mode='1')
    bw.save(out, optimize=True)
    print('wrote', out)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'apps/wordbook/app/icon.png')
