"""Propose coarse global block matches, solve tiles and refine temporal swaps."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


@dataclass(frozen=True)
class Options:
    motion_weight: float = 0.10
    sweeps: int = 8
    seed: int = 12345
    close_loop: bool = False


COLOR_SCALE = 3 * 255.0 ** 2


def _tiles(shape, side=16):
    grid = np.arange(np.prod(shape)).reshape(shape)
    for shift in (0, side // 2):
        y_boundaries = [0, *range(side - shift, shape[0], side), shape[0]]
        x_boundaries = [0, *range(side - shift, shape[1], side), shape[1]]
        yield [
            grid[y0:y1, x0:x1].ravel()
            for y0, y1 in zip(y_boundaries, y_boundaries[1:])
            for x0, x1 in zip(x_boundaries, x_boundaries[1:])
        ]


def _coarse_blocks(shape):
    """Group full blocks while keeping the global assignment at most 1024 rows."""
    height, width = shape
    side = max(2, int(np.ceil(np.sqrt(height * width) / 32)))
    rows, columns = height // side, width // side
    grid = np.arange(height * width).reshape(shape)
    return (
        grid[:rows * side, :columns * side]
        .reshape(rows, side, columns, side)
        .transpose(0, 2, 1, 3)
        .reshape(rows * columns, side * side)
    )


def _coarse_seed(previous, colors, target, blocks, motion):
    grouped = previous[blocks]
    source_means = colors[grouped].mean(axis=1)
    target_means = target[blocks].mean(axis=1)
    cost = cdist(target_means, source_means, "sqeuclidean") / COLOR_SCALE
    row, column = linear_sum_assignment(cost + motion)
    candidate = grouped[column]
    destination = blocks[row]
    old_error = np.sum((colors[grouped[row]] - target[destination]) ** 2)
    new_error = np.sum((colors[candidate] - target[destination]) ** 2)
    # Every pixel in a moved block has the same displacement at this stage.
    movement = motion[row, column].sum() * blocks.shape[1]
    assignment = previous.copy()
    if (new_error - old_error) / COLOR_SCALE + movement < 0:
        assignment[destination] = candidate
    return assignment


def _initialize(colors, targets, points, shape, motion_scale):
    count = len(points)
    ids = np.arange(count)
    previous = ids
    rows = []
    partitions = [[ids]] if count <= 32 ** 2 else list(_tiles(shape))
    blocks = _coarse_blocks(shape) if count > 32 ** 2 else None
    if blocks is not None and len(blocks) > 1:
        centers = points[blocks].mean(axis=1)
        coarse_motion = motion_scale * cdist(centers, centers)
    else:
        blocks = None

    for target in targets:
        source_positions = points[np.argsort(previous)]
        assignment = previous.copy() if blocks is None else _coarse_seed(
            previous, colors, target, blocks, coarse_motion
        )
        for partition in partitions:
            for tile in partition:
                available = ids if len(tile) == count else assignment[tile]
                cost = cdist(target[tile], colors[available], "sqeuclidean") / COLOR_SCALE
                cost += motion_scale * cdist(points[tile], source_positions[available])
                dest, source = linear_sum_assignment(cost)
                assignment[tile[dest]] = available[source]
        rows.append(assignment)
        previous = assignment
    return np.stack(rows)


def _swap_delta(a, b, assignment, target, colors, points, links, motion_scale):
    i, k = assignment[a], assignment[b]
    # Expanding the two squared errors cancels the squared terms.
    delta = 2 * np.einsum("ij,ij->i", target[a] - target[b], colors[i] - colors[k])
    delta /= COLOR_SCALE
    for link in links:
        old_a, old_b = points[a] - points[link[i]], points[b] - points[link[k]]
        new_a, new_b = points[b] - points[link[i]], points[a] - points[link[k]]
        delta += motion_scale * (
            np.linalg.norm(new_a, axis=1) + np.linalg.norm(new_b, axis=1)
            - np.linalg.norm(old_a, axis=1) - np.linalg.norm(old_b, axis=1)
        )
    return delta


def _refine(assignments, targets, colors, points, shape, motion_scale, options):
    rng = np.random.default_rng(options.seed)
    height, width = shape
    frames, count = assignments.shape
    ids = np.arange(count)
    positions = np.argsort(assignments, axis=1)
    passes_without_improvement = 0

    for sweep in range(options.sweeps):
        accepted = 0
        order = range(frames) if sweep % 2 == 0 else range(frames - 1, -1, -1)
        radii = (1, 2, 4, 8)
        for t in order:
            links = [ids if t == 0 else positions[t - 1]]
            if t + 1 < frames:
                links.append(positions[t + 1])
            if options.close_loop and frames > 1 and t in (0, frames - 1):
                links.append(positions[frames - 1 - t])
            for radius in radii + (None,):
                if radius is None:
                    b = rng.permutation(count)
                else:
                    offset = rng.integers(-radius, radius + 1, size=points.shape)
                    y, x = (points + offset).T
                    b = np.clip(y, 0, height - 1) * width + np.clip(x, 0, width - 1)
                improved = _swap_delta(
                    ids, b, assignments[t], targets[t], colors, points, links, motion_scale
                ) < -1e-12
                a, b = ids[improved], b[improved]
                if not a.size:
                    continue
                # Apply only disjoint swaps. Both endpoints must prefer the same edge.
                ranks = rng.permutation(len(a))
                best = np.full(count, len(a))
                np.minimum.at(best, a, ranks)
                np.minimum.at(best, b, ranks)
                disjoint = (best[a] == ranks) & (best[b] == ranks)
                a, b = a[disjoint], b[disjoint]
                i, k = assignments[t, a].copy(), assignments[t, b].copy()
                assignments[t, a], assignments[t, b] = k, i
                positions[t, i], positions[t, k] = b, a
                accepted += len(a)
        passes_without_improvement = 0 if accepted else passes_without_improvement + 1
        if passes_without_improvement == 2:
            break
    return assignments


def fit(source, targets, options=Options()):
    """Return (frames, height * width) destination-to-source permutations."""
    source, targets = np.asarray(source), np.asarray(targets)
    if (source.ndim != 3 or source.shape[-1] != 3 or min(source.shape[:2]) == 0
            or targets.ndim != 4 or not targets.shape[0] or targets.shape[1:] != source.shape
            or source.dtype != np.uint8 or targets.dtype != np.uint8):
        raise ValueError("expected nonempty uint8 RGB arrays of shape (H,W,3) and (T,H,W,3)")
    if not np.isfinite(options.motion_weight) or options.motion_weight < 0 or options.sweeps < 0:
        raise ValueError("motion weight and number of sweeps must be finite and nonnegative")
    height, width = source.shape[:2]
    count = height * width
    colors = source.reshape(count, 3).astype(np.float64)
    targets = targets.reshape(-1, count, 3).astype(np.float64)
    points = np.column_stack(np.divmod(np.arange(count), width))
    motion_scale = options.motion_weight / np.hypot(height, width)
    assignments = _initialize(colors, targets, points, (height, width), motion_scale)
    return _refine(assignments, targets, colors, points, (height, width), motion_scale, options)


def solve(source, targets, config):
    return fit(source, targets, Options(**config))
