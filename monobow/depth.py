"""Calibrated range scanner for a bow lying along a horizontal rack.

Only ranges cross the sensor boundary. The recognizer knows the dimensions
of the frog, but not the world pose, fixture dimensions, or object IDs.
"""

from dataclasses import dataclass
from math import atan2

import mujoco as mj
import numpy as np
from scipy.ndimage import find_objects, label

# Dimensions in the bow's local frame.
FROG_TOP = 0.021
FROG_SIZE = np.array([0.080, 0.012])
EYE = np.array([0.33, 0.55, 0.43])


class NotFound(RuntimeError):
    pass


class MissingAxis(NotFound):
    """A rescan may resolve missing evidence, never an ambiguous target."""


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


@dataclass(frozen=True)
class OrientedDetection(Detection):
    yaw: float


def locate_oriented(ranges, *, tolerance=1e-6, tiles=(0.53, 0.61)):
    """Estimate the directed grip axis, without assuming which end holds the shaft."""
    if not 0 < tolerance <= 0.0001:
        raise ValueError("Unsupported depth tolerance")
    count = 0

    def sample(xy, z):
        nonlocal count
        pts = np.broadcast_to(np.array([0.0, 0.0, z]), (*xy.shape[:-1], 3)).copy()
        pts[..., :2] = xy
        count += pts.size // 3
        return ranges(pts - EYE).reshape(pts.shape[:-1])

    def edges(origin, rays, hi, height):
        # Edge locations are refined from the top surface only.
        lo = np.zeros(len(rays))
        hi = np.full_like(lo, hi)
        for _ in range(17):
            middle = (hi + lo) / 2
            inside = (
                abs(sample(origin + rays * middle[:, None], height) - height)
                < tolerance
            )
            lo, hi = np.where(inside, middle, lo), np.where(inside, hi, middle)
        return origin + rays * lo[:, None]

    def measure(points, height):
        c = points.mean(axis=0)
        axis = np.linalg.eigh(np.cov(points.T))[1][:, -1]
        if np.ptp(points @ axis) < 0.056:
            return
        for _ in range(2):
            across = np.array([-axis[1], axis[0]])
            start = c + np.array([[-0.022], [0.022]]) * axis
            if not np.all(abs(sample(start, height) - height) < tolerance):
                return
            sides = edges(
                start.repeat(2, axis=0),
                np.tile([across, -across], (2, 1)),
                0.018,
                height,
            )
            width = np.linalg.norm(sides[::2] - sides[1::2], axis=1)
            if np.any(abs(width - FROG_SIZE[1]) > 0.0002):
                return
            centers = (sides[::2] + sides[1::2]) / 2
            c = centers.mean(axis=0)
            axis = centers[1] - centers[0]
            axis /= np.linalg.norm(axis)
        # The shaft and pommel can hide the centre of each short edge.
        # Probe both corners and require full-length evidence on at least one side.
        across = np.array([-axis[1], axis[0]])
        start = c + np.array([[-0.00565], [0.00565]]) * across
        ends = edges(
            start.repeat(2, axis=0), np.tile([axis, -axis], (2, 1)), 0.055, height
        )
        lengths = (ends[::2] - ends[1::2]) @ axis
        if abs(max(lengths) - FROG_SIZE[0]) > 0.0002 or min(lengths) < 0.069:
            return
        mid = ends.reshape(2, 2, 2)[np.argmax(lengths)].mean(axis=0)
        c += axis * ((mid - c) @ axis)
        extent = np.array([0.065, 0.085, 0.105])
        shaft = sample(
            c + np.array([-1, 1])[:, None, None] * extent[None, :, None] * axis, height
        )
        found = np.all(abs(shaft - height) < 0.004, axis=1)
        if np.count_nonzero(found) != 1:
            return
        if found[1]:
            axis = -axis
        return (
            (*map(float, c), height),
            (float(max(lengths)), float(width.mean())),
            atan2(axis[1], axis[0]),
        )

    hits = []
    # Overlap the tiles so even a nearly vertical bow appears in full in one.
    for y0 in tiles:
        xy = np.stack(
            np.meshgrid(
                np.arange(-65, 66) * 0.0016 + EYE[0], np.arange(-60, 61) * 0.0016 + y0
            ),
            axis=-1,
        )
        z = sample(xy, 0.19)
        flat = (z > 0.08) & (z < 0.26)
        flat[:, 1:] &= np.abs(np.diff(z, axis=1)) < tolerance
        regions, _ = label(flat)
        for i in np.flatnonzero(np.bincount(regions.ravel()) >= 130):
            if not i:
                continue
            mask = regions == i
            height = float(np.nanmedian(z[mask]))
            pts = EYE[:2] + (xy[mask] - EYE[:2]) * (EYE[2] - height) / (EYE[2] - 0.19)
            candidate = measure(pts, height)
            if candidate is None:
                continue
            if hits and np.linalg.norm(np.subtract(hits[0][0], candidate[0])) > 0.001:
                raise NotFound("Multiple candidate bows")
            hits.append(candidate)
    if not hits:
        raise MissingAxis("No directed bow axis visible")
    center, size, angle = hits[0]
    return OrientedDetection(center, size, len(tiles), count, angle)
