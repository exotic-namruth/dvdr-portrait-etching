"""Along-track dither-cell test disc: which A5/92 cell length glows best?

Each variant is a RING, so whatever wedge of the disc lights up under a single lamp shows
every variant side by side.  Two groups (inner 25-40 mm, outer 42-57 mm, order shuffled)
separate the cell-length effect from the radius effect.

Variants (all 0.02 mm radial, only the along-track cell length differs):
  FS20   plain Cartesian Floyd-Steinberg on the 0.02 mm design grid (reference)
  P20    polar error diffusion, 0.02 mm along-track
  P50    polar, 0.05 mm
  P80    polar, 0.08 mm   (what Disc #5 used, at 0.03 mm radial)
  P150   polar, 0.15 mm
  S92    solid 92 (brightest reference)       SA5   solid A5 (darkest reference)

Inside each ring the grey level steps with angle every 15 deg: 25 %, 50 %, 75 % light,
so every 45 deg wedge holds all three.  Separators between rings are solid A5 (0.4 mm).
Orientation marks: a solid-92 spoke at 0 deg (3 o'clock, full span) and one at 90 deg
(12 o'clock, inner group only), 0.4 mm wide, data-side view.

usage: python strip_test.py out.npy [layout.json]
"""
import json, math, sys
import numpy as np

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
from build_portrait import dither_polar  # noqa: E402

SIZE, CELL = 6000, 0.02
HALF = SIZE * CELL / 2
GAP = 0.4
TONES = [0.25, 0.50, 0.75]
SEG_DEG = 15.0
INNER = ["S92", "FS20", "P20", "P50", "P80", "P150", "SA5"]
OUTER = ["P150", "SA5", "P80", "FS20", "S92", "P50", "P20"]


def tone_at(theta):
    seg = np.floor(np.mod(np.degrees(theta), 360.0) / SEG_DEG).astype(int)
    return np.array(TONES)[seg % len(TONES)]


def fs_cartesian(tone, mask):
    """Plain Floyd-Steinberg (raster, left to right) on the 0.02 mm grid, rows touching mask."""
    out = np.zeros(tone.shape, bool)
    rows = np.where(mask.any(1))[0]
    cols = np.where(mask.any(0))[0]
    c0, c1 = cols.min(), cols.max() + 1
    buf = {}
    nxt = None
    for y in rows:
        row = nxt if nxt is not None else [float(v) for v in np.where(mask[y, c0:c1], tone[y, c0:c1], 0.0)]
        if y + 1 < tone.shape[0]:
            nxt = [float(v) for v in np.where(mask[y + 1, c0:c1], tone[y + 1, c0:c1], 0.0)]
        else:
            nxt = None
        w = c1 - c0
        lit = []
        for x in range(w):
            old = row[x]
            if old == 0.0:
                continue
            new = 1.0 if old >= 0.5 else 0.0
            if new:
                lit.append(x)
            e = old - new
            if x + 1 < w:
                row[x + 1] += e * 0.4375
            if nxt is not None:
                if x > 0:
                    nxt[x - 1] += e * 0.1875
                nxt[x] += e * 0.3125
                if x + 1 < w:
                    nxt[x + 1] += e * 0.0625
        if lit:
            out[y, c0 + np.array(lit)] = True
    return out & mask


def polar_band(r1, r2, dt, rr, tt, mask):
    dr = 0.02
    nr = int(round((r2 - r1) / dr))
    rc = (r1 + r2) / 2
    nt = int(round(2 * math.pi * rc / dt))
    r = r1 + (np.arange(nr) + 0.5) * dr
    th = (np.arange(nt) + 0.5) * 2 * math.pi / nt
    tone_rt = np.broadcast_to(tone_at(th)[None, :], (nr, nt)).astype(np.float64)
    light_rt = dither_polar(tone_rt)
    ir = np.clip(((rr[mask] - r1) / dr).astype(int), 0, nr - 1)
    it = np.clip((tt[mask] / (2 * math.pi) * nt).astype(int), 0, nt - 1)
    return light_rt[ir, it]


def main():
    out = sys.argv[1]
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
    xm = (xx + 0.5) * CELL - HALF
    ym = HALF - (yy + 0.5) * CELL
    rr = np.hypot(xm, ym)
    tt = np.mod(np.arctan2(ym, xm), 2 * math.pi)
    light = np.zeros((SIZE, SIZE), bool)
    layout = []
    for (g0, g1, names) in ((25.0, 40.0, INNER), (42.0, 57.0, OUTER)):
        w = (g1 - g0 - GAP * (len(names) - 1)) / len(names)
        for i, name in enumerate(names):
            r1 = g0 + i * (w + GAP)
            r2 = r1 + w
            mask = (rr >= r1) & (rr < r2)
            if name == "S92":
                light[mask] = True
            elif name == "SA5":
                pass
            elif name == "FS20":
                light |= fs_cartesian(tone_at(tt), mask)
            else:
                dt = int(name[1:]) / 1000.0
                light[mask] = polar_band(r1, r2, dt, rr, tt, mask)
            layout.append(dict(name=name, r1_mm=round(r1, 3), r2_mm=round(r2, 3)))
            print(f"{name:5s} {r1:6.2f}-{r2:6.2f} mm", flush=True)
    # orientation spokes (solid 92), data-side view
    spoke0 = (np.abs(ym) < 0.2) & (xm > 0) & (rr >= 25) & (rr <= 57)
    spoke90 = (np.abs(xm) < 0.2) & (ym > 0) & (rr >= 25) & (rr <= 40)
    light |= spoke0 | spoke90
    np.save(out, ~light)
    print("saved", out)
    if len(sys.argv) > 2:
        json.dump(dict(rings=layout, tones=TONES, tone_segment_deg=SEG_DEG, gap_mm=GAP,
                       tone_order_from_0deg_ccw="25%,50%,75% repeating",
                       spokes={"0deg_full": [25, 57], "90deg_inner": [25, 40]},
                       radial_cell_mm=0.02, view="data side", dark="A5", light="92"),
                  open(sys.argv[2], "w"), indent=1)


if __name__ == "__main__":
    main()
