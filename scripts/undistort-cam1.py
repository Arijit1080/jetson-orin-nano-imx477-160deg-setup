"""
Live undistortion preview for the IMX477 + 160 degree fisheye lens on CAM1.

Loads cam1_calib.json (produced by calibrate_cam1.py) and applies it in real time.
If the JSON is missing, falls back to ESTIMATED intrinsics so the script still runs
(useful for verifying the pipeline before you've calibrated).

Shows two cv2 windows side by side:
  - "CAM1 raw (fisheye)" : the native fisheye view from the sensor
  - "CAM1 undistorted"   : remapped to a perspective view

Controls:
  q  quit
  b  toggle balance between 0.0 (crop tight - best for face recognition) and 1.0 (preserve full FoV)
  s  save snapshot pair (raw + undistorted) to /tmp/
"""

import cv2
import numpy as np
import json
import sys
import time
from pathlib import Path

# --- Capture config ---
CAP_W, CAP_H, FPS = 1280, 720, 30
import os
SENSOR_ID = int(os.environ.get("SENSOR_ID", "0"))   # CAM1-only overlay → 0; dual-cam → 1
# --- Calibration source ---
CALIB_PATH = Path(__file__).parent / "cam1_calib.json"

# --- Fallback estimated intrinsics, used only if cam1_calib.json is missing ---
# Equidistant model: f ~= R / theta_max  ~= 458 px for a 160 deg lens at 1280x720
FALLBACK_K = np.array([[458.0, 0, CAP_W / 2.0],
                       [0, 458.0, CAP_H / 2.0],
                       [0, 0, 1.0]], dtype=np.float64)
FALLBACK_D = np.zeros((4, 1), dtype=np.float64)


def load_calibration():
    if CALIB_PATH.exists():
        data = json.loads(CALIB_PATH.read_text())
        K = np.array(data["K"], dtype=np.float64)
        D = np.array(data["D"], dtype=np.float64).reshape(4, 1)
        size = tuple(data["image_size"])
        rms = float(data.get("rms_px", -1.0))
        print(f"[CALIB] loaded {CALIB_PATH.name}  RMS={rms:.3f}px  image_size={size}")
        if size != (CAP_W, CAP_H):
            print(f"  WARNING: calibration size {size} != capture size ({CAP_W},{CAP_H}).")
            print(f"  Re-run calibrate_cam1.py at the matching resolution or change CAP_W,CAP_H.")
        return K, D, rms
    print(f"[CALIB] {CALIB_PATH} not found, falling back to estimated intrinsics. "
          f"Run calibrate_cam1.py for production quality.")
    return FALLBACK_K, FALLBACK_D, None


def build_pipeline(sensor_id, w, h, fps):
    return (
        f"nvarguscamerasrc sensor-id={sensor_id} ! "
        f"video/x-raw(memory:NVMM),width={w},height={h},framerate={fps}/1,format=NV12 ! "
        f"nvvidconv ! video/x-raw,format=BGRx ! "
        f"videoconvert ! video/x-raw,format=BGR ! "
        f"appsink drop=true sync=false max-buffers=1"
    )


def make_maps(K, D, size, balance):
    w, h = size
    new_K = cv2.fisheye.estimateNewCameraMatrixForUndistortRectify(
        K, D, (w, h), np.eye(3), balance=balance
    )
    map1, map2 = cv2.fisheye.initUndistortRectifyMap(
        K, D, np.eye(3), new_K, (w, h), cv2.CV_16SC2
    )
    return map1, map2, new_K


def main():
    K, D, rms = load_calibration()

    pipeline = build_pipeline(SENSOR_ID, CAP_W, CAP_H, FPS)
    cap = cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER)
    if not cap.isOpened():
        print("ERROR: failed to open CAM1 GStreamer pipeline", file=sys.stderr)
        print("Pipeline was:", pipeline, file=sys.stderr)
        sys.exit(1)

    balance = 0.0
    map1, map2, new_K = make_maps(K, D, (CAP_W, CAP_H), balance)
    print(f"new_K (balance={balance}):\n{new_K}")

    cv2.namedWindow("CAM1 raw (fisheye)", cv2.WINDOW_NORMAL)
    cv2.namedWindow("CAM1 undistorted",   cv2.WINDOW_NORMAL)
    cv2.resizeWindow("CAM1 raw (fisheye)", 800, 450)
    cv2.resizeWindow("CAM1 undistorted",   800, 450)

    t0 = time.time(); n = 0; fps_disp = 0.0
    rms_str = f"rms={rms:.2f}px" if rms is not None else "rms=ESTIMATED"

    while True:
        ok, frame = cap.read()
        if not ok:
            print("frame read failed", file=sys.stderr); break

        undist = cv2.remap(frame, map1, map2,
                           interpolation=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT)

        n += 1
        if n % 15 == 0:
            now = time.time(); fps_disp = 15.0 / (now - t0); t0 = now

        label = f"undistort  balance={balance:.1f}  {rms_str}  ~{fps_disp:4.1f} fps  (b s q)"
        cv2.putText(undist, label, (12, 28), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (0, 255, 0), 2, cv2.LINE_AA)

        cv2.imshow("CAM1 raw (fisheye)", frame)
        cv2.imshow("CAM1 undistorted",   undist)

        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('b'):
            balance = 1.0 - balance
            map1, map2, new_K = make_maps(K, D, (CAP_W, CAP_H), balance)
            print(f"balance -> {balance}, new_K=\n{new_K}")
        elif key == ord('s'):
            ts = int(time.time())
            cv2.imwrite(f"/tmp/cam1_raw_{ts}.jpg", frame)
            cv2.imwrite(f"/tmp/cam1_undistorted_{ts}.jpg", undist)
            print(f"saved /tmp/cam1_raw_{ts}.jpg and /tmp/cam1_undistorted_{ts}.jpg")

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
