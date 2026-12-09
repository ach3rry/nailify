"""Encode RGB frames and millisecond delays as APNG."""
def write_animation(frames, path, durations, **kwargs):
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, **kwargs)


