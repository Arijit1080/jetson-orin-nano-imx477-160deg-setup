"""
Production fisheye calibration for the IMX477 + 160 degree lens on CAM1.

Workflow:
  1. CAPTURE   - Hold a 9x6 inner-corner checkerboard in front of CAM1.
                 The script auto-captures frames as you vary position, angle, distance.
                 Live overlay shows detected corners and capture progress.
  2. CALIBRATE - cv2.fisheye.calibrate on the collected frames. Reports RMS error
                 and writes K, D to /home/jetson/cam1_calib.json.
  3. PREVIEW   - Live raw + undistorted side by side using the new calibration.

Keys (during capture):
  c  force-capture current frame
  r  reset all captures and start over
  q  abort
Keys (during preview):
  b  toggle balance 0.0 / 1.0
  s  save snapshot pair to /tmp/
  q  quit

Tips for a clean calibration:
  - Board must be rigidly flat. Tape it to card or foam board.
  - Cover the whole frame: center, corners, edges, near, far, tilted.
  - 20 well-spread frames usually beats 50 redundant ones.
  - Target RMS < 1.0 px. > 2.0 px means recapture.
"""

import cv2
import numpy as np
import json
import sys
import time
from pathlib import Path

# --- Camera config ---
CAP_W, CAP_H, FPS = 1280, 720, 30
import os
SENSOR_ID = int(os.environ.get("SENSOR_ID", "0"))   # CAM1-only overlay → 0; dual-cam → 1
# --- Checkerboard config ---
PATTERN = (10, 7)         # inner corners (cols, rows) - 11x8 squares board, held landscape
SQUARE_MM = 23.0          # mm per square. Doesn't affect intrinsics, only metric extrinsics.

# --- Capture policy ---
TARGET_FRAMES = 30
MIN_DT_S = 1.0            # min seconds between auto-captures
MIN_CENTROID_DIST_PX = 60 # board must move this much from any prior capture

CALIB_OUT = Path("/home/jetson/cam1_calib.json")


def build_pipeline(sensor_id, w, h, fps):
    return (
        f"nvarguscamerasrc sensor-id={sensor_id} ! "
        f"video/x-raw(memory:NVMM),width={w},height={h},framerate={fps}/1,format=NV12 ! "
        f"nvvidconv ! video/x-raw,format=BGRx ! "
        f"videoconvert ! video/x-raw,format=BGR ! "
        f"appsink drop=true sync=false max-buffers=1"
    )


