#!/usr/bin/env bash
# Capture a single full-resolution JPG from the IMX477.
#
# Usage:
#   bash scripts/capture-still.sh                       # → /tmp/imx477.jpg @ 3840x2160
#   bash scripts/capture-still.sh /tmp/my-photo.jpg     # custom output path
#   bash scripts/capture-still.sh /tmp/my-photo.jpg 1920 1080
#   SENSOR_ID=1 bash scripts/capture-still.sh           # dual-camera: IMX477 on CAM1
#
# Sensor-id mapping (depends on jetson-io overlay):
#   - "Camera IMX477-C" only      → SENSOR_ID=0 (default — IMX477 is the only cam)
#   - "Camera IMX219-A and IMX477-C" → SENSOR_ID=1 (IMX477 is the second cam)
#
# The IMX477 supports two discrete sensor modes — see README §7 for the
# table. 3840x2160 (4K, 30 fps) is the default. Use 1920x1080 for 60 fps.

set -eu
OUT="${1:-/tmp/imx477.jpg}"
W="${2:-3840}"
H="${3:-2160}"
SENSOR_ID="${SENSOR_ID:-0}"

echo "→ capturing ${W}x${H} from sensor-id=${SENSOR_ID} → $OUT"
gst-launch-1.0 -e nvarguscamerasrc sensor-id=${SENSOR_ID} num-buffers=1 \
    ! "video/x-raw(memory:NVMM), width=${W}, height=${H}, framerate=30/1" \
    ! nvjpegenc \
    ! filesink location="$OUT" \
    2>&1 | tail -2

if [ -s "$OUT" ]; then
    BYTES=$(stat -c%s "$OUT")
    printf "✓ saved %s  (%d bytes)\n" "$OUT" "$BYTES"
else
    echo "✗ capture failed — see /var/log/nvargus-daemon.log"
    exit 1
fi
