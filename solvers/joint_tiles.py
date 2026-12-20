"""跨尺度联合指派。先在全图间隔采样的子网格中分配颜色，再用错位小块细调。

两个入口将 RGB 均方误差和位移分别按 255² 和画面对角线归一化。
设 d 为归一化位移，首帧移动代价为 0.4d，帧间为 d + 8d⁴，
统一乘以 motion_weight。前两轮用 12×12 块，后续用 8×8 块。
细调时根据相邻帧中四邻域的平均移动预测落点，额外计入
0.4 × motion_weight × 预测偏差距离 / 画面对角线。
close_loop 额外计入尾帧到首帧。基准入口默认开环、权重 0.1、八轮、
单线程。proximity 仅用于外部评分。edge_weight 可提高轮廓位置的颜色权重。
沿用上一帧初始化，sweeps 控制随后交替扫描的次数。每块条件最优，
跨块和跨帧仅求近似解。算法确定性运行，无需 seed。
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.ndimage import correlate
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


def _coarse(grid):
    sy, sx = ((size + 11) // 12 for size in grid.shape)
    for y in range(sy):
        for x in range(sx):
            yield grid[y::sy, x::sx].ravel()


def _tiles(grid, dy, dx, side):
    h, w = grid.shape
    if grid.size <= 256:
        yield grid.ravel()
        return
    for y in range(-dy, h, side):
        for x in range(-dx, w, side):
            yield grid[max(0, y):y + side, max(0, x):x + side].ravel()


def solve(source, targets, config):
    # 基准入口保持单线程。工作台仅并行处理同一轮内互不重叠的块。
    if isinstance(config, dict) and source.shape[0] * source.shape[1] > 256:
        with ThreadPoolExecutor(max_workers=6) as pool:
            return _solve(source, targets, config, pool)
    options = config if isinstance(config, dict) else {}
    return _solve(source, targets, options, None)


def _solve(source, targets, config, pool, *, coarse=True, predict_motion=True):
    weight = config.get("motion_weight", 0.1)
    sweeps = config.get("sweeps", 8)
    loop = config.get("close_loop", False)
    edge_weight = config.get("edge_weight", 0.0)
    if not np.isfinite(edge_weight) or edge_weight < 0:
        raise ValueError("轮廓权重必须有限且非负")
    if not np.isfinite(weight) or weight < 0 or sweeps < 0:
        raise ValueError("运动权重必须有限且非负，扫描次数必须非负")
    h, w = source.shape[:2]
    diagonal = np.hypot(h, w)
    n, frames = h * w, len(targets)
    home = np.arange(n)
    grid = home.reshape(h, w)
    points = np.column_stack(np.divmod(home, w)).astype(float)
    colors = source.reshape(n, 3).astype(float)
    goals = targets.reshape(frames, n, 3).astype(float)
    assignment = np.empty((frames, n), dtype=np.intp)
    seats = np.empty_like(assignment)
    kernel = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]])[:, :, None] / 4
    if edge_weight:
        # 用目标与相邻像素的颜色差定位轮廓，避免让求解结果反过来改变权重。
        local = correlate(goals.reshape(frames, h, w, 3), kernel[None], mode="nearest")
        contrast = np.abs(goals - local.reshape(goals.shape)).mean(axis=2)
        importance = 1 + edge_weight * np.minimum(contrast / 32, 1)

    def predict(neighbor, current):
        # 固定本次扫描前的轨迹，避免后处理的块受扫描顺序影响。
        flow = np.empty_like(points)
        flow[neighbor] = points[current] - points[neighbor]
        mean = correlate(flow.reshape(h, w, 2), kernel, mode="nearest")
        return (points + mean.reshape(n, 2))[neighbor]

    def update(t, shift, side=12, initializing=False):
        neighbors = [home if t == 0 else seats[t - 1]]
        if initializing and loop and frames > 1 and t == frames - 1:
            neighbors.append(seats[0])
        if not initializing:
            if t + 1 < frames:
                neighbors.append(seats[t + 1])
            if loop and frames > 1 and t in (0, frames - 1):
                neighbors.append(seats[frames - 1 - t])
        predictions = []
        if predict_motion and side == 8 and weight:
            predictions = [predict(other, seats[t]) for other in neighbors if other is not home]
        def costs(dest):
            ids = assignment[t, dest]
            pos = points[dest]
            cost = 255 * cdist(goals[t, dest], colors[ids], "sqeuclidean")
            if edge_weight:
                cost *= importance[t, dest, None]
            for neighbor in neighbors:
                d = cdist(pos, points[neighbor[ids]]) / diagonal
                penalty = 0.4 * d if neighbor is home else d + 8 * np.square(np.square(d))
                cost += weight * (3 * 255 ** 3) * penalty
            for predicted in predictions:
                cost += (0.4 * weight * 3 * 255 ** 3 / diagonal) * cdist(pos, predicted[ids])
            return cost

        def match(cost):
            rows, cols = linear_sum_assignment(cost)
            # 等价解保留当前身份，避免重复颜色引起无收益的重排。
            if cost[rows, cols].sum() < cost.trace():
                return cols
            return None

        changed = False
        blocks = _coarse(grid) if shift is None else _tiles(grid, *shift, side)
        pending = []
        for dest in blocks:
            cost = costs(dest)
            pending.append((dest, pool.submit(match, cost) if pool else match(cost)))
        for dest, result in pending:
            cols = result.result() if pool else result
            if cols is not None:
                moved = assignment[t, dest[cols]]
                assignment[t, dest] = moved
                seats[t, moved] = dest
                changed = True
        return changed

    for t in range(frames):
        assignment[t] = home if t == 0 else assignment[t - 1]
        seats[t] = home if t == 0 else seats[t - 1]
        if coarse and n > 256:
            update(t, None, initializing=True)
        update(t, (0, 0), initializing=True)
        if n > 256:
            update(t, (6, 6), initializing=True)

    shifts = [(1, 1), (0, 1), (1, 0), (0, 0)] if n > 256 else [(0, 0)]
    idle = 0
    for step in range(sweeps):
        changed = False
        order = range(frames) if step % 2 else reversed(range(frames))
        side = 8 if step >= 2 else 12
        shift = tuple(v * (side // 2) for v in shifts[step % len(shifts)])
        for t in order:
            changed |= update(t, shift, side)
        idle = 0 if changed else idle + 1
        if idle == len(shifts):
            break
    return assignment
