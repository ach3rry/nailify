"""Fit a photo to a GIF, evaluate the fit, and export a local preview."""

import argparse
import json
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageOps

from nailify_preview import export
from nailify_solver import COLOR_SCALE, Options, fit


def default_target():
    legacy = Path(__file__).parent / "data/targets/naiwa-square/original.gif"
    return legacy if legacy.exists() else Path(__file__).parent / "data/targets/nailong-laugh/original.gif"


def preprocess(image, side, *, centering=(0.5, 0.5)):
    rgba = ImageOps.exif_transpose(image).convert("RGBA")
    white = Image.new("RGBA", rgba.size, "white")
    rgb = Image.alpha_composite(white, rgba).convert("RGB")
    size = (side, side) if isinstance(side, int) else side
    return np.asarray(ImageOps.fit(rgb, size, Image.Resampling.LANCZOS, centering=centering))


def load_case(source_path, target_path, side, frames, *, target_crop="center"):
    target_centering = (0.5, 0.0) if target_crop == "top" else (0.5, 0.5)
    with Image.open(source_path) as image:
        if side is None:
            with Image.open(target_path) as target:
                side = ImageOps.exif_transpose(target).size
        source = preprocess(image, side)
    with Image.open(target_path) as image:
        count = getattr(image, "n_frames", 1)
        if frames > count:
            raise ValueError(f"target has {count} frames, requested {frames}")
        indices = [0] if frames == 1 else [i * (count - 1) // (frames - 1) for i in range(frames)]
        targets = []
        timings = []
        selected = set(indices)
        for i in range(count):
            image.seek(i)
            timings.append(max(10, image.info.get("duration") or 50))
            if i in selected:
                targets.append(preprocess(image, side, centering=target_centering))
    durations = [sum(timings[a:b]) for a, b in zip(indices, indices[1:] + [count])]
    return source, np.stack(targets), durations, indices


def trajectory(assignments, width):
    return np.stack(np.divmod(np.argsort(assignments, axis=1), width), axis=-1)


def measure(source, targets, assignments, motion_weight, close_loop=False):
    height, width = source.shape[:2]
    count = height * width
    expected = np.arange(count)
    if not np.all(np.sort(assignments, axis=1) == expected):
        raise ValueError("solver did not return complete source permutations")
    positions = trajectory(np.vstack((expected, assignments)), width)
    displacement = np.linalg.norm(np.diff(positions, axis=0), axis=-1)
    output = source.reshape(-1, 3)[assignments].reshape(targets.shape)
    error = output.astype(float) - targets
    mse = float(np.mean(error ** 2))
    distance = float(displacement.sum(axis=0).mean())
    seam = float(np.linalg.norm(positions[-1] - positions[1], axis=-1).mean())
    return {
        "pixel_conservation": True,
        "rgb_mse": mse,
        "initial_mean_move_pixels": float(displacement[0].mean()),
        "interframe_mean_move_pixels": float(displacement[1:].mean()) if len(targets) > 1 else None,
        "cumulative_mean_move_pixels": distance,
        "loop_seam_mean_move_pixels": seam,
        "internal_mean_cost": 3 * mse / COLOR_SCALE
        + motion_weight * (distance + seam * close_loop) / (len(targets) * np.hypot(height, width)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--target", type=Path, default=default_target())
    parser.add_argument("--target-crop", choices=("center", "top"), default="center",
                        help="vertical alignment when cropping the target to a square")
    parser.add_argument("--resolution", type=int, default=32)
    parser.add_argument("--target-native", action="store_true",
                        help="use the target's full native canvas and crop the source to its aspect ratio")
    parser.add_argument("--frames", type=int, default=16)
    parser.add_argument("--motion-weight", type=float, default=Options.motion_weight)
    parser.add_argument("--sweeps", type=int, default=Options.sweeps)
    parser.add_argument("--initializer", choices=("tiled", "multiscale"), default=Options.initializer)
    parser.add_argument("--seed", type=int, default=Options.seed)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--compare", action="store_true", help="also measure the initializer alone")
    parser.add_argument("--close-loop", action="store_true", help="also penalize last-to-first motion")
    parser.add_argument("--gif-motion", choices=("flow", "soft"), default="flow")
    args = parser.parse_args()
    if min(args.resolution, args.frames) < 1:
        parser.error("resolution and frame count must be positive")
    if args.output_dir.exists():
        parser.error("choose a new output directory")
    if args.target_native and args.target_crop != "center":
        parser.error("--target-native keeps the full target canvas and cannot be combined with --target-crop top")
    source, targets, durations, indices = load_case(
        args.source, args.target, None if args.target_native else args.resolution, args.frames,
        target_crop=args.target_crop,
    )
    options = Options(args.motion_weight, args.sweeps, args.seed, args.close_loop, args.initializer)
    start = perf_counter()
    assignments = fit(source, targets, options)
    elapsed = perf_counter() - start
    results = {
        "source": args.source.name,
        "target": args.target.name,
        "target_crop": "none" if args.target_native else args.target_crop,
        "resolution": [source.shape[1], source.shape[0]] if args.target_native else args.resolution,
        "gif_motion": args.gif_motion,
        "target_frame_indices": indices,
        "durations_ms": durations,
        "options": vars(options),
        "refined": measure(source, targets, assignments, args.motion_weight, args.close_loop)
        | {"solve_seconds": elapsed},
    }
    if args.compare:
        start = perf_counter()
        baseline = fit(source, targets, replace(options, sweeps=0))
        elapsed = perf_counter() - start
        results["initializer"] = measure(source, targets, baseline, args.motion_weight, args.close_loop) | {
            "solve_seconds": elapsed
        }
    args.output_dir.mkdir(parents=True)
    np.save(args.output_dir / "assignments.npy", assignments)
    export(source, assignments, durations, args.output_dir, gif_motion=args.gif_motion)
    report = json.dumps(results, indent=2, ensure_ascii=False)
    args.output_dir.joinpath("metrics.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