def make_object_points(pattern, square_mm):
    cols, rows = pattern
    objp = np.zeros((1, cols * rows, 3), dtype=np.float64)
    objp[0, :, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square_mm
    return objp


def centroid(corners):
    return corners.reshape(-1, 2).mean(axis=0)


def far_enough(new_c, all_c, thresh):
    for c in all_c:
        if np.linalg.norm(new_c - c) < thresh:
            return False
    return True


def capture_phase(cap):
    print(f"[CAPTURE] Looking for {PATTERN[0]}x{PATTERN[1]} (or rotated) checkerboard. Target {TARGET_FRAMES} frames.")
    obj_cache = {
        PATTERN: make_object_points(PATTERN, SQUARE_MM),
        (PATTERN[1], PATTERN[0]): make_object_points((PATTERN[1], PATTERN[0]), SQUARE_MM),
    }
    obj_points, img_points, centroids = [], [], []
    last_capture_t = 0.0
    last_status = ""

    cv2.namedWindow("calibration capture", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("calibration capture", 1100, 620)

    # Sector-based detector is much more robust under heavy fisheye distortion.
    # Try both orientations so user doesn't have to care which way is "landscape".
    pattern_a = PATTERN
    pattern_b = (PATTERN[1], PATTERN[0])
    sb_flags = (cv2.CALIB_CB_NORMALIZE_IMAGE
                | cv2.CALIB_CB_EXHAUSTIVE
                | cv2.CALIB_CB_ACCURACY)

    def detect(gray):
        found, corners = cv2.findChessboardCornersSB(gray, pattern_a, flags=sb_flags)
        if found:
            return True, corners, pattern_a
        found, corners = cv2.findChessboardCornersSB(gray, pattern_b, flags=sb_flags)
        if found:
            return True, corners, pattern_b
        return False, None, pattern_a

    while True:
        ok, frame = cap.read()
        if not ok:
            print("frame read failed", file=sys.stderr); break

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        found, corners, used_pattern = detect(gray)

        vis = frame.copy()
        now = time.time()
        force = False

        if found:
            cv2.drawChessboardCorners(vis, used_pattern, corners, found)
            c = centroid(corners)
            novel = far_enough(c, centroids, MIN_CENTROID_DIST_PX)
            ready = (now - last_capture_t) > MIN_DT_S
            if novel and ready:
                obj_points.append(obj_cache[used_pattern].copy())
                img_points.append(corners.reshape(1, -1, 2).astype(np.float64))
                centroids.append(c)
                last_capture_t = now
                last_status = f"captured #{len(img_points)} ({used_pattern[0]}x{used_pattern[1]})"
                print(f"  [{len(img_points)}/{TARGET_FRAMES}] captured at centroid={c.astype(int).tolist()} pattern={used_pattern}")
            elif not novel:
                last_status = "move the board to a new position"
            elif not ready:
                last_status = f"wait {MIN_DT_S - (now - last_capture_t):.1f}s"
        else:
            last_status = "no board detected"

        # HUD
        hud = f"{len(img_points)}/{TARGET_FRAMES}   {last_status}   (c=force  r=reset  q=abort)"
        bar_w = int(CAP_W * min(1.0, len(img_points) / TARGET_FRAMES))
        cv2.rectangle(vis, (0, 0), (CAP_W, 36), (0, 0, 0), -1)
        cv2.rectangle(vis, (0, 0), (bar_w, 6), (0, 200, 0), -1)
        cv2.putText(vis, hud, (10, 28), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (0, 255, 0) if found else (0, 200, 255), 2, cv2.LINE_AA)
        cv2.imshow("calibration capture", vis)

        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'):
            print("[CAPTURE] aborted by user")
            cv2.destroyWindow("calibration capture")
            return None
        elif key == ord('r'):
            obj_points.clear(); img_points.clear(); centroids.clear()
            print("[CAPTURE] reset")
        elif key == ord('c') and found:
            obj_points.append(obj_cache[used_pattern].copy())
            img_points.append(corners.reshape(1, -1, 2).astype(np.float64))
            centroids.append(centroid(corners))
            last_capture_t = now
            print(f"  [{len(img_points)}/{TARGET_FRAMES}] FORCE-captured pattern={used_pattern}")
        elif key == ord('d'):
            ts = int(time.time())
            cv2.imwrite(f"/tmp/calib_debug_{ts}.jpg", frame)
            cv2.imwrite(f"/tmp/calib_debug_{ts}_gray.jpg", gray)
            print(f"  DEBUG: dumped /tmp/calib_debug_{ts}.jpg (and _gray) - detect found={found} pattern={used_pattern}")

        if len(img_points) >= TARGET_FRAMES:
            print(f"[CAPTURE] collected {len(img_points)} frames")
            cv2.destroyWindow("calibration capture")
            return obj_points, img_points


def calibrate_phase(obj_points, img_points, image_size):
    print(f"[CALIBRATE] running cv2.fisheye.calibrate on {len(img_points)} frames at {image_size}")
    K = np.zeros((3, 3))
    D = np.zeros((4, 1))
    rvecs = [np.zeros((1, 1, 3), dtype=np.float64) for _ in range(len(img_points))]
    tvecs = [np.zeros((1, 1, 3), dtype=np.float64) for _ in range(len(img_points))]
    flags = (cv2.fisheye.CALIB_RECOMPUTE_EXTRINSIC
             | cv2.fisheye.CALIB_FIX_SKEW)

    try:
        rms, K, D, rvecs, tvecs = cv2.fisheye.calibrate(
            obj_points, img_points, image_size, K, D, rvecs, tvecs, flags,
            (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-6),
        )
    except cv2.error as e:
        print(f"[CALIBRATE] failed: {e}", file=sys.stderr)
        return None

    print(f"[CALIBRATE] RMS error: {rms:.4f} px")
    if rms < 1.0:
        print("  -> excellent")
    elif rms < 2.0:
        print("  -> OK, usable")
    else:
        print("  -> POOR: recapture with more board coverage and ensure board is flat")
    print(f"  K =\n{K}")
    print(f"  D = {D.ravel().tolist()}")
    return {"K": K.tolist(), "D": D.ravel().tolist(), "image_size": list(image_size), "rms_px": float(rms)}


def make_maps(K, D, size, balance):
    w, h = size
    new_K = cv2.fisheye.estimateNewCameraMatrixForUndistortRectify(
        K, D, (w, h), np.eye(3), balance=balance
    )
    map1, map2 = cv2.fisheye.initUndistortRectifyMap(
        K, D, np.eye(3), new_K, (w, h), cv2.CV_16SC2
    )
    return map1, map2, new_K


def preview_phase(cap, calib):
    K = np.array(calib["K"], dtype=np.float64)
    D = np.array(calib["D"], dtype=np.float64).reshape(4, 1)
    size = tuple(calib["image_size"])
    balance = 0.0
    map1, map2, new_K = make_maps(K, D, size, balance)
    print(f"[PREVIEW] press b to toggle balance, s to snapshot, q to quit. new_K=\n{new_K}")
    cv2.namedWindow("CAM1 raw (fisheye)", cv2.WINDOW_NORMAL)
    cv2.namedWindow("CAM1 undistorted",   cv2.WINDOW_NORMAL)
    cv2.resizeWindow("CAM1 raw (fisheye)", 800, 450)
    cv2.resizeWindow("CAM1 undistorted",   800, 450)
    while True:
        ok, frame = cap.read()
        if not ok: break
        undist = cv2.remap(frame, map1, map2, interpolation=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT)
        cv2.putText(undist, f"balance={balance:.1f}  rms={calib['rms_px']:.2f}px",
                    (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2, cv2.LINE_AA)
        cv2.imshow("CAM1 raw (fisheye)", frame)
        cv2.imshow("CAM1 undistorted", undist)
        key = cv2.waitKey(1) & 0xFF
        if key == ord('q'): break
        elif key == ord('b'):
            balance = 1.0 - balance
            map1, map2, new_K = make_maps(K, D, size, balance)
            print(f"balance -> {balance}")
        elif key == ord('s'):
            ts = int(time.time())
            cv2.imwrite(f"/tmp/cam1_raw_{ts}.jpg", frame)
            cv2.imwrite(f"/tmp/cam1_undistorted_{ts}.jpg", undist)
            print(f"saved /tmp/cam1_raw_{ts}.jpg, /tmp/cam1_undistorted_{ts}.jpg")
    cv2.destroyAllWindows()


def main():
    pipeline = build_pipeline(SENSOR_ID, CAP_W, CAP_H, FPS)
    cap = cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER)
    if not cap.isOpened():
        print("ERROR: failed to open CAM1", file=sys.stderr); sys.exit(1)

    capture_result = capture_phase(cap)
    if capture_result is None:
        cap.release(); return
    obj_points, img_points = capture_result

    calib = calibrate_phase(obj_points, img_points, (CAP_W, CAP_H))
    if calib is None:
        cap.release(); return

    CALIB_OUT.write_text(json.dumps(calib, indent=2))
    print(f"[CALIBRATE] wrote {CALIB_OUT}")

    preview_phase(cap, calib)
    cap.release()


if __name__ == "__main__":
    main()
