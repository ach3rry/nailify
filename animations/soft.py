"""Simulate Voronoi cells during arrival and return, blending RGB laugh anchors."""

import numpy as np
from PIL import Image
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


def soften_pair(start, end, duration):
    """Hold the exact keyframe for one sample and blend toward its successor."""
    if start is end:
        return [start], [duration]
    delays = frame_delays(duration, 16)
    fractions = np.cumsum(delays)[:-1] / duration
    return [start, *(Image.blend(start, end, float(fraction)) for fraction in fractions)], delays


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
    for i, duration in enumerate(durations[:-1]):
        tween, timing = soften_pair(exact[i], exact[i + 1], duration)
        frames.extend(tween)
        delays.extend(timing)
    returning, return_delays = fluid_transition(pixels, positions[-1], origin, shape, 1800, samples)
    return_delays[0] += durations[-1]
    seam, timing = soften_pair(exact[-1], exact[0], loop_durations[-1])
    return {
        "intro": (intro + [exact[0]], arrive_delays + [25]),
        "exact": (exact, durations),
        "laugh": (frames + seam, delays + timing),
        "roundtrip": (intro + frames + [exact[-1], *returning, intro[0]],
                      arrive_delays + delays + return_delays + [100]),
    }
