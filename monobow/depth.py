"""Calibrated range scanner for a bow lying along a horizontal rack.

Only ranges cross the sensor boundary. The recognizer knows the dimensions
of the frog, but not the world pose, fixture dimensions, or object IDs.
"""

from dataclasses import dataclass

import mujoco as mj
import numpy as np
from scipy.ndimage import find_objects, label

# Dimensions in the bow's local frame.
FROG_TOP = 0.021
FROG_SIZE = np.array([0.080, 0.012])
EYE = np.array([0.33, 0.55, 0.43])


class NotFound(RuntimeError):
    pass


@dataclass(frozen=True)
class Detection:
    center: tuple[float, float, float]
    size: tuple[float, float]
    views: int
    rays: int


def depth_sensor(m, d):
    def ranges(directions):
        rays = np.ascontiguousarray(directions, dtype=float).reshape(-1, 3)
        rays = rays / np.linalg.norm(rays, axis=1, keepdims=True)
        distance = np.empty(len(rays))
        # No mask or object exclusions. A blocked ray returns the occluder.
        mj.mj_multiRay(
            m,
            d,
            EYE,
            rays.ravel(),
            None,
            True,
            -1,
            np.empty(len(rays), dtype=np.int32),
            distance,
            None,
            len(rays),
            0.5,
        )
        return np.where(distance > 0, EYE[2] + rays[:, 2] * distance, np.nan)

    return ranges


def locate(ranges):
    """Sweep overlapping fields, then measure four edges by range discontinuity."""
    count = 0

    def read(x, y, z):
        nonlocal count
        pts = np.stack(np.broadcast_arrays(x, y, z), axis=-1)
        count += pts.size // 3
        return ranges(pts - EYE).reshape(pts.shape[:-1])

    for view, y0 in enumerate([0.47, 0.53, 0.59, 0.65], 1):
        x, y = np.meshgrid(
            np.arange(-60, 61) * 0.002 + EYE[0], np.arange(-24, 25) * 0.002 + y0
        )
        z = read(x, y, 0.19)
        # Look for a planar rectangular patch. Ignore rounded stick, fingers
        # and supports, including those closer to the camera than the frog.
        flat = (z > 0.08) & (z < 0.26)
        flat[:, 1:] &= np.abs(np.diff(z, axis=1)) < 1e-6
        regions, _ = label(flat)
        for sy, sx in find_objects(regions):
            if sx.stop - sx.start < 24 or sy.stop - sy.start < 3:
                continue
            h = float(np.nanmedian(z[sy, sx]))
            center = EYE[:2] + (
                np.array([x[sy, sx].mean(), y[sy, sx].mean()]) - EYE[:2]
            ) * (EYE[2] - h) / (EYE[2] - 0.19)
            if not abs(read(*center, h) - h) < 1e-6:
                continue
            axes = np.array([[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0]])
            lo = np.zeros(4)
            hi = np.array([0.055, 0.055, 0.018, 0.018])
            for _ in range(14):
                mid = (lo + hi) / 2
                samples = center + axes * mid[:, None]
                inside = np.abs(read(*samples.T, h) - h) < 1e-6
                lo = np.where(inside, mid, lo)
                hi = np.where(inside, hi, mid)
            width = lo[::2] + lo[1::2]
            if (
                not 0.071 < width[0] <= FROG_SIZE[0]
                or abs(width[1] - FROG_SIZE[1]) > 0.0001
            ):
                continue
            center += (lo[::2] - lo[1::2]) / 2
            # The shaft and pommel obscure the middle of the end faces.
            # Measure the shaft-side edge outside the shaft radius.
            offsets = center[1] + np.array([-0.005, 0.005])
            lo, hi = np.zeros(2), np.full(2, 0.052)
            for _ in range(14):
                mid = (lo + hi) / 2
                inside = abs(read(center[0] - mid, offsets, h) - h) < 1e-6
                lo = np.where(inside, mid, lo)
                hi = np.where(inside, hi, mid)
            if lo.min() < 0.034 or np.ptp(lo) > 0.0001:
                continue
            center[0] += FROG_SIZE[0] / 2 - lo.mean()
            # Verify the round shaft beyond one end. Reject an isolated box.
            shaft = read(center[0] - np.array([0.065, 0.085, 0.105]), center[1], h)
            if np.all(abs(shaft - h) < 0.004):
                return Detection(
                    (*map(float, center), h), tuple(map(float, width)), view, count
                )
    raise NotFound("No unambiguous bow grip visible in the search volume")
