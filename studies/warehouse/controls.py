"""Study-specific commands and endpoints, independent of the physics engine."""
from __future__ import annotations

import math

RATE = 50
PUSH_TICKS = 10
ACTIONS = ("continue", "stop", "backstep", "lateral_escape", "lateral_negative")
STEP = {"backstep": (-.1, 0., 0.), "lateral_escape": (0., .1, 0.),
        "lateral_negative": (0., -.1, 0.)}
ZERO = (0., 0., 0.)


def end_tick(action):
    if action not in ACTIONS:
        raise ValueError(action)
    return PUSH_TICKS + (0 if action == "continue" else 100 if action == "stop" else 150)


def override(tick, action):
    """None means return control to the unchanged mission controller."""
    if tick >= end_tick(action) or tick < PUSH_TICKS:
        return None
    if action in STEP and tick < PUSH_TICKS + 75:
        return STEP[action]
    return ZERO


def force(impulse_ns):
    if not math.isfinite(impulse_ns) or abs(impulse_ns) > 40:
        raise ValueError("outside the historical stress-test bound")
    return (impulse_ns * RATE / PUSH_TICKS, 0., 0.)


def line_command(x, yaw, nominal, offset):
    """Shift only the northbound cross-track target. Keep speed and heading control."""
    if abs(offset) > .15 or not math.isfinite(offset):
        raise ValueError("unsupported offset")
    c, s = math.cos(yaw), math.sin(yaw)
    clip = lambda x, bound: max(-bound, min(bound, x))
    vx = clip(.9 * (-1.30 + offset - x), .18)
    vy = s * nominal[0] + c * nominal[1]
    return (clip(c * vx + s * vy, .22), clip(-s * vx + c * vy, .18), nominal[2])


def route_m(xy, index, route):
    """Project onto adjacent route segments, respecting the current route index."""
    a = (.07, 0.)
    total = 0.
    candidates = []
    for i, b in enumerate(route):
        length = math.dist(a, b)
        if abs(i-index) <= 1:
            along = sum((z-u)*(v-u) for z, u, v in zip(xy, a, b)) / length
            along = min(length, max(0., along))
            foot = [u+(v-u)*along/length for u, v in zip(a, b)]
            candidates.append((math.dist(xy, foot), total+along))
        total += length
        a = b
    return float(min(candidates)[1])


def resumed(tick, action, progress, tilt, height, supported, hand_min):
    return bool(tick >= end_tick(action) and progress >= .5 and tilt < 20
                and height > .5 and not supported and hand_min > 1)
