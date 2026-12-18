# gsbench · 多视角高斯编辑对照

用同一批相机渲染原始场景 G、一个或多个候选以及编辑后的参考场景 G*。每张渲染图都与对应的**编辑目标 PNG** 比较。G* 是一种三维近似，**不是质量上限**。候选可以比它更接近目标图。

## 先跑一个例子

在包含 `gsbench/` 的仓库根目录执行。使用 Python 3.10 及以上版本，CPU 即可。首次渲染会等待 Numba 编译。

```sh
python -m pip install numpy Pillow numba
python -m gsbench demo balloon
```

打开 `balloon/report/index.html`。勾选误差图可以定位颜色差异和轮廓偏移，点击图片查看原始尺寸。整个报告目录可以离线复制，HTML 通过相对路径引用 PNG。

演示在本地用参数曲面构造热气球、吊篮和云朵。从三个角度观察暖色气球向右移动并换成冷色条纹。候选的位置略有偏差，G* 的配色略有偏差。目标图直接从理想参数渲染，掩码标出目标和原始图中任一通道差值超过 2/255 的像素。演示无需下载场景或图片。

## 用同一组输入重做

```sh
python -m gsbench compare --cameras balloon/cameras.json --original balloon/original.ply --candidate balloon/candidate.ply --edited balloon/edited.ply --targets balloon/targets --masks balloon/masks --out rerun
```

- 每个候选单独指定一次 `--candidate`，按参数顺序显示。省略 `--masks` 只统计全图误差。
- `demo` 的目标目录与 `compare --out` 都必须是新目录。保留原始输入和参数，换一个输出目录即可重跑。失败时已生成的文件会保留。
- 跨机器复现时记录代码版本、Python 版本和 `python -m pip freeze`。不同平台的浮点舍入可能略有差异。运行 `python -m unittest gsbench.test_gsbench` 验证读写、投影合成和报告。

## 换成自己的输入

相机表为 UTF-8 JSON 数组。下例的相机位于世界原点，观察 +Z 方向。

```json
[
  {
    "id": "front",
    "w": 640,
    "h": 480,
    "fx": 580,
    "fy": 580,
    "cx": 320,
    "cy": 240,
    "world_to_camera": [[1,0,0,0], [0,1,0,0], [0,0,1,0]],
    "background": [0,0,0],
    "near": 0.001
  }
]
```

- 每个 `id` 唯一，只使用字母、数字、下划线或连字符。目标目录为每个视角提供 `<id>.png`，例如 `front.png`。需要 8 位 RGB，宽高必须与相机一致。请预先处理透明通道、畸变和色彩空间。
- 可选掩码目录使用同名同尺寸的 8 位灰度 PNG。像素值至少为 128 的区域计入内部，其余计入外部。
- 外参为 3×4 或 4×4 的刚体变换，左乘世界坐标列向量得到相机坐标，X 向右、Y 向下、Z 向前。各 PLY 共用世界坐标系和单位。
- 内参单位为像素。可用 `f` 同时设置 `fx`、`fy`。像素中心为半整数，主点默认在图像正中。默认背景为黑色，RGB 各分量在 [0, 1]。默认近裁面距离为 0.001。
- 高斯文件采用 `binary_little_endian 1.0` PLY，仅含 `vertex`，所有属性均为 float32。必需字段为位置 `x y z`、自然对数尺度 `scale_0…2`、四元数 `rot_0…3`（wxyz）、透明度参数 `opacity`（解码时取 sigmoid）以及球谐常数项 `f_dc_0…2`（RGB = 0.5 + DC / √(4π)）。支持 0 至 3 阶球谐。高阶系数 `f_rest_0` 起连续编号，按 RGB 通道依次存放，共 0、9、24 或 45 个。其他浮点属性忽略。

## 如何解释结果

`metrics.json` 逐视角记录文件名、高斯数量、全图 `mae` 以及可选的 `inside` 和 `outside`。三者都是与目标 PNG 的 RGB 平均绝对误差，具体为 8 位逐通道绝对差的均值除以 255。数值越小越接近目标，空区域写作 `null`。误差图把各通道差值放大四倍后截断，仅用于观察。区域外误差也以目标为准。

渲染器按中心深度从前向后合成，使用透视投影的一阶近似，在二维协方差对角线上增加 0.3 像素²，截取三倍标准差内的贡献。不同渲染器的滤波、裁剪和排序可能引入额外误差。逐像素误差对轻微错位很敏感，解读时请结合多视角画面检查遮挡关系、编辑范围和结构一致性。
