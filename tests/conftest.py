import logging

import numpy as np
import pytest

from tabpore.synthetic import make_tablet_phantom

logging.getLogger("tabpore").setLevel(logging.WARNING)


@pytest.fixture(scope="session")
def tiny_phantom():
    return make_tablet_phantom("tiny", seed=3)


@pytest.fixture(scope="session")
def small_phantom():
    return make_tablet_phantom("small", seed=1)


def ball(shape, center, r):
    zz, yy, xx = np.ogrid[: shape[0], : shape[1], : shape[2]]
    c = center
    return (zz - c[0]) ** 2 + (yy - c[1]) ** 2 + (xx - c[2]) ** 2 <= r * r


def cylinder(shape, center, radius, half_height, axis=0):
    zz, yy, xx = np.ogrid[: shape[0], : shape[1], : shape[2]]
    g = [zz - center[0], yy - center[1], xx - center[2]]
    a = g.pop(axis)
    return (g[0] ** 2 + g[1] ** 2 <= radius**2) & (np.abs(a) <= half_height)


@pytest.fixture
def dumbbell():
    """Two balls (r=8) joined by a channel (r=3) along x, plus an isolated ball (r=5)."""
    shape = (40, 40, 92)
    zz, yy, xx = np.ogrid[: shape[0], : shape[1], : shape[2]]
    im = ball(shape, (20, 20, 22), 8) | ball(shape, (20, 20, 52), 8) | ball(shape, (20, 20, 78), 5)
    im |= ((zz - 20) ** 2 + (yy - 20) ** 2 <= 9) & (xx >= 22) & (xx <= 52)
    return im
