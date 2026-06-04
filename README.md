<h1 align="center">📷 IMX477 + 160° Lens on Jetson Orin Nano (CAM1) — from scratch</h1>

<p align="center">
  <strong>Sony IMX477 12.3 MP CSI sensor with a 160-degree wide-angle fisheye lens, wired into the second CSI port (CAM1) of a Jetson Orin Nano.</strong><br>
  Plug-in → device tree → live preview → Python (OpenCV + GStreamer) → fisheye calibration → undistorted feed → Docker.
</p>

<p align="center">
  <em>Companion repo for the YouTube tutorial. Every command verified on a real Jetson Orin Nano running JetPack 6.2 (L4T R36.4).</em>
</p>

---

## Why this exists

Most IMX477 tutorials cover the **CAM0** port and skip the wide-angle lens story. This repo specifically targets:

- The **CAM1** port (sensor-id=1, /dev/video1) — different jetson-io overlay, different default video node, surprisingly few worked examples online.
- A **160° fisheye lens** — beautiful for wide coverage, but every horizontal line bends into a smile. For ANY real CV task (face recognition, ANPR, robotics, object detection) you need to **calibrate and undistort** before the image is usable.

10 minutes from plug-in to "Python sees an undistorted live feed."

---

## What you need

| Item | Notes |
|---|---|
| Jetson Orin Nano (any JetPack 6.x) | Verified on JetPack 6.2, L4T R36.4 |
| IMX477 12.3 MP CSI camera module | Arducam B0250, Waveshare 23423, Raspberry Pi HQ Camera — same sensor, same DTB overlay |
| **160° M12 fisheye lens** | M12 lens mount on the IMX477 board, screw it in |
| 15-pin 1 mm-pitch CSI ribbon | The white ribbon, usually included |
| Optional: a 9×6 checkerboard | Printed on stiff card. [Generate one here](https://markhedleyjones.com/projects/calibration-checkerboard-collection) |

---

## 1 · Plug the camera in

1. Power off the Jetson (`sudo poweroff`).
2. Open the CAM1 connector latch (the one **further from the SD card slot**, labelled `CAM1` on the silkscreen).
3. Slide the ribbon in with the **silver contacts facing the HDMI port** (toward the centre of the board).
4. Close the latch.
5. Make sure the other end of the ribbon is firmly clipped into the camera module.

> ⚠ If `/dev/video1` doesn't appear after the steps below, the #1 culprit is a half-seated ribbon. Re-open the latch and push the ribbon in another 1–2 mm.

---

## 2 · Power on and verify the kernel sees the sensor

After boot:

```bash
ls /dev/video*
```

If you only see `/dev/video0` (or nothing), the device-tree overlay for CAM1 isn't loaded yet → continue to step 3.

If you see **both** `/dev/video0` and `/dev/video1` → skip to step 4.

---

## 3 · Enable the IMX477 overlay on CAM1

The Jetson ships with no CSI camera overlay loaded by default. Pick one with `jetson-io`:

```bash
sudo /opt/nvidia/jetson-io/config-by-hardware.py -l
```

You'll see something like:

```
Header 2: Jetson 24pin CSI Connector
  Available hardware modules:
  1. Camera IMX219 Dual
  2. Camera IMX219-A
  3. Camera IMX219-A and IMX477-C
  ...
  9. Camera IMX477-C            ← THIS ONE for IMX477 on CAM1 only
```

Apply it non-interactively:

```bash
sudo /opt/nvidia/jetson-io/config-by-hardware.py -n 2="Camera IMX477-C"
sudo reboot
```

> **If you also have an IMX219 on CAM0** (e.g. you're following this *and* keeping the face-recognition project), pick **`Camera IMX219-A and IMX477-C`** instead. The rest of this tutorial works unchanged — IMX477 stays on `sensor-id=1` / `/dev/video1`.

---

## 4 · Verify after reboot

```bash
ls /dev/video*
# Expected (IMX477-C only):       /dev/video0
# Expected (IMX219-A + IMX477-C): /dev/video0  /dev/video1

sudo apt install -y v4l-utils       # once

v4l2-ctl --list-devices
```

Expected output (note the `imx477` line):

```
NVIDIA Tegra Video Input Device (platform:tegra-camrtc-ca):
        /dev/media0

vi-output, imx477 9-001a (platform:tegra-capture-vi:2):
        /dev/video0
```

> ⚠ **Critical:** with the **`Camera IMX477-C` overlay alone**, the IMX477 is your *only* camera → it gets `/dev/video0` and **`sensor-id=0`** in nvarguscamerasrc, NOT video1 / sensor-id=1 as the overlay name might suggest. The `-C` refers to the CAM**1** physical port, but the sensor-id is just an enumeration order. Most scripts in this repo default to `sensor-id=0`; for dual-camera setups, pass `SENSOR_ID=1`.

> ⚠ You may see this benign warning in `dmesg` with third-party IMX477 modules:
> ```
> imx477 9-001a: imx477_board_setup: invalid sensor model id: 44
> ```
> Genuine Sony IMX477 returns model ID `0x0477`. Clone modules (Arducam, Waveshare, generic) return `0x44` or similar variants. The kernel driver carries on anyway, the sensor binds, capture works fine. Ignore it.

And the GStreamer health-check:

```bash
gst-launch-1.0 nvarguscamerasrc sensor-id=0 num-buffers=10 \
    ! "video/x-raw(memory:NVMM), width=1920, height=1080" \
    ! fakesink
```

Expected: `GST_ARGUS: Done Success`. If you see *"Invalid camera device specified 0 specified, …"*, the overlay didn't apply — re-do step 3 and reboot.

---

## 5 · Capture a single full-resolution still

```bash
bash scripts/capture-still.sh                       # → /tmp/imx477.jpg @ 3840×2160
bash scripts/capture-still.sh /tmp/my.jpg 1920 1080 # custom resolution
SENSOR_ID=1 bash scripts/capture-still.sh           # dual-camera setup
```

Or the raw command:

```bash
gst-launch-1.0 -e nvarguscamerasrc sensor-id=0 num-buffers=1 \
    ! 'video/x-raw(memory:NVMM), width=3840, height=2160, framerate=30/1' \
    ! nvjpegenc \
    ! filesink location=/tmp/imx477.jpg
```

**Pull it back and look:**

```bash
scp jetson@<ip>:/tmp/imx477.jpg .   # from your laptop
```

You'll see classic fisheye distortion — straight lines curve, the centre bulges. That's expected at 160°; we fix it in step 9–10.

---

## 6 · Live preview

For a window on the Jetson's HDMI display:

```bash
bash scripts/live-preview.sh                  # default 1920x1080 @ 30fps
bash scripts/live-preview.sh 1280 720 60      # custom resolution + fps
FLIP=2 bash scripts/live-preview.sh           # 180° rotated (flip-method=2)
```

Press `Ctrl-C` to stop.

---

## 7 · Pipeline tweaks (the bits viewers always ask about)

The IMX477 has these discrete sensor modes — pick one in the `video/x-raw(memory:NVMM), width=…, height=…, framerate=…` cap. **The exact modes vary by module manufacturer.** Run `v4l2-ctl --device=/dev/video0 --list-formats-ext` to see what *your* module advertises.

For the common third-party IMX477 modules (Arducam, Waveshare, generic clones):

| Mode | Resolution | Max FPS | Notes |
|---|---|---|---|
| 0 | **3840 × 2160** | 30 | 4K UHD — full sensor area for most modules |
| 1 | 1920 × 1080 | 60 | 1080p high-FPS — good general use |

Genuine Raspberry Pi HQ Camera variants instead expose `4032 × 3040 @ 30 fps` (12.3 MP) and `1920 × 1080 @ 30 fps`. Pick from your module's actual mode list.

Other knobs you can add to `nvarguscamerasrc`:

```
flip-method=2                          # 0=none 2=180° 4=horizontal 6=vertical
exposuretimerange="13000 683709000"    # min..max in ns — manual exposure
gainrange="1.0 16.0"                   # min..max — manual gain
wbmode=1                               # 0=off 1=auto 2=incandescent 3=fluorescent ...
ispdigitalgainrange="1 8"              # ISP digital gain
```

Full reference: NVIDIA's [`nvarguscamerasrc` docs](https://docs.nvidia.com/jetson/archives/r36.4/DeveloperGuide/SD/Multimedia/MultimediaWithJetson.html).

---

## 8 · Use it from Python (OpenCV + GStreamer)

The same pattern any AI project uses — `cv2.VideoCapture` with a GStreamer pipeline string:

```bash
python3 scripts/test-pipeline.py            # grab 30 frames, save last, report FPS
python3 scripts/test-pipeline.py 100 1920 1080 30
python3 scripts/test-pipeline.py --info     # dump cv2 build info
```

The script will refuse to run if your `cv2` lacks GStreamer support. **Critical:** on Jetson use the **system Python's OpenCV** (the NVIDIA build with GStreamer baked in), NOT pip's `opencv-python`. If you're inside a venv, symlink it:

```bash
SITE="$(./venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
pip uninstall -y opencv-python opencv-contrib-python    # if present
ln -sfn /usr/lib/python3.10/dist-packages/cv2 "$SITE/cv2"
./venv/bin/python -c "import cv2; print(cv2.__version__, 'GStreamer:', 'YES' in cv2.getBuildInformation())"
```

---

## 9 · Why a 160° lens needs calibration

A 160° lens captures a beautiful chunk of the world but every horizontal line **bows** into a smile. Look at this comparison (from the same sensor, before & after):

```
   raw 160° fisheye          undistorted (pinhole-projected)
  ┌────────────────┐         ┌────────────────┐
  │  ╱         ╲   │         │                │
  │ │  bookshelf  ▷│         │  ─────────────  │
  │  ╲         ╱   │         │                │
  └────────────────┘         └────────────────┘
```

OpenCV models this with five numbers per lens: the camera matrix `K` (focal length + principal point) and the distortion coefficients `D = (k1, k2, k3, k4)`. To compute them, you photograph a known pattern (a checkerboard) from many angles and let `cv2.fisheye.calibrate` solve for the constants.

**You only have to do this once per lens.** The result lives in `cam1_calib.json` and gets reused by every AI project that wants undistorted frames.

---

## 10 · Calibrate the lens — `scripts/calibrate-cam1.py`

### 10a. Prep

1. Print a **9×6 inner-corner checkerboard** ([free PDF](https://markhedleyjones.com/projects/calibration-checkerboard-collection)) on stiff card or foam board. The pattern must stay flat — bowing wrecks calibration.
2. Light it well. No glare on the board.

### 10b. Run

```bash
python3 scripts/calibrate-cam1.py
```

A live window opens showing the camera feed with detected corners highlighted in green. Move the board around to:

- centre of frame, then **all four corners**, then **all four edges**
- **near** (board fills ~70 % of frame) and **far** (board fills ~20 %)
- **tilted** left/right/up/down
- aim for **~20 well-spread frames** — quality > quantity

Keys during capture:
- `c` force-capture current frame
- `r` reset all captures
- `q` abort

When you've covered the field of view, the script runs `cv2.fisheye.calibrate` and reports the **RMS reprojection error**. Target: **< 1.0 px**. > 2.0 px means recapture (board wasn't flat, frames weren't varied enough, or detection was noisy).

Output: `cam1_calib.json` next to the script. Looks like:

```json
{
  "K": [[fx, 0, cx], [0, fy, cy], [0, 0, 1]],
  "D": [[k1], [k2], [k3], [k4]],
  "image_size": [1280, 720],
  "rms_error": 0.42
}
```

A reference / example file is at [`samples/cam1_calib.example.json`](samples/cam1_calib.example.json).

---

## 11 · Live undistortion preview — `scripts/undistort-cam1.py`

```bash
python3 scripts/undistort-cam1.py
```

Two windows open side by side:

- **CAM1 raw (fisheye)** — native bent view
- **CAM1 undistorted** — pinhole-projected, straight lines straight

Controls:
- `b` toggle balance between `0.0` (tight crop, **best for face recognition** — no black wedges) and `1.0` (preserve the full 160° FoV — keeps the wedges)
- `s` save a snapshot pair to `/tmp/`
- `q` quit

If `cam1_calib.json` is missing, the script falls back to **estimated intrinsics** so the pipeline still runs — useful for verifying everything BEFORE you sit down to calibrate.

This is the file you import into any downstream project. Pseudo-code:

```python
import cv2, json, numpy as np
calib = json.load(open("cam1_calib.json"))
K = np.array(calib["K"]); D = np.array(calib["D"])
new_K = cv2.fisheye.estimateNewCameraMatrixForUndistortRectify(
    K, D, (W, H), np.eye(3), balance=0.0)
map1, map2 = cv2.fisheye.initUndistortRectifyMap(K, D, np.eye(3), new_K, (W, H), cv2.CV_16SC2)
# then in your loop:
undistorted = cv2.remap(raw_frame, map1, map2, cv2.INTER_LINEAR)
```

---

## 12 · Use in Docker

If your AI app runs in a container, expose CAM1 in your `docker-compose.yml`. A ready-made reference snippet is at [`docker/docker-compose.yml`](docker/docker-compose.yml). The essentials:

```yaml
services:
  my-app:
    runtime: nvidia
    network_mode: host
    devices:
      - /dev/video1:/dev/video1                 # CAM1
    volumes:
      - /tmp/argus_socket:/tmp/argus_socket     # talk to host's nvargus daemon
    privileged: true
```

`nvarguscamerasrc sensor-id=1` inside the container works the same as on the host.

---

## 13 · Self-check script

Don't trust the README — run [`scripts/verify-imx477.sh`](scripts/verify-imx477.sh) and it exercises every step automatically:

```bash
bash scripts/verify-imx477.sh
```

Expected output (after a working install):

```
Sparklers · IMX477 on CAM1 self-check
────────────────────────────────────────
  ✓ jetson-io overlay names IMX477
  ✓ /dev/video1 exists
  ✓ v4l2-ctl installed
  ✓ v4l2-ctl --list-devices names IMX477
  ✓ nvarguscamerasrc captured 1 buffer from sensor-id=1
  ✓ Python cv2 has GStreamer support (CSI pipeline works)
  ✓ 4 sensor mode(s) advertised by /dev/video1
  ✓ fisheye calibration file present (lens distortion is correctable)
────────────────────────────────────────
  8 / 8 PASS  —  IMX477 is ready for AI projects.
```

---

## 14 · Troubleshooting

| Symptom | Fix |
|---|---|
| `/dev/video1` missing after reboot | (1) Re-do step 3 + reboot. (2) **Re-seat the ribbon at both ends** — partial contacts are the #1 cause. (3) `sudo dmesg -T \| grep -i imx` for kernel hints. |
| `nvarguscamerasrc: Invalid camera device specified 1` | jetson-io overlay didn't apply. Verify with `sudo cat /boot/extlinux/extlinux.conf \| grep IMX477`. Re-do step 3. |
| Frame is black / very dark | Auto-exposure hasn't settled; the IMX477 needs ~1 s of light at boot. Increase exposure: `exposuretimerange="100000 683709000"`. |
| Image looks fine but Python says no GStreamer | Your venv has pip's `opencv-python` shadowing the system NVIDIA cv2. See step 8 for the symlink fix. |
| 160° lens is too wide / always shows my hands | Crop after undistortion. Or switch to a longer lens (the IMX477 board uses standard M12 mount — any 75°–120° M12 lens screws right in). |
| Calibration RMS > 2.0 px | Board wasn't flat, frames weren't varied enough, or you used `cv2.findChessboardCorners` (the script uses the more robust `findChessboardCornersSB`). Recapture with 20+ varied frames. |
| `cv2.imshow` errors with "cannot connect to X server" | You're SSH'd in without X forwarding. Use `ssh -X jetson@<ip>` *or* run on the Jetson desktop. Calibration UI specifically needs a display. |
| Sensor is upside-down | `flip-method=2` in `nvarguscamerasrc` for 180°, or `4` for horizontal, `6` for vertical. |
| Docker container can't see camera | You forgot **all three** of: `devices: - /dev/video1`, `volumes: - /tmp/argus_socket:/tmp/argus_socket`, and `privileged: true`. |

---

## 📂 Repo layout

```
.
├── README.md                       ← this file
├── scripts/
│   ├── verify-imx477.sh            ← 8-check PASS/FAIL diagnostic
│   ├── capture-still.sh            ← one-liner full-res JPG capture
│   ├── live-preview.sh             ← gst-launch live HDMI/X11 preview
│   ├── test-pipeline.py            ← Python OpenCV + GStreamer demo
│   ├── calibrate-cam1.py           ← fisheye calibration session (273 lines)
│   └── undistort-cam1.py           ← live undistortion preview
├── samples/
│   └── cam1_calib.example.json     ← example output of calibrate-cam1.py
├── docker/
│   └── docker-compose.yml          ← reference Docker passthrough config
└── .gitignore
```

---

## 📺 Companion YouTube video

*Link added after publishing.* The video walks through every step on camera with the on-screen money shots:
- Plug the ribbon in
- See `/dev/video1` appear after the reboot
- First raw fisheye still — the bent-bookshelf shot
- Calibration montage (board around the room, corners flashing green)
- The before/after split-screen comparison
- Live undistorted feed in Python

---

## 📝 License

MIT — copy, fork, modify, use in your own tutorials freely.

## 🙏 Credits

- Sony for the IMX477 sensor
- NVIDIA for the Jetson + JetPack + nvarguscamerasrc
- OpenCV for the `cv2.fisheye` module
- Mark Hedley Jones for the [public-domain checkerboard PDFs](https://markhedleyjones.com/projects/calibration-checkerboard-collection)
