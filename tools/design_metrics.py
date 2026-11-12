"""Score A5/92 picture designs before burning, optionally with eye-view renders.

usage: python design_metrics.py design1.npy [design2.npy ...] [--render out.png]

Columns
  light       fraction of the 24-57.6 mm band that is 92
  solidD/L    fraction whose 0.22 mm neighbourhood is (almost) all A5 / all 92
  mixed       the rest: dithered grey.  A burned design with ~90 % mixed looked pale and soft
  trans/mm    A5<->92 switches per mm (busy-ness of the dot pattern)
  edge        mean gradient of a 0.08 mm-blurred view: higher = crisper, more contrast
"""
import argparse, os
import numpy as np
import cv2

C = 0.02
yy, xx = np.mgrid[0:6000, 0:6000]
rr = np.hypot((xx - 2999.5) * C, (2999.5 - yy) * C)
band = (rr >= 24.0) & (rr <= 57.6)


def metrics(light):
    f = cv2.blur(light.astype(np.float32), (11, 11))[band]
    sd, sl = float((f <= 0.02).mean()), float((f >= 0.98).mean())
    trans = (light[:, 1:] != light[:, :-1])[band[:, 1:]].mean() / C
    e = cv2.GaussianBlur(light.astype(np.float32), (0, 0), 0.08 / C)
    gx, gy = cv2.Sobel(e, cv2.CV_32F, 1, 0), cv2.Sobel(e, cv2.CV_32F, 0, 1)
    edge = float(np.hypot(gx, gy)[(rr > 24.5) & (rr < 57)].mean())
    return float(light[band].mean()), sd, sl, 1 - sd - sl, float(trans), edge


def main():
    p = argparse.ArgumentParser()
    p.add_argument("designs", nargs="+")
    p.add_argument("--render", help="side-by-side eye-view PNG (0.06 mm blur)")
    a = p.parse_args()
    print(f"{'design':32s} light solidD solidL mixed trans/mm  edge")
    tiles = []
    for path in a.designs:
        light = ~np.load(path) & band
        m = metrics(light)
        print(f"{os.path.basename(path)[:32]:32s} {m[0]:.2f}  {m[1]:.2f}   {m[2]:.2f}   {m[3]:.2f}  {m[4]:6.2f}  {m[5]:.4f}")
        if a.render:
            v = cv2.GaussianBlur(light.astype(np.float32), (0, 0), 0.06 / C)
            v[~band] = 0.08
            tiles.append(cv2.resize((v * 255).astype(np.uint8), (640, 640), interpolation=cv2.INTER_AREA))
    if a.render:
        cv2.imwrite(a.render, np.hstack(tiles))
        print("saved", a.render)


if __name__ == "__main__":
    main()
