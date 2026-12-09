# Nailify 算法接口与上传规范

## 单文件约定

每种求解器放在 `solvers/<id>.py`，每种动画放在 `animations/<id>.py`。所需的辅助函数、常量、算法参数解释都写在自己的文件里，禁止导入项目里其他算法或共享算法实现。可使用 Python 标准库与 requirements.txt 中的第三方库。新增第三方依赖时通过代码审查更新依赖清单。模块首行使用三引号文档字符串说明思路，建议写清优化目标、近似方法、影响效果的参数。模块导入时应无副作用，不启动任务、不读写实验文件。

网页的四个独立入口分别接收静态原图、动画 GIF、求解器和动画。填写的标识以小写字母开头，后续可用小写字母、数字、下划线、连字符，长度 1–48，使用新名称可保留两个版本。素材按实际解码结果识别，目标必须是多帧 GIF。代码按 UTF-8 保存，网页检查 .py 后缀、语法、模块说明、入口参数和直接跨算法导入，运行阶段再校验输出。Python 文件会以当前用户权限执行，只导入自己编写或组内审查过的代码。

## 求解器

入口为 `solve(source, targets, config)`。输入为 RGB 排列的 uint8 NumPy 数组，source 形状为 (H,W,3)，targets 为 (T,H,W,3)。config 是字典，包含 motion_weight、sweeps、seed、close_loop；新算法可自行决定使用哪些参数。输出必须为整数数组 (T,H*W)，每行是从 0 到 H*W−1 的完整排列。`assignment[t,d]` 表示目标帧 t 的位置 d 使用哪个原图像素；坐标按行优先展开。单帧、非方形、重复颜色都是合法输入。

一个可上传的最小求解器如下。

```python
"""固定每个原图像素的位置，作为零移动距离基线。"""
import numpy as np


def solve(source, targets, config):
    count = source.shape[0] * source.shape[1]
    return np.tile(np.arange(count), (len(targets), 1))
```

## 动画

入口为 `render(source, assignments, durations)`。source 与求解器相同，assignments 可由任意合规求解器生成；durations 是长度 T 的正整数列表，以毫秒记录各采样区间时长。返回字典，必须含 laugh 与 roundtrip 两个键。每项是 (frames, delays)，frames 为非空 RGB PIL.Image 序列，每帧尺寸 (W,H)，delays 为等长正整数毫秒序列。laugh 表示循环的目标动作，roundtrip 从原图出发并在结束时回到原图。建议保留目标动作原始总时长，有意延长循环接缝时在头部说明。内置实现可额外提供 intro 和 exact，供旧版展示使用。

## 导出、评测与版本

编码器单独放入 exporters/。两种动画输出相同协议，由工作台选择 GIF 导出器写文件，编码器统一处理调色板与帧延迟。正式质量指标由外部固定版本 benchmark 对 NPY 评测；导出文件大小、编码帧数和播放时长记录在 run.json。复现实验时核对输入摘要、求解器与动画文件摘要、参数和 benchmark 版本。更新算法时保留旧实验；如需在网页同时选择新旧实现，可使用新的算法标识。

