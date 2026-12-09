"""Run v1.1-dev metrics in-process, including on Windows."""

import argparse
import csv
import json
from pathlib import Path
import platform
from statistics import mean, stdev
import sys
from time import perf_counter

import numpy as np
import scipy

from nailify import default_target, load_case, measure
from nailify_solver import Options, fit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark-dir", type=Path, required=True)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--source", type=Path, help="run a local case instead of the Quick suite")
    selection.add_argument("--case", help="run one synthetic development case")
    selection.add_argument("--photo-suite", type=Path, help="evaluate all JPEG source photos in this directory")
    parser.add_argument("--target", type=Path, default=default_target())
    parser.add_argument("--target-crop", choices=("center", "top"), default="center")
    parser.add_argument("--resolution", type=int, default=16)
    parser.add_argument("--frames", type=int, default=16)
    parser.add_argument("--motion-weight", type=float, default=Options.motion_weight)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--close-loop", action="store_true")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--algorithms", nargs="+",
                        choices=("stationary", "sequential-exact", "obamify-style", "initializer", "nailify",
                                 "multiscale"),
                        default=("stationary", "sequential-exact", "obamify-style", "initializer", "nailify"))
    args = parser.parse_args()
    if min(args.resolution, args.frames, args.repeats) < 1:
        parser.error("resolution, frames and repeats must be positive")
    if args.output_dir.exists():
        parser.error("choose a new output directory")
    sys.path.insert(0, str(args.benchmark_dir.resolve()))
    from benchmark import references
    from benchmark.dataset import load_manifest, select_suite, synthetic_case
    from benchmark.evaluation import Config, evaluate
    def candidate(source, targets, config, sweeps=Options.sweeps, initializer="tiled"):
        return fit(source, targets, Options(
            args.motion_weight, sweeps, config.seed, args.close_loop, initializer
        ))

    methods = {
        "stationary": references.stationary,
        "sequential-exact": references.sequential_exact,
        "obamify-style": references.obamify_style,
        "initializer": lambda s, t, c: candidate(s, t, c, 0),
        "nailify": candidate,
        "multiscale": lambda s, t, c: candidate(s, t, c, initializer="multiscale"),
    }
    if args.source or args.photo_suite:
        photos = [args.source] if args.source else sorted(
            p for p in args.photo_suite.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg"}
        )
        if not photos:
            parser.error("photo suite does not contain JPEG photos")
        cases = []
        details = {"sources": [photo.name for photo in photos], "target": args.target.name,
                   "target_crop": args.target_crop}
        for photo in photos:
            source, targets, _, indices = load_case(
                photo, args.target, args.resolution, args.frames, target_crop=args.target_crop
            )
            cases.append((f"{photo.stem}-to-{args.target.stem}", source, targets, None))
            details["target_frame_indices"] = indices
    else:
        manifest = load_manifest()
        if args.case:
            rows = [row for row in manifest if row["id"] == args.case and row["source"] == "procedural-v1"]
            if not rows:
                parser.error("choose a synthetic case ID from the benchmark manifest")
            details = {"case": args.case}
        else:
            rows = select_suite(manifest, "quick")
            details = {"suite": "quick"}
        cases = [(row["id"], *synthetic_case(row)) for row in rows]
    args.output_dir.mkdir(parents=True)
    records, summary = [], []
    for name, source, targets, reference in cases:
        for method in args.algorithms:
            runs = []
            repeats = args.repeats if method in {"nailify", "multiscale", "obamify-style"} else 1
            for seed in range(12345, 12345 + repeats):
                config = Config(seed=seed)
                start = perf_counter()
                assignment = methods[method](source, targets, config)
                elapsed = perf_counter() - start
                metrics = evaluate(source, targets, assignment, config, reference)
                extra = measure(source, targets, assignment, args.motion_weight, args.close_loop)
                runs.append({
                    "case": name, "method": method, "seed": seed, "frames": len(targets),
                    "resolution": source.shape[0], "solve_seconds": elapsed, **metrics,
                    **{key: extra[key] for key in (
                        "cumulative_mean_move_pixels", "loop_seam_mean_move_pixels", "internal_mean_cost"
                    )},
                })
            records.extend(runs)
            stats = {}
            for key, value in runs[0].items():
                if isinstance(value, (float, np.floating)):
                    samples = [float(run[key]) for run in runs]
                    stats[key] = {"mean": mean(samples), "sample_stddev": stdev(samples) if repeats > 1 else None}
            summary.append({"case": name, "method": method, "runs": repeats, "metrics": stats})
            print(f"{name} / {method}: {repeats} run(s), "
                  f"SSIM {stats['ssim']['mean']:.4f}, "
                  f"distance {stats['cumulative_mean_move_pixels']['mean']:.3f} px", flush=True)
    with (args.output_dir / "metrics.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    report = {
        "benchmark": "v1.1-dev",
        "evaluation_mode": "in-process",
        "system": platform.platform(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "motion_weight": args.motion_weight,
        "close_loop": args.close_loop,
        "details": details,
        "results": summary,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
