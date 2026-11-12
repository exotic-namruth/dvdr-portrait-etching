"""Render an ISO back into a picture from its literal recorded bytes (no design used).

Every STEP-th sector is descrambled with dvd.recorded(); each 16-byte group is placed at its
physical (r, theta) from the calibrated spiral and painted light if its bytes are 0x92, dark if 0xA5.
usage: python iso_twin.py <iso> <geo summary.json> <out.png> [step]
disc-probe must be importable: run from inside a disc-probe checkout, or set DISC_PROBE=<path>.
"""
import json, math, os, sys
import numpy as np
import cv2

sys.path.insert(0, os.environ.get("DISC_PROBE", os.getcwd()))
from discprobe import dvd, imagedisc as im  # noqa: E402

iso, geo, out = sys.argv[1:4]
step = int(sys.argv[4]) if len(sys.argv) > 4 else 37
fit = json.load(open(geo))["fit"]
u, v, bit_mm = fit["u"], fit["v"], fit["bit_nm_assumed"] * 1e-6
total = os.path.getsize(iso) // dvd.SECTOR_BYTES
N = 1200
acc = np.zeros((N, N), np.float32); cnt = np.zeros((N, N), np.float32)
unknown = 0
with open(iso, "rb") as f:
    for lba in range(32, total, step):
        f.seek(lba * dvd.SECTOR_BYTES)
        rec = dvd.recorded(np.frombuffer(f.read(dvd.SECTOR_BYTES), dtype=np.uint8), lba)
        g = rec.reshape(-1, im.GROUP_BYTES)
        light = (g == 0x92).all(1); dark = (g == 0xA5).all(1)
        unknown += int((~light & ~dark).sum())
        n = lba * im.SECTOR_BITS + im.GROUP_BITS
        s = np.sqrt(u * u + v * n / math.pi)
        th = -im.theta(n, u, v)
        r = bit_mm * s
        ix = ((r * np.cos(th) + 60) / 120 * N).astype(int)
        iy = ((60 - r * np.sin(th)) / 120 * N).astype(int)
        ok = (ix >= 0) & (ix < N) & (iy >= 0) & (iy < N) & (light | dark)
        np.add.at(acc, (iy[ok], ix[ok]), light[ok].astype(np.float32))
        np.add.at(cnt, (iy[ok], ix[ok]), 1)
img = np.where(cnt > 0, acc / np.maximum(cnt, 1), 0.1)
cv2.imwrite(out, (img * 255).astype(np.uint8))
print(f"{total} sectors, every {step}th rendered; groups neither A5 nor 92: {unknown}; saved {out}")
