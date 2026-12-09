"""Loopback-only Flask application for Nailify experiments."""
import ast
import csv
import json
from itertools import islice
import os
import re
import secrets
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if (ROOT / ".nailify-deps").is_dir():
    sys.path.insert(0, str(ROOT / ".nailify-deps"))
from flask import Flask, abort, flash, redirect, render_template, request, send_file, session, url_for
from PIL import Image
import numpy as np
import workbench as wb

app = Flask(__name__)
app.config.update(SECRET_KEY=secrets.token_hex(32), MAX_CONTENT_LENGTH=64 * 1024 ** 2,
                  TRUSTED_HOSTS=["127.0.0.1", "localhost"])
worker = ThreadPoolExecutor(max_workers=1)
jobs = {}


@app.before_request
def validate_request():
    session.setdefault("token", secrets.token_urlsafe(24))
    if request.method == "POST" and not secrets.compare_digest(request.form.get("token", ""), session["token"]):
        abort(403)


@app.get("/")
def index():
    records = wb.runs()
    selected = request.args.get("source", "")
    items = []
    for key, r in records.items():
        if selected and r["config"]["source"] != selected:
            continue
        folder = wb.DATA / key
        items.append((key, r, wb.read(folder / "metrics.json") if (folder / "metrics.json").exists() else {}))
    summary = wb.DATA / "summaries/averages.csv"
    averages = []
    if summary.exists():
        with summary.open(encoding="utf-8-sig", newline="") as f:
            averages = list(csv.DictReader(f))
    return render_template("index.html", sources=wb.assets("sources"), targets=wb.assets("targets"),
                           solvers=wb.plugins("solvers"), animations=wb.plugins("animations"),
                           items=items, averages=averages, selected=selected, jobs=list(jobs.items())[::-1],
                           parents=[k for k in records if (wb.DATA/k/"assignments.npy").is_file()])


@app.get("/files/<path:name>")
def media(name):
    path = (wb.DATA / name).resolve()
    if not path.is_relative_to(wb.DATA.resolve()) or not path.is_file() or path.suffix.lower() not in {
            ".gif", ".jpg", ".jpeg", ".png", ".webp", ".json", ".csv", ".npy"}:
        abort(404)
    return send_file(path, conditional=True)


@app.get("/view/<path:name>")
def viewer(name):
    path = (wb.DATA / name).resolve()
    if not path.is_relative_to(wb.DATA.resolve()) or not path.is_file():
        abort(404)
    page = max(1, request.args.get("page", 1, type=int))
    frame = max(1, request.args.get("frame", 1, type=int))
    size = 50
    info = dict(name=name, page=page, frame=frame, more=False)
    if path.suffix == ".json":
        info["document"] = json.dumps(wb.read(path), indent=2, ensure_ascii=False)
    elif path.suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            info["columns"] = next(reader, [])
            rows = list(islice(reader, (page-1)*size, page*size+1))
            info.update(rows=rows[:size], more=len(rows)>size)
    elif path.suffix == ".npy":
        arr = np.load(path, mmap_mode="r", allow_pickle=False)
        if arr.ndim != 2 or frame > len(arr) or (page-1)*size >= arr.shape[1]:
            abort(404)
        offset = (page-1)*size
        info.update(shape=arr.shape, dtype=str(arr.dtype), more=page*size<arr.shape[1],
                    columns=["目标位置编号", "对应原图像素编号"],
                    rows=enumerate(arr[frame-1, offset:offset+size], offset))
    else:
        abort(404)
    return render_template("viewer.html", **info)


@app.get("/tasks")
def task_panel():
    return render_template("tasks.html", jobs=list(jobs.items())[::-1])


