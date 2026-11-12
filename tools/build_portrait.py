"""Turn a photo into a deep, sharp A5/92 design for disc-probe's `image --design-npy`.

Recipe (see README "Portrait recipe"):
  1. red-filter grey mix (skin glows, hair/eyes/lips stay dark) + light bilateral denoise
  2. clarity (large-radius unsharp) for depth + fine unsharp for edge snap
  3. levels: --black -> pure A5, --white -> pure 92, gamma, soft highlight knee
  4. serpentine Floyd-Steinberg on a POLAR grid: 0.03 mm radial x 0.08 mm along-track, so every
     light cell is a ~38-byte coherent run of 92 (bright diffraction) while radial detail stays fine
  5. placement in mm on the disc: --scale (mm per photo pixel), --x0-col (photo column at disc x=0),
     --top-y (disc y of the photo's top row).  Use --preview first to check framing.

Output: 6000x6000 bool .npy (True = dark A5), 0.02 mm cells, data-side view - the format of
`python -m discprobe image --design-npy`.

Examples
  python build_portrait.py photo.jpg --preview preview.png --black 0.09 --white 0.71
  python build_portrait.py photo.jpg -o design.npy --scale 0.202 --x0-col 555 --top-y 58.6
"""
import argparse, math, time
import numpy as np
import cv2

SIZE, CELL = 6000, 0.02           # design canvas: 120 mm square, 20 um cells (disc-probe imagedisc.py)
HALF = SIZE * CELL / 2.0


def tone_map(path, a):
    bgr = cv2.imread(path)
    if bgr is None:
        raise SystemExit(f"cannot read {path}")
    bgr = bgr.astype(np.float32) / 255.0
    bgr = cv2.bilateralFilter(bgr, d=5, sigmaColor=0.05, sigmaSpace=2.0)
    g = 0.10 * bgr[..., 0] + 0.35 * bgr[..., 1] + 0.55 * bgr[..., 2]
    g = g + a.clarity * (g - cv2.GaussianBlur(g, (0, 0), a.clarity_sigma))
    t = np.clip((g - a.black) / (a.white - a.black), 0, 1) ** a.gamma
    up = cv2.resize(t, None, fx=4, fy=4, interpolation=cv2.INTER_LANCZOS4)
    up = up + a.sharp * (up - cv2.GaussianBlur(up, (0, 0), 4 * a.sharp_sigma))
    hi = up > a.knee
    up[hi] = a.knee + (1 - a.knee) * np.tanh((up[hi] - a.knee) / (1 - a.knee))
    up = np.clip(up, 0, 1)
    up[up < a.snap] = 0.0
    up[up > 1 - a.snap] = 1.0
    return up  # 4x photo resolution, 1.0 = light (92)


def disc_to_src(x_mm, y_mm, a):
    col = a.x0_col + x_mm / a.scale
    row = (a.top_y - y_mm) / a.scale
    return (col * 4 + 1.5).astype(np.float32), (row * 4 + 1.5).astype(np.float32)


def dither_polar(tone_rt):
    """Serpentine Floyd-Steinberg; rows = rings (inner->outer), columns = along-track."""
    h, w = tone_rt.shape
    buf = [list(map(float, row)) for row in tone_rt]
    out = np.zeros((h, w), dtype=bool)
    for y in range(h):
        row = buf[y]
        nxt = buf[y + 1] if y + 1 < h else None
        rev = y & 1
        d = -1 if rev else 1
        lit = []
        for x in (range(w - 1, -1, -1) if rev else range(w)):
            old = row[x]
            new = 1.0 if old >= 0.5 else 0.0
            if new:
                lit.append(x)
            e = old - new
            if e == 0.0:
                continue
            xn = x + d
            if 0 <= xn < w:
                row[xn] += e * 0.4375
            if nxt is not None:
                nxt[x] += e * 0.3125
                if 0 <= x - d < w:
                    nxt[x - d] += e * 0.1875
                if 0 <= xn < w:
                    nxt[xn] += e * 0.0625
        if lit:
            out[y, np.array(lit)] = True
    return out


