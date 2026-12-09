"""Encode a shared palette with browser-safe GIF delays."""
import numpy as np
from PIL import Image

def write_animation(frames, path, durations, **kwargs):
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, **kwargs)


def gif_timing(delays):
    """Quantize timestamps and drop samples that would create sub-20 ms delays."""
    boundaries = ((np.cumsum([0, *delays]) + 5) // 10).astype(int)
    end = max(2, int(boundaries[-1]))
    keep = [0]
    for index, tick in enumerate(boundaries[1:-1], 1):
        if tick - boundaries[keep[-1]] >= 2 and end - tick >= 2:
            keep.append(index)
    return keep, (10 * np.diff([*boundaries[keep], end])).tolist()


def write_gif(frames, path, delays):
    keep, gif_delays = gif_timing(delays)
    frames = [frames[index] for index in keep]
    # A shared palette avoids frame-to-frame palette shifts during the morph.
    step = max(1, len(frames) // 20)
    sample = Image.fromarray(np.concatenate([np.asarray(frame) for frame in frames[::step]]))
    palette = sample.quantize(colors=256)
    indexed = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    write_animation(indexed, path, gif_delays, loop=0, optimize=False, disposal=1)


