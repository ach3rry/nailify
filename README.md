# Nailify

## 本地实验工作台

在项目目录执行以下命令，然后打开 <http://127.0.0.1:5051/>。推荐 Python 3.11–3.13。网页只监听本机。首次打开即可查看向日葵示例的两份 GIF、像素排列和评测结果。

```sh
python -m pip install -r requirements.txt
python web/app.py
```

点击「运行实验」可选原图、目标、求解器、动画及参数。新实验可单独求解或运行全部阶段。有排列后，在「已有排列」选择实验，再选择动画并点击「用所选排列渲染」，会保存一个新的组合目录。「重新评测」会更新选中实验的评测和汇总。队列一次执行一个任务，刷新任务状态可看进度。运行期间请保持服务开启。网页与命令行使用同一套实验流程。

### 安装评测依赖

正式评测使用组员维护的 [benchmark](https://github.com/sm1leyK/nailify-benchmark)，本项目记录评分代码的独立版本。初次安装时在 PowerShell 执行以下命令。如果已有副本，直接把环境变量指向包含 `benchmark/evaluation.py` 的目录，并在同一终端启动工作台。

```powershell
git clone https://github.com/sm1leyK/nailify-benchmark.git .benchmark/upstream
git -C .benchmark/upstream checkout --detach bd4912de0ed5ec08ee0349cef165efb8861185d6
$env:NAILIFY_BENCHMARK = (Resolve-Path .benchmark/upstream).Path
python web/app.py
```

评测缺少 benchmark 时，此前求好的 NPY 和导出的 GIF 仍可用。配置路径并重启后可选择原实验重新评测。记录包含评分包摘要和可读取的 Git 提交号，使用无 Git 元数据的归档时提交号为 null。

### 目录与复现实例

- `solvers/`、`animations/`、`exporters/` 分别放求解器、动画和文件编码器。每种算法独占一个 Python 文件。接口、格式、上传步骤见 [算法上传规范](ALGORITHMS.md)。
- `web/` 存放 Flask 后端、模板和样式。`workbench.py` 实现分阶段运行、实验记录和汇总，也可从命令行运行。
- `data/sources/<原图>/original.*` 与 `data/targets/<目标>/original.gif` 保存输入。原图目录下的 `<求解器>__<动画>/<目标>__<边长或native>__<帧数>f__<编号>/` 保存每次实验。编号区分同参数重复运行。
- 完整实验内有 `assignments.npy`、纯笑动作 `laugh.gif`、每轮回原图的 `roundtrip.gif`、`metrics.json` 和 `run.json`。记录含像素尺寸、取样帧号、时长、参数、素材与算法摘要、各阶段耗时。仅求解或仅渲染的实验可随后单独评测。
- `data/summaries/per_case.csv` 保存已评测实验，`averages.csv` 按目标、裁剪、尺寸、目标帧数、种子、优化参数和评分包分组。每组取参与求解器的共同样例，同一算法版本、同一原图保留最新一份已评测结果，避免重复渲染改变均分。

仓库示例使用 [Don McCulley 的向日葵照片（CC0）](https://commons.wikimedia.org/wiki/File:Sunflower_Public_Domain.jpg)，以及组内提供的 `e94c105494eef01fe3ee53dea6fe9925bd317d73.gif`（保存为 `data/targets/nailong-laugh/original.gif`）。据组员说明，该 GIF 来自允许公开转载和修改的表情包站，标注为 AI 生成。原始出处和权利归属未能独立核实，本项目按组内决定用于演示。输入均保留原文件，示例实验使用 32×32、8 个目标帧、上方取景以及居中裁剪的向日葵。复现命令如下，每次运行会得到新的实验目录。

```sh
python workbench.py all
python workbench.py solve --solver tiled --side 64 --frames 16
python workbench.py render --parent <上一步输出的实验路径> --animation flow
python workbench.py evaluate --parent <要评测的实验路径>
```

原生尺寸使用 `--side 0`。向日葵全帧柔和版本使用 `--side 0 --frames 86 --animation soft`；连续轨迹版本使用 `--side 0 --frames 16 --animation flow`。两者默认使用多尺度求解。其余本地素材和实验输出已列入 Git 忽略规则。分享新增算法时提交算法文件与必要的依赖更新。

## 原有命令行与历史实验

给定一张静态照片和一段目标 GIF，每一帧重新排布同一批 RGB 像素，使它们尽量拼成目标画面，同时减少从原图到第一帧及后续帧之间的移动。默认目标是工作区里的正方形奶龙 GIF。

## 本地运行

使用 Python 3.10 或更新版本。

```sh
python -m pip install -r requirements.txt
python nailify.py photo.jpg --output-dir results/example --compare
```

默认使用 32×32 网格，从 64 帧奶龙 GIF 等距抽取 16 帧，并把每段的原始播放时长保留在输出里。用 `--frames 64` 保留完整动作，用 `--target path.gif` 指定其他模板，用 `--close-loop` 把末帧回到首帧的移动也加入局部优化。输入照片会经方向校正、白底合成、居中裁方再缩放，像素守恒以这个工作网格为准。

竖版目标用 `--target-crop top` 可保留画面上方，只裁掉底部。

向日葵演示使用 `--target-native` 时，保留目标的完整画布，源照片按目标比例居中裁剪再缩放，裁剪过程不加补边。两种笑动作的演示分别运行 `--frames 86 --gif-motion soft`（完整目标帧，柔和衔接）和 `--frames 16 --gif-motion flow`（从同一 GIF 均匀选取 16 个目标帧，连续轨迹和弱排斥）。

- 打开 `demo.html` 并排对比两种播放方式。左边在相邻关键帧之间短暂混合整幅画面，右边在笑动作的每对相邻关键帧之间加入 Voronoi 物理模拟。两版共用开场 `intro.png`，随后分别播放 `laugh-soft.png` 和 `laugh-flow.png`。`laugh.png` 保存原始关键帧。
- `laugh.gif` 使用逐帧模拟循环播放笑动作。`roundtrip.gif` 使用同样的模拟播放原图 → 像素滑成奶龙 → 播放笑动作 → 像素滑回原图。
- 显示用的中间帧允许像素短暂重叠。目标帧的准确 RGB 可以在无损 APNG 的关键帧或 `assignments.npy` 中验证。GIF 调色板可能改变 RGB。

开场和回原图的过渡参考 [Obamify 粒子模拟](https://github.com/Spu7Nix/obamify/blob/main/src/app/morph_sim.rs) 和它的 [Voronoi 着色](https://github.com/Spu7Nix/obamify/blob/main/src/shaders/shade.wgsl)。Nailify 逐对计算距离小于 0.95 格的近邻之间的排斥和速度趋同，同时将每个像素吸引到求解得到的目标格。渲染用最近种子的原色填充 Voronoi 单元，四点采样平滑单元边缘，收尾回到精确排列。演示轨迹可能弯曲，实验中的距离仍按相邻求解关键帧的位置计算。

笑动作的细分帧用连续速度的三次插值和较弱的近邻排斥。单独循环笑动作时，末帧到首帧的过渡至少为 140 毫秒。往返 GIF 保留原笑动作的时长。

GIF 导出按整段时间线取整，并跳过会产生小于 20 毫秒延时的补帧，避免浏览器把 10 毫秒的帧按 100 毫秒播放。APNG 保留完整采样。
- `metrics.json` 记录求解时间、RGB MSE、位移、循环接缝和参数。累计位移从原图算到最后一个目标帧，额外的演示过渡帧及循环接缝单独处理。

## 优化目标

每个目标帧使用行优先展开的完整排列，`assignments[t, j]` 是目标位置 `j` 使用的源像素编号。求解器最小化以下两项之和。

- 每帧输出与目标的 RGB 平方误差之和，每像素除以 `3 × 255²`。
- 每个源像素沿完整目标序列走过的欧氏距离之和，除以网格对角线长度，再乘 `--motion-weight`。默认权重 0.10。启用 `--close-loop` 时再计一次尾首距离。

初始化逐帧进行，以前一帧的像素位置为移动起点。至多 1024 个像素时求解全图线性分配。较大网格用 16×16 分块及偏移 8 格的第二组分块，每次在块内求解线性分配。第二组分块允许跨越第一组分块边界，单个代价矩阵最多 256×256。局部改进交替向前、向后扫描，每帧尝试不同空间半径和全局随机交换。一次批量提交中，交换对互不共享像素。每次交换都根据当前帧的色差及前后两段运动判断，最多扫描 8 轮，或连续两轮没有接受任何交换时停止。

整段动画采用近似求解。配色偏离目标时，固定像素集合会限制能达到的画面质量。比较不同分辨率或帧数时，需同时报告该设置以及对角线归一化位移。

可用 `--initializer multiscale` 测试大网格的多尺度初始化。它在不超过 1024 个粗网格单元上做全图匹配，用全分辨率的颜色和位移代价决定是否采用该粗排布，再运行现有的错位分块匹配。默认 `tiled` 可用作对照。

## 复现对照

评分基于小组的 [Nailify Benchmark v1.1-dev](https://github.com/sm1leyK/nailify-benchmark/tree/v1.1-dev)，采集版本为 `bd4912de0ed5ec08ee0349cef165efb8861185d6`。从 Nailify 目录执行：

```sh
git clone --branch v1.1-dev --depth 1 https://github.com/sm1leyK/nailify-benchmark.git .benchmark/upstream
python evaluate_nailify.py --benchmark-dir .benchmark/upstream --output-dir results/quick
python evaluate_nailify.py --benchmark-dir .benchmark/upstream --source .benchmark/upstream/data/development/media/cat.jpg --output-dir results/cat-eval
python nailify.py .benchmark/upstream/data/development/media/cat.jpg --frames 64 --close-loop --output-dir results/cat-full-32
```

`evaluate_nailify.py` 使用未改动的 benchmark 评分函数，比较静止、Obamify-style、Sequential Exact、仅初始化，以及加入跨帧交换后的实现。随机方法默认使用三个种子，输出逐次 CSV 和每个实例的均值及样本标准差。这个入口在当前进程计时，适合 Windows 的开发对照。正式评测使用 benchmark 在 macOS 或 Linux 上的原生入口。

要在同一组照片上比较原分块和多尺度初始化，可从项目目录运行以下 PowerShell 命令。两组都启用跨帧交换。

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python evaluate_nailify.py --benchmark-dir .benchmark/upstream --photo-suite .benchmark/upstream/data/development/media --target data/targets/nailong-laugh/original.gif --target-crop top --resolution 64 --frames 16 --repeats 3 --close-loop --algorithms nailify multiscale --output-dir results/initializer-photo-suite
```

```sh
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
cd .benchmark/upstream
python -m pip install -r requirements.txt
python -m benchmark --suite quick --algorithm nailify_solver:solve --repeats 3 --output-dir results/nailify
python -m benchmark --suite quick --algorithm nailify_solver:sequential --output-dir results/ablation
```

### 首轮开发结果

在 Windows 和 Python 3.13 上，用 benchmark 的猫照片拟合奶龙 GIF，网格 16×16，取 16 帧。表中各距离为预处理网格上每个源像素的平均累计欧氏路程。

| 方法 | SSIM | 累计路程（像素） |
| --- | ---: | ---: |
| Stationary | 0.1476 | 0.000 |
| Sequential Exact | 0.7545 | 22.557 |
| Obamify-style（3 次均值） | 0.7428 | 28.806 |
| 仅初始化 | 0.7420 | 6.973 |
| 跨帧交换（3 次均值） | 0.7419 | 6.936 |

同一实例上，权重 0.03、0.10、0.30 的单次 SSIM 分别约为 0.759、0.742、0.667，累计路程约为 10.41、6.93、4.16 像素。可用本地实例命令加 `--algorithms nailify --repeats 1 --motion-weight <权重>` 重跑，每档选择新目录。合成复合运动可用 `--case development-compound-00` 对照。

Quick 的六个合成实例中，八轮交换几乎没有改善初始化结果。颜色不匹配实例的 Nailify RGB MSE 为 5461.33。64×64 的 64 帧猫照片实验中，交换把 MSE 从 4677.14 降至 4486.30，但累计路程从 31.38 增至 99.95 像素。这些结果表明当前权重和分块策略会随分辨率及帧数改变画质和位移的取舍。

### 六张照片的初始化方式对照

两种方法使用同一份顶部裁方的奶龙 GIF，同样的 64×64 网格和 16 个均匀抽取的目标帧。每种方法每张图都跑种子 12345、12346、12347，权重为 0.10，最多 8 轮跨帧交换，两组都计入闭环惩罚。表格是各照片的三次均值。累计路程包含原图到首帧及相邻目标帧的距离，循环接头单独记录。时间为当前进程的求解时间，使用 Windows 和单线程数值库设置。

| 源图 | SSIM ↑（原分块 → 多尺度） | 累计路程 ↓（像素） | 求解时间 ↓（秒） |
| --- | ---: | ---: | ---: |
| 蝴蝶 | 0.583 → 0.659 | 69.18 → 40.40 | 8.49 → 10.11 |
| 猫 | 0.546 → 0.597 | 64.86 → 39.38 | 8.78 → 13.09 |
| 咖啡 | 0.246 → 0.276 | 38.40 → 36.34 | 9.86 → 19.55 |
| 海景 | 0.492 → 0.525 | 17.02 → 17.16 | 5.18 → 7.51 |
| 街景 | 0.340 → 0.337 | 58.57 → 40.85 | 10.90 → 28.97 |
| 向日葵 | 0.323 → 0.341 | 70.86 → 48.86 | 11.82 → 20.59 |
| 六图等权平均 | 0.422 → 0.456 | 53.15 → 37.16 | 9.17 → 16.64 |

全部 36 次均通过像素守恒检查。多尺度在 6 张图上都降低了 RGB MSE，在 5 张图上提高 SSIM，在 5 张图上缩短累计路程。六图平均 benchmark 参考代价降低 42.6%。首帧平均位移从 7.50 增至 9.32 像素，之后每个帧步的平均位移从 3.04 降至 1.86 像素。海景累计路程略增，benchmark 参考代价也上升。街景累计路程缩短，但 SSIM 略降，且求解耗时增加最多。统计范围是六张开发照片和同一个目标 GIF。

- [36 次逐次记录](results/initializer-photo-suite/metrics.csv)
- [各图片的均值、样本标准差和实验设置](results/initializer-photo-suite/summary.json)
- [咖啡 128×128、86 帧的补充对照](results/coffee-solver-comparison.html) 使用不同网格和帧数。累计路程从 536.02 降至 100.95 像素。本表的咖啡样本从 38.40 降至 36.34 像素。

相关方法见 [Obamify 源码](https://github.com/Spu7Nix/obamify/tree/a47c288397362a4da2d67d78c4097bdcf9bc90fc)，示例照片来源见 [benchmark 素材说明](https://github.com/sm1leyK/nailify-benchmark/blob/v1.1-dev/data/development/ATTRIBUTION.md)。
