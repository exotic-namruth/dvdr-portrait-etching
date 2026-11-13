# DVD-R portrait etching: field notes, calibration and tools

Notes and tools from etching greyscale portraits into the **data side** of DVD-R discs with an
ordinary burner, building on [disc-probe](https://github.com/Ashley-QwQ/disc-probe) and
[DiscImageStudio](https://github.com/JiaFeiMiao-K-Cat/DiscImageStudio). This repo adds:

1. **A drive quirk that twists every picture by about 100°** on the HL-DT-ST GUE0N, and the one-line fix.
2. **A calibrated spiral for Verbatim DVD-R `MCC 02RG20`**, checked against a 1200 DPI flatbed scan.
3. **Linux support for disc-probe** (SCSI `SG_IO` transport), so `geo` / `timing` run on `/dev/sr0`.
4. **A portrait recipe** that came out visibly deeper and sharper than our first attempt, plus tools to
   score a design before burning and to render an ISO back from its raw bytes.

No photos of people are included. Run the tools on your own picture.

---

## Hardware

| | |
|---|---|
| Drive | HL-DT-ST DVDRAM **GUE0N**, firmware T.02 (9 mm slim SATA, manual tray) on Linux |
| Media | Verbatim DVD-R, MID **`MCC 02RG20`**, 2,297,888 free blocks, 4x / 8x |
| Image | 2,295,104 sectors (4,700,372,992 bytes), textures `A5` (dark) / `92` (light) |
| Burn | `growisofs -dvd-compat -speed=4 -Z /dev/sr0=disc.iso` (about 16.5 min, DAO) |

## Finding 1: the GUE0N reports read completion one ECC block late (+16 sectors)

Our first three discs all came out **twisted about +104° clockwise** across 25–56 mm, even with the
drive held at a steady CAV speed (16.750 ms per turn, 3582 rpm, jitter 52 µs).

- Locking the speed did not help. Three independent `geo` runs all fitted `u ≈ 179983.3–179983.5`.
- Literal-byte matching of the recorded sectors of disc #3 against its 600 and 1200 DPI scans gave the
  true spiral **`u = 179980.30192`, `v = 5.53741687`**, with a residual of 0.28° RMS over 25.5–55.5 mm
  and no polynomial term needed.
- Cause: on this drive, `READ(10)` completion lags **+1 ECC block (16 sectors)** behind the model
  `n_end = (lba // 16 + 1) * 16 * SECTOR_BITS`. Rung 1 of `geo` hides this in `c_deg`, so the fit
  pushes `u` up by about 3.03 instead, and that turns into a ~100° spiral twist.

**Fix:** correct a raw GUE0N `geo` fit with

```
u_true = sqrt(u_raw**2 - v * 16 * 38688 / pi)        # 38688 = channel bits per sector
```

Applied to all three raw runs, this lands within 0.9°–2.4° of the scan-derived spiral (25–56 mm).
Disc #4, burned with the corrected geometry, came out **upright with no visible twist**.

> Lesson: an FFT phase-correlation sign error once pointed us to `u = 179986.49`, which would have
> **doubled** the twist. Always check a geometry by forward-projecting the literal recorded bytes
> onto the scan (as `tools/iso_twin.py` does for an ISO) before burning.

Files: `geometry/mcc02rg20_gue0n_corrected.json` (use with `--geo`) and `geometry/raw-geo-runs/` (the three uncorrected runs).
Your drive may have a different offset. Check yours with a scan before trusting a raw `geo` result.

## Finding 2: why a portrait looks pale, and a recipe that looks deeper

Disc #4's design was **92% dithered grey**: CLAHE plus a lifted gamma, bright specks forced into the
shadows, and full Floyd–Steinberg dithering on 0.04 mm cells, giving about 10 A5/92 switches per mm
everywhere. With nothing solid anywhere, the picture looked pale and soft. Making it bolder by
posterising fixed the depth but flattened the face into one white patch.

What worked (disc #5, reported as clearly more visible than disc #4):

| step | why |
|---|---|
| Grey mix 0.55 R + 0.35 G + 0.10 B ("red filter") | skin glows, while hair, eyes and lips stay dark |
| Clarity (unsharp, σ 12 px, 0.55) plus fine unsharp (σ 1 px, 1.1) | depth plus edge snap |
| Levels: hair → solid `A5`, highlights → solid `92`, gamma 1.25, soft highlight knee | large solid areas give depth, and the knee avoids blotchy highlights |
| Error diffusion on a polar grid, 0.03 mm radial × 0.08 mm along-track | the idea was longer coherent runs of `92` = brighter glow. **The strip test below did not confirm this**: plain 0.02 mm Floyd–Steinberg was as bright or brighter. The tone curve above is what made the difference. |
| Frame the face clear of the rim and the 24 mm hole | eyes at r ≈ 55 mm, chin at r ≈ 27 mm |

Design metrics from `tools/design_metrics.py`:

| design | solid dark | mixed grey | switches/mm | edge score |
|---|---|---|---|---|
| Disc #4 (pale) | 0% | 92% | 10.2 | 0.032 |
| Disc #5 (this recipe) | 44% | 54% | 5.0 | 0.063 |

This follows the tone pipeline that disc-probe used for its Qingming scroll disc (solid ink and
silk, full error diffusion), adapted for faces.

### Strip test: does a longer along-track dither cell glow brighter? (No clear effect)

`tools/strip_test.py` makes a disc where each variant is a **ring** (so every glowing wedge shows all
of them at once): plain 0.02 mm Floyd–Steinberg (`FS20`), polar error diffusion with 0.02 / 0.05 /
0.08 / 0.15 mm along-track cells (`P20`…`P150`, 0.02 mm radial), and solid `92` / `A5` references.
There are two groups with the order shuffled, and grey levels of 25 / 50 / 75 % stepping every 15°.
`tools/strip_measure.py` fits a photo to the ring layout and ranks the variants along each glowing
radial line (1 = brightest of five). GUE0N, MCC 02RG20, 4x, three handheld phone photos:

| mean rank | FS20 | P20 | P50 | P80 | P150 |
|---|---|---|---|---|---|
| inner 25–40 mm (3 photos) | 3.88 / 2.74 / **2.50** | 3.08 / 3.50 / 2.80 | 3.25 / 2.95 / 2.80 | **2.03** / **2.68** / 2.75 | 2.76 / 3.13 / 4.15 |
| outer 42–57 mm (3 photos) | **2.29** / **2.00** / **1.33** | 4.22 / 4.00 / 4.44 | 2.82 / 2.72 / 3.44 | 2.75 / 2.62 / 2.22 | 2.91 / 3.66 / 3.56 |

Longer cells did not win. Plain 0.02 mm dithering was best in every outer-group measurement. The
outer `P20` ring sits at the disc edge (55–57 mm), which probably explains its last place. These are
phone JPEGs with automatic processing, so only the ranks are meaningful, not the absolute values.
**Takeaway: use plain fine dithering (more detail) and put the effort into the tone curve.**

## Linux support for disc-probe

**Use current disc-probe `main`.** It has its own Linux `SG_IO` backend (`discprobe/sg.py`, PR #30),
which we tested on the GUE0N (`sg_selftest`, `list`, `info` and a full `geo` run all work with
`--drive /dev/sr0`; run in `geometry/raw-geo-runs/geo-sr0-20261112-203750-upstream-main-c25dfac/`).
That run still measured the ~103° raw twist, confirming the +16-sector lag is the drive itself.

`linux-support/` keeps our earlier ctypes transport and patch (against commit `85edf8e`) for reference only.
You need read/write access to `/dev/sr0` (the `cdrom` group, or root).

Note: current `geo` only measures sectors of random data, so re-measure on a disc burned with
random data (e.g. `python -m discprobe random`), not on a picture disc.

## Workflow

```bash
# 1. framing and tone check (fast)
python tools/build_portrait.py photo.jpg --preview preview.png
#    tune --scale / --x0-col / --top-y (placement) and --black / --white (tone)

# 2. design (a few seconds)
python tools/build_portrait.py photo.jpg -o design.npy
python tools/design_metrics.py design.npy --render eye_view.png

# 3. ISO with the calibrated spiral (inside a disc-probe checkout)
python -m discprobe image --geo ../dvdr-portrait-etching/geometry/mcc02rg20_gue0n_corrected.json \
  --design-npy design.npy --dark A5 --light 92 --r-max 57.6 --output disc.iso

# 4. independent check: render the ISO back from its raw bytes
python ../dvdr-portrait-etching/tools/iso_twin.py disc.iso \
  ../dvdr-portrait-etching/geometry/mcc02rg20_gue0n_corrected.json twin.png

# 5. burn
growisofs -dvd-compat -speed=4 -Z /dev/sr0=disc.iso
```

Requirements: Python 3.8+, `numpy`, `opencv-python`, and disc-probe for steps 3–4.

## Open questions

- 4x vs 8x on `MCC 02RG20`: is the A5/92 difference stronger at 8x write power? (not tested)
- Repeat the strip test with RAW / fixed-exposure photos or a scan to get real brightness numbers, not just ranks.
- Do other GUE0N firmware versions, or other slim LG drives, have the same +16-sector lag?

Reports and measurements are welcome. Please open an issue.

## Credits and licence

Built on disc-probe (Ashley-QwQ) and DiscImageStudio (JiaFeiMiao-K-Cat), both GPL-3.0.
`linux_sg.py` and the patch modify disc-probe, so this repository is also **GPL-3.0** (see `LICENSE`).
Developed with help from AI coding assistants.