def validate_code(path, kind):
    text = path.read_text(encoding="utf-8-sig")
    tree = ast.parse(text)
    compile(tree, str(path), "exec")
    if not ast.get_docstring(tree):
        raise ValueError("文件头部需要用模块文档字符串说明算法思路")
    function, names = ("solve", ["source", "targets", "config"]) if kind == "solvers" else (
        "render", ["source", "assignments", "durations"])
    definitions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function]
    if len(definitions) != 1:
        raise ValueError("缺少唯一入口 " + function)
    args = definitions[0].args
    if ([a.arg for a in args.args] != names or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg):
        raise ValueError(f"入口格式应为 {function}({', '.join(names)})")
    forbidden = {"solvers", "animations", "nailify_solver", "nailify_preview", "workbench"}
    for n in ast.walk(tree):
        imports = [a.name for a in n.names] if isinstance(n, ast.Import) else []
        if isinstance(n, ast.ImportFrom):
            if n.level:
                raise ValueError("算法应由单个 Python 文件实现")
            imports = [n.module or ""]
        if any(i.split(".")[0] in forbidden for i in imports):
            raise ValueError("请将算法实现完整放在上传的单个文件中")


@app.post("/upload/<kind>")
def upload(kind):
    if kind not in {"sources", "targets", "solvers", "animations"}:
        abort(404)
    try:
        file = request.files["file"]
        name = request.form["name"].strip()
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name) or name in {"con", "prn", "aux", "nul", *["com"+str(i) for i in range(1,10)], *["lpt"+str(i) for i in range(1,10)]}:
            raise ValueError("标识须以小写字母开头，最多 48 位，可含数字、下划线和连字符，请避开系统保留名")
        code = kind in ("solvers", "animations")
        base = wb.ROOT / kind if code else wb.DATA / kind
        with TemporaryDirectory(dir=base) as tmp:
            path = Path(tmp) / "upload"
            file.save(path)
            if code:
                if Path(file.filename).suffix.lower() != ".py" or request.form.get("trusted") != "yes":
                    raise ValueError("请上传可信的 .py 文件并确认来源")
                validate_code(path, kind)
                dest = base / (name + ".py")
                with dest.open("xb") as f:
                    f.write(path.read_bytes())
            else:
                with Image.open(path) as img:
                    ext = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "GIF": ".gif"}.get(img.format)
                    if not ext or (kind == "targets" and (img.format != "GIF" or img.n_frames < 2)):
                        raise ValueError("目标需要动态 GIF，原图支持 PNG/JPEG/WebP/GIF")
                    if kind == "sources" and getattr(img, "n_frames", 1) != 1:
                        raise ValueError("原图需要单帧图片")
                    for i in range(getattr(img, "n_frames", 1)):
                        img.seek(i)
                        img.load()
                staged = Path(tmp) / "asset"
                staged.mkdir()
                path.rename(staged / ("original" + ext))
                dest = base / name
                if dest.exists():
                    raise FileExistsError(name)
                staged.rename(dest)
        flash("已添加 " + name)
    except FileExistsError:
        flash("标识已存在，请使用新名称")
    except (ValueError, OSError, SyntaxError, KeyError) as exc:
        flash("上传失败 · " + str(exc))
    return redirect(url_for("index") + "#assets")


@app.post("/run")
def start():
    action = request.form["action"]
    if action not in {"solve", "render", "evaluate", "all"}:
        abort(400)
    try:
        config = {k: type(v)(request.form.get(k, v)) for k, v in wb.DEFAULT.items()}
        config["close_loop"] = request.form.get("close_loop") == "on"
        parent = request.form.get("parent") if action in ("render", "evaluate") else None
        if action in ("render", "evaluate") and parent not in wb.runs():
            raise ValueError("请先选择一份已保存的排列")
    except ValueError as exc:
        flash(str(exc))
        return redirect(url_for("index") + "#run")
    task = uuid4().hex[:10]
    phases = {"all": ["求解", "渲染", "导出", "评测"], "solve": ["求解"],
              "render": ["渲染", "导出"], "evaluate": ["评测"]}
    jobs[task] = dict(steps=["排队", *phases[action], "完成"], current="排队", error="", result="")
    def advance(stage, **details):
        jobs[task] = jobs[task] | {"current": stage} | details
    def run():
        try:
            key = wb.execute(config, action, parent, advance)
            advance("完成", result=key)
        except Exception as exc:
            advance(jobs[task]["current"], error=str(exc) or type(exc).__name__)
    worker.submit(run)
    return redirect(url_for("index") + "#run")


if __name__ == "__main__":
    wb.summarize()
    app.run(host="127.0.0.1", port=int(os.environ.get("NAILIFY_PORT", 5051)), debug=False)

