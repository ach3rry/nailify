"""按像素身份沿平滑曲线移动，用距离加权软化 Voronoi 色块边界。

动作按原时间轴每 20 毫秒采样，往返两端各加 1800 毫秒变形及 160 毫秒停留。
只在渲染时混色，求解器的排列保持不变。
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree


def render(source, assignments, durations):
    h, w = source.shape[:2]
    colors = source.reshape(-1, 3)
    home = np.arange(h * w)
    points = np.column_stack(np.divmod(home, w))
    seats = points[np.argsort(assignments, axis=1)]
    times = np.cumsum([0, *durations], dtype=np.int64)
    total = int(times[-1])

    def paint(position):
        if len(home) == 1:
            return Image.fromarray(source)
        distances, ids = cKDTree(position).query(points, k=min(9, len(home)))
        # 最远样本的权重降至零，近邻集合变化时不会突然切换颜色。
        inverse = 1 / np.maximum(distances, 1e-8)
        if len(home) > 8:
            inverse -= inverse[:, -1:].copy()
        weights = inverse ** 2
        weights[weights[:, 0] == 0] = 1
        rgb = np.einsum("ij,ijk->ik", weights, colors[ids]) / weights.sum(axis=1, keepdims=True)
        return Image.fromarray(np.rint(rgb).astype(np.uint8).reshape(h, w, 3))

    def action(loop):
        # 循环在接头两侧补相邻帧，往返在两端补静止帧，使速度平滑衔接。
        before = seats[-1] if loop else seats[0]
        after = seats[0] if loop else seats[-1]
        following = seats[1 % len(seats)] if loop else after
        curve = PchipInterpolator(
            [-int(durations[-1]), *times, total + int(durations[0])],
            np.stack([before, *seats, after, following]), axis=0)
        count = max(1, total // 20)
        def sample(k):
            t = k * total // count
            frame = paint(curve(t))
            if 0 < t < total - 7:
                # 在同一条轨迹上取短曝光，减少快速运动时的亮度突变。
                edges = Image.blend(paint(curve(t - 7)), paint(curve(t + 7)), 0.5)
                frame = Image.blend(frame, edges, 0.5)
            return frame, (k + 1) * total // count - t

        return pool.map(sample, range(count))

    def travel(start, end):
        def sample(k):
            u = k / 90
            return paint(start + u * u * (3 - 2 * u) * (end - start)), 20

        return pool.map(sample, range(90))

    def clip(pairs):
        images, delays = zip(*pairs)
        return list(images), list(delays)

    still = (Image.fromarray(source), 160)
    with ThreadPoolExecutor(max_workers=6) as pool:
        trip = [still, *travel(points, seats[0]), *action(False),
                *travel(seats[-1], points), still]
        return {"laugh": clip(action(True)), "roundtrip": clip(trip)}
