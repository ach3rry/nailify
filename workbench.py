"""Local experiment storage and execution for the CLI and web application."""
import argparse
import csv
import hashlib
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import numpy as np
from PIL import Image

from exporters.gif import write_gif
from nailify import load_case, measure

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PIN = "bd4912de0ed5ec08ee0349cef165efb8861185d6"
DEFAULT = {"source": "sunflower", "target": "nailong-laugh", "solver": "multiscale",
           "animation": "soft", "side": 32, "frames": 8, "crop": "top", "seed": 12345,
           "motion_weight": 0.1, "sweeps": 8, "close_loop": True}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_json(path, value):
    temp = path.with_suffix("." + uuid4().hex + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf8")
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def assets(kind):
    return {p.parent.name: p for p in sorted((DATA / kind).glob("*/original.*")) if p.is_file()}


def plugins(kind):
    return {p.stem: p for p in sorted((ROOT / kind).glob("*.py")) if not p.name.startswith("_")}


def plugin(kind, name):
    path = plugins(kind)[name]
    spec = importlib.util.spec_from_file_location(kind + "_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def runs():
    paths = sorted((DATA / "sources").glob("*/*/*/run.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    return {p.parent.relative_to(DATA).as_posix(): read(p) for p in paths}


def revision(path):
    try:
        return subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"],
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def official(source, targets, assignment, seed):
    default = ROOT / ".benchmark/upstream"
    if not default.exists():
        default = ROOT / ".benchmark" / ("sm1leyK-nailify-benchmark-" + PIN[:7])
    folder = Path(os.environ.get("NAILIFY_BENCHMARK", default)).resolve()
    if not (folder / "benchmark/evaluation.py").is_file():
        raise ValueError("未找到 benchmark，请按 README 配置 NAILIFY_BENCHMARK，再点击重新评测。")
    commit = revision(folder) if (folder / ".git").exists() else None
    # Hash the scoring package so a modified checkout or archive is distinguishable.
    signature = hashlib.sha256()
    for path in sorted((folder / "benchmark").rglob("*.py")):
        signature.update(path.relative_to(folder).as_posix().encode() + bytes.fromhex(digest(path)))
    sys.path.insert(0, str(folder))
    try:
        evaluation = importlib.import_module("benchmark.evaluation")
        if Path(evaluation.__file__).resolve().parent != folder / "benchmark":
            raise ValueError("benchmark 路径已变更，请重启工作台。")
        scores = evaluation.evaluate(source, targets, assignment, evaluation.Config(seed=seed))
    finally:
        sys.path.pop(0)
    return scores, {"commit": commit, "expected_commit": PIN, "package_sha256": signature.hexdigest()}


def export_clips(clips, directory, shape):
    info = {}
    with TemporaryDirectory(dir=directory) as tmp:
        for name in ("laugh", "roundtrip"):
            frames, delays = clips[name]
            if (not len(frames) or len(frames) != len(delays)
                    or any(not isinstance(f, Image.Image) or f.mode != "RGB" or f.size != shape for f in frames)
                    or any(not isinstance(d, (int, np.integer)) or d <= 0 for d in delays)):
                raise ValueError(f"{name} 帧格式、尺寸或时长无效")
            path = Path(tmp) / (name + ".gif")
            write_gif(frames, path, delays)
            with Image.open(path) as image:
                timing = []
                for i in range(image.n_frames):
                    image.seek(i)
                    timing.append(image.info["duration"])
            info[name] = dict(bytes=path.stat().st_size, frames=len(timing), duration_ms=sum(timing),
                              min_delay_ms=min(timing))
        for path in Path(tmp).iterdir():
            path.replace(directory / path.name)
    return info


def execute(config, action="all", parent=None, notify=lambda stage: None):
    if action not in {"all", "solve", "render", "evaluate"}:
        raise ValueError("无效操作")
    prior = runs()[parent] if parent else None
    if action in {"render", "evaluate"} and not prior:
        raise ValueError("请先选择已保存排列的实验")
    if prior:
        config = prior["config"] | ({"animation": config["animation"]} if action == "render" else {})
    c = DEFAULT | config
    src, tgt = assets("sources")[c["source"]], assets("targets")[c["target"]]
    solver = plugins("solvers")[c["solver"]]
    animation = plugins("animations")[c["animation"]]
    if c["frames"] < 1 or c["side"] < 0 or c["crop"] not in ("top", "center"):
        raise ValueError("请检查尺寸、帧数和裁剪方式")
    source, targets, durations, indices = load_case(src, tgt, c["side"] or None, c["frames"], target_crop=c["crop"])
    fingerprint = {"source": digest(src), "target": digest(tgt)}
    if prior and fingerprint != prior["inputs"]:
        raise ValueError("素材内容已变化，请新建求解实验")
    if action == "evaluate":
        directory = DATA / parent
        record = prior.copy()
    else:
        label = f"{c['target']}__{c['side'] or 'native'}__{c['frames']}f__{uuid4().hex[:10]}"
        directory = src.parent / (c["solver"] + "__" + c["animation"]) / label
        directory.mkdir(parents=True)
        record = dict(config=c, inputs=fingerprint, target_frame_indices=indices, durations_ms=durations,
                      width=source.shape[1], height=source.shape[0], created=datetime.now(timezone.utc).isoformat(),
                      nailify_commit=revision(ROOT), solver_sha256=prior["solver_sha256"] if prior else digest(solver),
                      animation_sha256=digest(animation), exporter_sha256=digest(ROOT / "exporters/gif.py"),
                      parent=parent)
    key = directory.relative_to(DATA).as_posix()
    save_json(directory / "run.json", record | {"status": "running"})
    try:
        path = directory / "assignments.npy"
        if action in {"all", "solve"}:
            notify("求解")
            start = perf_counter()
            options = {k: c[k] for k in ("motion_weight", "sweeps", "seed", "close_loop")}
            assignment = np.asarray(plugin("solvers", c["solver"]).solve(source, targets, options))
            record["solve_seconds"] = perf_counter() - start
            n = source.shape[0] * source.shape[1]
            if (assignment.shape != (len(targets), n) or assignment.dtype.kind not in "iu"
                    or not np.all(np.sort(assignment, axis=1) == np.arange(n))):
                raise ValueError("求解器必须为每个目标帧返回完整的整数像素排列")
            np.save(path, assignment, allow_pickle=False)
        else:
            if action == "render":
                shutil.copyfile(DATA / parent / "assignments.npy", path)
                record["solve_seconds"] = prior["solve_seconds"]
            assignment = np.load(path, allow_pickle=False)
        record["assignment_sha256"] = digest(path)
        if action in {"all", "render"}:
            notify("渲染")
            start = perf_counter()
            clips = plugin("animations", c["animation"]).render(source, assignment, durations)
            record["render_seconds"] = perf_counter() - start
            notify("导出")
            start = perf_counter()
            record["output"] = export_clips(clips, directory, (source.shape[1], source.shape[0]))
            record["export_seconds"] = perf_counter() - start
        if action in {"all", "evaluate"}:
            notify("评测")
            scores, record["benchmark"] = official(source, targets, assignment, c["seed"])
            scores = measure(source, targets, assignment, c["motion_weight"], c["close_loop"]) | scores
            save_json(directory / "metrics.json", scores)
        record["status"] = "完成"
        record.pop("error", None)
    except Exception as exc:
        record.update(status="失败", error=str(exc))
        raise
    finally:
        save_json(directory / "run.json", record)
        summarize()
    return key


def summarize():
    rows, groups = [], defaultdict(lambda: defaultdict(dict))
    for key, r in runs().items():
        path = DATA / key / "metrics.json"
        if not path.exists() or not r.get("benchmark"):
            continue
        c, m = r["config"], read(path)
        condition = {k: c[k] for k in ("target", "side", "crop", "frames", "seed", "motion_weight", "sweeps", "close_loop")}
        condition["target_sha256"] = r["inputs"]["target"]
        condition["benchmark_sha256"] = r["benchmark"]["package_sha256"]
        group = json.dumps(condition, sort_keys=True)
        scores = {k: m[k] for k in ("ssim", "rgb_mse", "gmsd", "objective", "cumulative_mean_move_pixels")}
        scores["solve_seconds"] = r["solve_seconds"]
        rows.append(dict(run=key, source=c["source"], solver=c["solver"], animation=c["animation"], **condition, **scores))
        method = (c["solver"], r["solver_sha256"])
        groups[group][method].setdefault((c["source"], r["inputs"]["source"]), scores)
    averages = []
    for group, methods in groups.items():
        common = set.intersection(*(set(items) for items in methods.values()))
        for (solver, sha), items in methods.items():
            averages.append(dict(solver=solver, solver_sha256=sha, **json.loads(group), samples=len(common),
                                 **{k: mean(items[s][k] for s in common) if common else None for k in next(iter(items.values()))}))
    folder = DATA / "summaries"
    folder.mkdir(parents=True, exist_ok=True)
    for name, records in (("per_case", rows), ("averages", averages)):
        target = folder / (name + ".csv")
        temp = target.with_suffix("." + uuid4().hex + ".tmp")
        with temp.open("w", newline="", encoding="utf-8-sig") as f:
            if records:
                w = csv.DictWriter(f, fieldnames=records[0])
                w.writeheader()
                w.writerows(records)
        temp.replace(target)
    return averages


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["all", "solve", "render", "evaluate"], default="all", nargs="?")
    parser.add_argument("--parent", help="data-relative run key for render/evaluate")
    for key, value in DEFAULT.items():
        if isinstance(value, bool):
            parser.add_argument("--" + key, action=argparse.BooleanOptionalAction, default=value)
        else:
            parser.add_argument("--" + key, default=value, type=type(value))
    args = vars(parser.parse_args())
    print(execute(args, args.pop("action"), args.pop("parent"), lambda s: print(s, flush=True)))

