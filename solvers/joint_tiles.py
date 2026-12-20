"""错位分块联合指派。最小化 255 倍 RGB 平方误差与相邻位置四次距离的加权和。

motion_weight=0.1 对应基准系数 13²，close_loop 额外计入尾帧到首帧。
沿用上一帧初始化，sweeps 控制随后交替扫描的次数。每块条件最优，
跨块和跨帧仅求近似解。算法确定性运行，无需 seed。
"""
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


def _tiles(grid, dy, dx):
    h, w = grid.shape
    if grid.size <= 256:
        yield grid.ravel()
        return
    for y in range(-dy, h, 12):
        for x in range(-dx, w, 12):
            yield grid[max(0, y):y + 12, max(0, x):x + 12].ravel()


def solve(source, targets, config):
    if isinstance(config, dict):
        weight = 1690 * config.get("motion_weight", 0.1)
        sweeps = config.get("sweeps", 8)
        loop = config.get("close_loop", False)
    else:
        weight = config.proximity ** 2
        sweeps, loop = 8, False
    if not np.isfinite(weight) or weight < 0 or sweeps < 0:
        raise ValueError("运动权重必须有限且非负，扫描次数必须非负")
    h, w = source.shape[:2]
    n, frames = h * w, len(targets)
    home = np.arange(n)
    grid = home.reshape(h, w)
    points = np.column_stack(np.divmod(home, w)).astype(float)
    colors = source.reshape(n, 3).astype(float)
    goals = targets.reshape(frames, n, 3).astype(float)
    assignment = np.empty((frames, n), dtype=np.intp)
    seats = np.empty_like(assignment)

    def update(t, shift, initializing=False):
        neighbors = [home if t == 0 else seats[t - 1]]
        if not initializing:
            if t + 1 < frames:
                neighbors.append(seats[t + 1])
            if loop and frames > 1 and t in (0, frames - 1):
                neighbors.append(seats[frames - 1 - t])
        changed = False
        for dest in _tiles(grid, *shift):
            ids = assignment[t, dest]
            pos = points[dest]
            cost = 255 * cdist(goals[t, dest], colors[ids], "sqeuclidean")
            for neighbor in neighbors:
                cost += weight * cdist(pos, points[neighbor[ids]], "sqeuclidean") ** 2
            rows, cols = linear_sum_assignment(cost)
            # 等价解保留当前身份，避免重复颜色引起无收益的重排。
            if cost[rows, cols].sum() < cost.trace():
                assignment[t, dest] = ids[cols]
                seats[t, ids[cols]] = dest
                changed = True
        return changed

    for t in range(frames):
        assignment[t] = home if t == 0 else assignment[t - 1]
        seats[t] = home if t == 0 else seats[t - 1]
        update(t, (0, 0), initializing=True)
        if n > 256:
            update(t, (6, 6), initializing=True)

    shifts = [(6, 6), (0, 6), (6, 0), (0, 0)] if n > 256 else [(0, 0)]
    idle = 0
    for step in range(sweeps):
        changed = False
        order = range(frames) if step % 2 else reversed(range(frames))
        for t in order:
            changed |= update(t, shifts[step % len(shifts)])
        idle = 0 if changed else idle + 1
        if idle == len(shifts):
            break
    return assignment
