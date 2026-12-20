"""按像素身份插值，用两倍采样的 Voronoi 色块填充运动间隙。

循环保留各段原时长，往返在两端各加 480 毫秒缓入缓出和 160 毫秒原图停留。
关键帧直接按排列取色，只有过渡帧使用采样平均。
"""
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree


def render(source, assignments, durations):
    h, w = source.shape[:2]
    colors = source.reshape(-1, 3)
    home = np.arange(h * w)
    points = np.column_stack(np.divmod(home, w))
    samples = np.indices((2 * h, 2 * w)).reshape(2, -1).T / 2 - 0.25

    def segment(start, end, ms, ease=False):
        count = max(1, min(24, ms // 40))
        a = points[np.argsort(start)]
        b = points[np.argsort(end)]
        for k in range(count):
            delay = (k + 1) * ms // count - k * ms // count
            if k == 0:
                yield Image.fromarray(colors[start].reshape(h, w, 3)), delay
                continue
            u = k / count
            if ease:
                u = u * u * (3 - 2 * u)
            nearest = cKDTree(a + u * (b - a)).query(samples)[1]
            mosaic = Image.fromarray(colors[nearest].reshape(2 * h, 2 * w, 3))
            yield mosaic.resize((w, h), Image.Resampling.BOX), delay

    def clip(pairs):
        images, delays = zip(*pairs)
        return list(images), list(delays)

    body = []
    for t in range(len(assignments) - 1):
        body.extend(segment(assignments[t], assignments[t + 1], durations[t]))
    first, last = assignments[0], assignments[-1]
    laugh = body + list(segment(last, first, durations[-1]))
    still = (Image.fromarray(source), 160)
    trip = [still, *segment(home, first, 480, True), *body,
            *segment(last, last, durations[-1]), *segment(last, home, 480, True), still]
    return {"laugh": clip(laugh), "roundtrip": clip(trip)}
