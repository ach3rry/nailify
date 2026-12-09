"""Track cyclic pixel paths with damped repulsion and render Voronoi cells."""

import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree


PERSONAL_SPACE = 0.95


def frame_delays(duration, interval):
    count = max(1, min(duration // 10, round(duration / interval)))
    return np.diff(np.arange(count + 1) * duration // count).tolist()


def voronoi_samples(shape):
    grid = np.indices(shape).reshape(2, -1).T
    offsets = np.array([[-0.24, -0.24], [-0.24, 0.24], [0.24, -0.24], [0.24, 0.24]])
    return grid[:, None, :] + offsets


def voronoi_frame(colors, position, shape, samples):
    nearest = cKDTree(position).query(samples)[1]
    rgb = np.rint(colors[nearest].mean(axis=1)).astype(np.uint8)
    return Image.fromarray(rgb.reshape(*shape, 3))


def neighbor_acceleration(position, velocity, tree):
    """Compute short-range pair forces and weighted velocity alignment."""
    left, right = tree.query_pairs(PERSONAL_SPACE, output_type="ndarray").T
    separation = position[left] - position[right]
    distance = np.linalg.norm(separation, axis=1)
    overlap = 1 - distance / PERSONAL_SPACE
    direction = separation / np.maximum(distance[:, None], 1e-12)
    # Give coincident particles opposite, reproducible escape directions.
    coincident = distance < 1e-12
    angle = (left[coincident] + right[coincident]) * 2.399963229728653
    direction[coincident] = np.column_stack((np.cos(angle), np.sin(angle)))

    weights = overlap[:, None]
    repulsion = 0.48 * weights * direction
    velocity_difference = 0.30 * weights * (velocity[right] - velocity[left])
    acceleration = np.zeros_like(position)
    np.add.at(acceleration, left, repulsion)
    np.add.at(acceleration, right, -repulsion)
    alignment = np.zeros_like(position)
    np.add.at(alignment, left, velocity_difference)
    np.add.at(alignment, right, -velocity_difference)
    neighbor_weight = (
        np.bincount(left, weights=overlap, minlength=len(position))
        + np.bincount(right, weights=overlap, minlength=len(position))
    )
    return acceleration + alignment / np.maximum(neighbor_weight[:, None], 1.0)


def fluid_transition(colors, start, end, shape, duration, samples):
    """Advect colored cells and render the territory owned by each particle."""
    delays = frame_delays(duration, 22)
    bounds = np.asarray(shape) - 1
    position = start.astype(float)
    velocity = np.zeros_like(position)
    frames = []
    for elapsed in np.cumsum(delays)[:-1]:
        progress = elapsed / duration
        remaining = end - position
        distance = np.linalg.norm(remaining, axis=1, keepdims=True)
        # Increase target attraction through the transition and pull farther cells harder.
        pull = (0.004 + 0.065 * progress ** 3) * np.clip(distance / 12, 0.35, 2.0)
        velocity += pull * remaining + neighbor_acceleration(position, velocity, cKDTree(position))
        velocity *= 0.90 - 0.16 * progress
        moved = position + np.clip(velocity, -2.5, 2.5)
        position = np.clip(moved, 0, bounds)
        velocity[moved != position] = 0

        # Fade out the residual simulation motion before the exact target frame.
        settle = np.clip((progress - 0.73) / 0.27, 0, 1)
        settle = settle * settle * (3 - 2 * settle)
        display = position + settle * (end - position)
        frames.append(voronoi_frame(colors, display, shape, samples))
    return frames, delays


def cyclic_reference(positions, durations):
    """Interpolate positions with shared tangents, including at the loop seam."""
    times = np.cumsum([0, *durations])
    knots = np.concatenate((positions[-1:], positions, positions[:1], positions[1:2]))
    knot_times = np.r_[-durations[-1], times, times[-1] + durations[0]]
    return times, PchipInterpolator(knot_times, knots, axis=0)


def keyframe_transition(colors, reference, start_time, shape, duration, samples):
    """Add small, damped neighbor forces around a smooth reference path."""
    delays = frame_delays(duration, 16)
    bounds = np.asarray(shape) - 1
    previous = reference(start_time)
    position = previous.copy()
    correction = np.zeros_like(position)
    frames = []
    elapsed = 0
    for delay in delays[:-1]:
        for substep in range(1, 5):
            time = start_time + elapsed + substep * delay / 4
            waypoint = reference(time)
            drift = waypoint - previous
            force = neighbor_acceleration(position, drift + correction, cKDTree(position))
            correction = 0.68 * (correction + 0.12 * force + 0.30 * (previous - position))
            position = np.clip(position + drift + correction, 0, bounds)
            previous = waypoint
        elapsed += delay
        progress = elapsed / duration
        # The simulation offset and its influence on velocity vanish at both anchors.
        influence = (4 * progress * (1 - progress)) ** 2
        display = waypoint + influence * np.clip(position - waypoint, -0.30, 0.30)
        frames.append(voronoi_frame(colors, display, shape, samples))
    return frames, delays


def render(source, assignments, durations):
    height, width = source.shape[:2]
    shape = (height, width)
    pixels = source.reshape(-1, 3)
    positions = np.stack(np.divmod(np.argsort(assignments, axis=1), width), axis=-1)
    origin = np.column_stack(np.divmod(np.arange(len(pixels)), width))
    samples = voronoi_samples(shape)
    exact = [Image.fromarray(pixels[order].reshape(source.shape)) for order in assignments]

    arriving, arrive_delays = fluid_transition(pixels, origin, positions[0], shape, 2200, samples)
    arrive_delays[0] += 550
    intro = [Image.fromarray(source), *arriving]
    frames, delays = [], []
    loop_durations = list(durations)
    if len(positions) > 1:
        loop_durations[-1] = max(durations[-1], 140)
        times, reference = cyclic_reference(positions, loop_durations)
    for i, duration in enumerate(durations[:-1]):
        tween, timing = keyframe_transition(pixels, reference, times[i], shape, duration, samples)
        frames.extend([exact[i], *tween])
        delays.extend(timing)
    returning, return_delays = fluid_transition(pixels, positions[-1], origin, shape, 1800, samples)
    return_delays[0] += durations[-1]
    seam, timing = [], [durations[-1]]
    if len(positions) > 1:
        seam, timing = keyframe_transition(pixels, reference, times[-2], shape, loop_durations[-1], samples)
    seam = [exact[-1], *seam]
    return {
        "intro": (intro + [exact[0]], arrive_delays + [25]),
        "exact": (exact, durations),
        "laugh": (frames + seam, delays + timing),
        "roundtrip": (intro + frames + [exact[-1], *returning, intro[0]],
                      arrive_delays + delays + return_delays + [100]),
    }