def build(a):
    tone = tone_map(a.photo, a)
    if a.preview:
        n = 900
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        s = 120.0 / n
        xm, ym = (xx + .5) * s - 60, 60 - (yy + .5) * s
        sx, sy = disc_to_src(xm, ym, a)
        im = cv2.remap(tone, sx, sy, cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
        rr = np.hypot(xm, ym)
        im[(rr < 24) | (rr > a.r_max)] = 0.15
        cv2.imwrite(a.preview, (im * 255).astype(np.uint8))
        print("tone/placement preview:", a.preview)
        if not a.output:
            return
    t0 = time.time()
    r_in, r_out = 23.6, a.r_max + 0.2
    nr = int(math.ceil((r_out - r_in) / a.dr))
    nt = int(round(2 * math.pi * 40.0 / a.dt))  # along-track pitch a.dt at r = 40 mm
    r = r_in + (np.arange(nr) + 0.5) * a.dr
    th = a.seam_deg * math.pi / 180 + (np.arange(nt) + 0.5) * 2 * math.pi / nt
    R, TH = np.meshgrid(r, th, indexing="ij")
    sx, sy = disc_to_src(R * np.cos(TH), R * np.sin(TH), a)
    tone_rt = cv2.remap(tone, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    light_rt = dither_polar(tone_rt)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
    xm = (xx + 0.5) * CELL - HALF
    ym = HALF - (yy + 0.5) * CELL
    rr = np.hypot(xm, ym)
    tt = np.mod(np.arctan2(ym, xm) - a.seam_deg * math.pi / 180, 2 * math.pi)
    ir = np.clip(((rr - r_in) / a.dr).astype(np.int64), 0, nr - 1)
    it = np.clip((tt / (2 * math.pi) * nt).astype(np.int64), 0, nt - 1)
    light = light_rt[ir, it]
    light[(rr < r_in) | (rr > r_out)] = False
    np.save(a.output, ~light)
    print(f"saved {a.output} (True = A5 dark) in {time.time() - t0:.0f} s")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("photo")
    p.add_argument("-o", "--output", help="design .npy to write")
    p.add_argument("--preview", help="write a continuous-tone placement preview PNG")
    g = p.add_argument_group("placement (mm on the disc, data-side view)")
    g.add_argument("--scale", type=float, default=0.202, help="mm per photo pixel")
    g.add_argument("--x0-col", type=float, default=555.0, help="photo column that lands on disc x = 0")
    g.add_argument("--top-y", type=float, default=58.6, help="disc y (mm) of the photo's top row")
    g.add_argument("--r-max", type=float, default=57.6, help="outer radius of the drawing")
    t = p.add_argument_group("tone")
    t.add_argument("--black", type=float, default=0.09, help="grey level that becomes solid A5")
    t.add_argument("--white", type=float, default=0.71, help="grey level that becomes solid 92")
    t.add_argument("--gamma", type=float, default=1.25)
    t.add_argument("--clarity", type=float, default=0.55)
    t.add_argument("--clarity-sigma", type=float, default=12.0, help="photo px")
    t.add_argument("--sharp", type=float, default=1.1)
    t.add_argument("--sharp-sigma", type=float, default=1.0, help="photo px")
    t.add_argument("--knee", type=float, default=0.78, help="highlight roll-off start")
    t.add_argument("--snap", type=float, default=0.035, help="tones this close to 0/1 become solid")
    d = p.add_argument_group("dither")
    d.add_argument("--dr", type=float, default=0.03, help="radial cell (mm)")
    d.add_argument("--dt", type=float, default=0.08, help="along-track cell at r = 40 mm (mm)")
    d.add_argument("--seam-deg", type=float, default=180.0,
                   help="angle of the dither wrap seam; put it where the picture is solid")
    a = p.parse_args()
    if not (a.output or a.preview):
        p.error("give -o design.npy and/or --preview preview.png")
    build(a)


if __name__ == "__main__":
    main()
