#!/usr/bin/env bash
# Verify the IMX477 + 160° lens on Jetson CAM1 is properly set up.
# Runs every diagnostic from the README and reports PASS / FAIL.
#
# Usage:  bash scripts/verify-imx477.sh
#
# Exits 0 on full PASS, 1 if any check failed.

set -u
pass=0; fail=0

ok()   { printf "  ✓ %s\n" "$1"; pass=$((pass+1)); }
bad()  { printf "  ✗ %s\n" "$1"; fail=$((fail+1)); }
warn() { printf "  ⚠ %s\n" "$1"; }

echo "Sparklers · IMX477 on CAM1 self-check"
echo "────────────────────────────────────────"

# [1] jetson-io overlay carries an IMX477 reference
if sudo cat /boot/extlinux/extlinux.conf 2>/dev/null | grep -qi "IMX477"; then
    ok "jetson-io overlay names IMX477"
else
    bad "no IMX477 mention in extlinux.conf — run jetson-io to enable (see README §3)"
fi

# [2] Some /dev/videoN exists (IMX477-C overlay binds to video0 when it's the
#     only camera; dual-camera overlays put it on video1)
if ls /dev/video* >/dev/null 2>&1; then
    ok "/dev/video* present: $(ls /dev/video* | tr '\n' ' ')"
else
    bad "no /dev/video* — reboot after enabling overlay, then re-seat the ribbon"
fi

# [3] v4l-utils installed (needed for inspection)
if command -v v4l2-ctl >/dev/null; then
    ok "v4l2-ctl installed"
else
    warn "v4l2-ctl not installed — run: sudo apt install v4l-utils"
fi

# [4] v4l2-ctl reports IMX477 by name
if command -v v4l2-ctl >/dev/null \
   && v4l2-ctl --list-devices 2>/dev/null | grep -qi "imx477"; then
    ok "v4l2-ctl --list-devices names IMX477"
else
    bad "v4l2-ctl does NOT see IMX477 (overlay or ribbon issue)"
fi

# [5] nvarguscamerasrc can grab a frame (try sensor-id=0 first, then 1)
SENSOR_ID=""
for sid in 0 1; do
    LOG=$(gst-launch-1.0 nvarguscamerasrc sensor-id=$sid num-buffers=1 \
            ! "video/x-raw(memory:NVMM), width=1920, height=1080" \
            ! fakesink 2>&1)
    if echo "$LOG" | grep -q "Done Success"; then
        SENSOR_ID=$sid
        ok "nvarguscamerasrc captured 1 buffer from sensor-id=$sid"
        break
    fi
done
if [ -z "$SENSOR_ID" ]; then
    bad "nvarguscamerasrc failed on sensor-id 0 and 1 — see /var/log/nvargus-daemon.log"
fi

# [6] OpenCV available + built with GStreamer
if python3 -c "import cv2, sys; sys.exit(0 if 'GStreamer:' in cv2.getBuildInformation() and 'YES' in [l for l in cv2.getBuildInformation().split(chr(10)) if 'GStreamer:' in l][0] else 1)" 2>/dev/null; then
    ok "Python cv2 has GStreamer support (CSI pipeline works)"
else
    bad "Python cv2 missing or no GStreamer — see README §8 for the symlink fix"
fi

# [7] sample WAV / sensor mode listing as info dump (not fail)
if command -v v4l2-ctl >/dev/null; then
    MODES=$(v4l2-ctl --device=/dev/video1 --list-formats-ext 2>/dev/null \
            | grep -cE "Size: Discrete")
    if [ "$MODES" -gt 0 ]; then
        ok "$MODES sensor mode(s) advertised by /dev/video1"
    fi
fi

# [8] calibration file present
if [ -f cam1_calib.json ] || [ -f ../cam1_calib.json ] || [ -f ~/cam1_calib.json ]; then
    ok "fisheye calibration file present (lens distortion is correctable)"
else
    warn "no cam1_calib.json yet — run scripts/calibrate-cam1.py with a 9x6 checkerboard"
fi

echo "────────────────────────────────────────"
total=$((pass + fail))
printf "  %d / %d PASS" "$pass" "$total"
if [ "$fail" -eq 0 ]; then
    printf "  —  IMX477 is ready for AI projects.\n"
    exit 0
else
    printf "  —  see the README's Troubleshooting section.\n"
    exit 1
fi
