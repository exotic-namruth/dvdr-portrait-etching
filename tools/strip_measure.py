"""Measure ring brightness on a photo of the strip_test disc.

Along any radial line the grey level is the same for every ring (tone depends only on angle),
so comparing rings on one line compares dither variants at equal tone, radius group and lighting.
The photo->disc mapping (centre, x/y scale for mild perspective, mm offset) is fitted by matching
each radial profile to the ring layout (dark separators, solid 92 / A5 references).

usage: python strip_measure.py photo.jpg layout.json cx cy r_edge_px [out.png]
  cx, cy: hole centre in photo pixels (rough); r_edge_px: rough disc-edge radius in pixels
Prints, per glowing radial line, each ring's brightness normalised as (ring - A5) / (92 - A5)
within its group, then the median per variant.
"""
import json, math, sys
import numpy as np
import cv2

photo, layout_p = sys.argv[1:3]
cx0, cy0, re0 = map(float, sys.argv[3:6])
out_png = sys.argv[6] if len(sys.argv) > 6 else None
img = cv2.imread(photo).astype(np.float32)
lum = img.max(axis=2)  # diffraction colour varies; brightest channel tracks glow strength
lum = cv2.GaussianBlur(lum, (0, 0), 1.0)
rings = json.load(open(layout_p))["rings"]

r_mm = np.arange(24.0, 58.0, 0.05)
template = np.full(r_mm.shape, -1.0)
for b in rings:
    m = (r_mm >= b["r1_mm"]) & (r_mm < b["r2_mm"])
    template[m] = {"S92": 1.0, "SA5": -1.0}.get(b["name"], 0.3)
template -= template.mean()


def profile(cx, cy, sx, sy, ang):
    x = cx + np.cos(ang) * r_mm * sx
    y = cy - np.sin(ang) * r_mm * sy
    return cv2.remap(lum, x.astype(np.float32)[None], y.astype(np.float32)[None], cv2.INTER_LINEAR)[0]


angles = np.radians(np.arange(0, 360, 2.0))
# coarse fit of centre and scale on all angles (correlation with the layout template)
best = None
s0 = re0 / 60.0
for dcx in np.arange(-12, 13, 3):
    for dcy in np.arange(-12, 13, 3):
        for fx in np.linspace(0.94, 1.06, 9):
            for fy in np.linspace(0.94, 1.06, 9):
                sc = 0.0
                for a in angles[::6]:
                    p = profile(cx0 + dcx, cy0 + dcy, s0 * fx, s0 * fy, a)
                    if p.std() < 4:
                        continue
                    sc += np.corrcoef(p, template)[0, 1]
                if best is None or sc > best[0]:
                    best = (sc, cx0 + dcx, cy0 + dcy, s0 * fx, s0 * fy)
_, cx, cy, sx, sy = best
print(f"fit: centre ({cx:.0f},{cy:.0f}) px, scale {sx:.3f} x {sy:.3f} px/mm, score {best[0]:.2f}")

res = []
for a in angles:
    p = profile(cx, cy, sx, sy, a)
    if np.corrcoef(p, template)[0, 1] < 0.35:   # line not glowing / glare / not aligned
        continue
    vals = {}
    for i, b in enumerate(rings):
        w = b["r2_mm"] - b["r1_mm"]
        m = (r_mm >= b["r1_mm"] + 0.3 * w) & (r_mm < b["r2_mm"] - 0.3 * w)
        vals[(i // 7, b["name"])] = float(np.median(p[m]))
    row = {}
    for g in (0, 1):
        hi, lo = vals[(g, "S92")], vals[(g, "SA5")]
        if hi - lo < 15:
            continue
        for (gg, n), v in vals.items():
            if gg == g and n not in ("S92", "SA5"):
                row[(g, n)] = (v - lo) / (hi - lo)
    if row:
        res.append((math.degrees(a), row))

print(f"{len(res)} usable radial lines")
names = ["FS20", "P20", "P50", "P80", "P150"]
for g, gname in ((0, "inner 25-40 mm"), (1, "outer 42-57 mm")):
    rows = [r for _, r in res if (g, "P20") in r]
    if not rows:
        print(gname, ": no usable lines")
        continue
    med = {n: np.median([r[(g, n)] for r in rows]) for n in names}
    # rank per line, to cancel tone differences between lines
    ranks = {n: np.mean([sorted([r[(g, m)] for m in names], reverse=True).index(r[(g, n)]) + 1
                         for r in rows]) for n in names}
    print(f"{gname} ({len(rows)} lines)   median brightness (A5=0, 92=1) / mean rank (1 = brightest)")
    for n in names:
        print(f"   {n:5s} {med[n]:6.3f}   rank {ranks[n]:.2f}")

if out_png:
    vis = img.copy()
    for b in rings:
        for rr in (b["r1_mm"], b["r2_mm"]):
            cv2.ellipse(vis, (int(cx), int(cy)), (int(rr * sx), int(rr * sy)), 0, 0, 360, (0, 255, 0), 1)
    for d, _ in res:
        a = math.radians(d)
        cv2.line(vis, (int(cx + 24 * sx * math.cos(a)), int(cy - 24 * sy * math.sin(a))),
                 (int(cx + 58 * sx * math.cos(a)), int(cy - 58 * sy * math.sin(a))), (255, 255, 0), 1)
    cv2.imwrite(out_png, vis.astype(np.uint8))
