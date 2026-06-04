#!/usr/bin/env bash
# Live preview the IMX477 in a window (or full-screen if no DE).
#
# Usage:
#   bash scripts/live-preview.sh                  # default 1920x1080 @ 30fps
#   bash scripts/live-preview.sh 1920 1080 60     # 1080p @ 60 fps (max for this sensor)
#   bash scripts/live-preview.sh 3840 2160 30     # 4K @ 30 fps
#   FLIP=2 bash scripts/live-preview.sh           # 0=none 2=180° 4=horiz 6=vert
#   SENSOR_ID=1 bash scripts/live-preview.sh      # dual-camera setup
#
# Press Ctrl-C in the terminal to stop.

set -eu
W="${1:-1920}"
H="${2:-1080}"
FPS="${3:-30}"
FLIP="${FLIP:-0}"
SENSOR_ID="${SENSOR_ID:-0}"

echo "→ live preview from sensor-id=${SENSOR_ID} (IMX477) at ${W}x${H} @ ${FPS}fps  flip=${FLIP}"
echo "  Ctrl-C to stop"

# nvoverlaysink = full-screen on HDMI (works without an X server)
# xvimagesink   = window in X11 / Wayland desktop
SINK="xvimagesink sync=false"
if [ -z "${DISPLAY:-}" ]; then
    SINK="nveglglessink sync=false"
fi

gst-launch-1.0 -e nvarguscamerasrc sensor-id=${SENSOR_ID} \
    ! "video/x-raw(memory:NVMM), width=${W}, height=${H}, framerate=${FPS}/1" \
    ! nvvidconv flip-method="${FLIP}" \
    ! "video/x-raw, width=${W}, height=${H}, format=BGRx" \
    ! videoconvert \
    ! ${SINK}
