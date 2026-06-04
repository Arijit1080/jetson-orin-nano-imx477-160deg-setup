"""Smallest possible Python demo of the IMX477 on CAM1 — open the camera,
grab N frames, save the last one as a JPG, print the achieved FPS.

This is the same VideoCapture(...) + GStreamer string pattern any real AI
project (face recognition, ANPR, voice-activated camera, etc.) uses.

Usage:
    python3 scripts/test-pipeline.py                    # 30 frames @ 1280x720
    python3 scripts/test-pipeline.py 100 1920 1080      # 100 frames @ 1080p
    python3 scripts/test-pipeline.py --info             # just print cv2 build info

Prereqs (on Jetson):
    The SYSTEM Python cv2 (with GStreamer) — NOT pip's opencv-python.
    Verify with:  python3 -c "import cv2; print(cv2.getBuildInformation())" | grep GStreamer
"""
import sys
import time
import cv2


def pipeline(width: int, height: int, fps: int = 30,
             sensor_id: int = 0, flip: int = 0) -> str:
    """nvarguscamerasrc → BGR appsink, ready for VideoCapture."""
    return (
        f"nvarguscamerasrc sensor-id={sensor_id} ! "
        f"video/x-raw(memory:NVMM), width={width}, height={height}, "
        f"format=NV12, framerate={fps}/1 ! "
        f"nvvidconv flip-method={flip} ! "
        f"video/x-raw, width={width}, height={height}, format=BGRx ! "
        f"videoconvert ! video/x-raw, format=BGR ! "
        f"appsink drop=true sync=false"
    )


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--info":
        print(cv2.getBuildInformation())
        return

    import os
    n_frames = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    width    = int(sys.argv[2]) if len(sys.argv) > 2 else 1920
    height   = int(sys.argv[3]) if len(sys.argv) > 3 else 1080
    fps      = int(sys.argv[4]) if len(sys.argv) > 4 else 30
    sensor_id = int(os.environ.get("SENSOR_ID", "0"))

    info = cv2.getBuildInformation()
    if "GStreamer:                   YES" not in info:
        sys.exit("✗ cv2 lacks GStreamer support — CSI pipeline cannot open. "
                 "See README §8 for the fix.")

    pipe = pipeline(width, height, fps, sensor_id=sensor_id)
    print(f"  pipeline: {pipe}\n")
    cap = cv2.VideoCapture(pipe, cv2.CAP_GSTREAMER)
    if not cap.isOpened():
        sys.exit("✗ VideoCapture failed to open. Check sensor-id, ribbon, "
                 "and `gst-launch-1.0 nvarguscamerasrc sensor-id=1 ! fakesink`")

    print(f"  grabbing {n_frames} frames @ {width}x{height} @ {fps}fps target …")
    t0 = time.perf_counter()
    frame = None
    for i in range(n_frames):
        ok, frame = cap.read()
        if not ok:
            sys.exit(f"✗ frame {i+1} failed")
    elapsed = time.perf_counter() - t0
    cap.release()

    achieved = n_frames / elapsed
    out = "/tmp/imx477-test.jpg"
    cv2.imwrite(out, frame)
    print(f"✓ {n_frames} frames in {elapsed:.2f} s  ({achieved:.1f} FPS)")
    print(f"  saved last frame → {out}  ({frame.shape[1]}x{frame.shape[0]})")


if __name__ == "__main__":
    main()
