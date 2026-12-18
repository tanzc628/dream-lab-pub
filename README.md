# Dream Lab · 3D Gaussian editing tools

用自己的 3D Gaussian Splatting 场景做多视角编辑复评，或比较两位作者实现同一操作的开发成本。这里仅发布通用代码、文档和测试。示例由本机程序生成，不下载场景，不含研究题库、旧提交、答案、相机和实验日志。

## 先看一个三维例子

下载仓库 ZIP 并解压，在根目录运行。建议使用独立 Python 3.11–3.13 环境，无需 GPU。首次加载光栅器时 Numba 会编译代码。

```sh
python -m pip install -r requirements.txt
python -m gsbench demo demo-output
```

用浏览器打开 `demo-output/report/index.html`。看同一组相机下的编辑前高斯、候选稿、编辑后高斯和目标参考图。打开误差图检查气球位置、条纹和边缘。把整份 report 目录一起复制即可离线查看。

## 接入自己的模型

[相机、PLY、分区与比较命令](gsbench/README.md) · [计算代码](gsbench/compare.py)

编辑后高斯 G★ 应来自独立的完成态重建。用相同的相机和光栅器检查它能把目标参考还原到什么程度。作者可以比某次重建更准确，不能把这个参考当作质量上限。正式比较应分清谁能看到完成态照片、谁能使用深度，以及哪些相机只用来验收。

`gsbench.ops` 提供三个操作。用 `project(points, camera)` 从三维得到像素中心坐标和有效掩码，用 `sample(image, xy)` 对有效位置双线性采样，用 `visibility(model, selected, camera)` 计算一组选中高斯在其他遮挡物仍在场时的画面贡献。它是群组在像素上的合成权重，不能保证任一三维点本身可见。

## 一个工具到底替人省了多少工夫

- [effort](effort/README.md) 记录相同任务从接题到首次通过同一验收的过程。可以对比开发和返工，保留未完成样本。
- [profiler](profiler/README.md) 测一个 Python 脚本之内，指定函数正在运行的时间与嵌套关系。它不能直接估算节省的开发时间。

计时组件仅用 Python 标准库。两者都会运行操作者指定的本地程序，请先审查程序并使用隔离环境。不要让解题方读到保密验收资料。不要把自己的日志、代码快照、工作机路径或场景放进公开仓库。

```sh
python -m unittest discover -v
```

本项目适合作为研究原型。固定软件版本、相机、数据和计算预算后再做横向比较。渲染器面向正确格式的可信资产，不提供执行沙箱。
