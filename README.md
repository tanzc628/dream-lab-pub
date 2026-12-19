# Dream Lab · 让智能体编辑三维高斯场景

假设你要从一条林间小路上移走一个背包。被挡住的台阶应该接得上，落叶不必和实拍逐片重合。走到侧面时，路面不能出现一个悬空的补丁。怎样把这样的委托交给智能体，又怎样知道它做得好不好？

我们研究两个问题。给作者什么工具，能让它在有限的时间和算力里交出更好的作品？把前人犯过的错留给下一位作者，又能帮它少走哪些弯路？

**这个仓库负责组织实验。** 人或智能体负责出题、编辑和看图。程序负责按组发材料、保存版本、从相同的相机重绘、匿名收评和记录结果。你可以手动开几个彼此独立的 Codex 会话，也可以和同学分工。无需模型 API 密钥，命令不会创建会话或启动云端实例。

## 从哪里开始

| 你现在手里有什么 | 建议先做什么 |
| --- | --- |
| 什么素材也没有 | 跑下面的热气球示例，然后[用预设稿演练交接](docs/walkthrough.md) |
| 想看作品、跟进改稿或复盘多轮实验 | 打开[本机观察室](docs/observatory.md)，它可以持续发现新工作区，也能读已有报告 |
| 接到了一份作者 ZIP | 只读包里的 `TASK.md`，按[做题人协议](docs/roles.md#做题人)交稿。不要打开组织者目录 |
| 有原始 PLY 和一组相机 | [搭自己的题](docs/config.md)。暂时没有完工照也能做匿名图评 |
| 有实拍照片或远端 GPU | [Dream Real 准备清单](docs/real.md)。先确认重建、相机与资料边界 |
| 已有几份 PLY 和同机位目标图 | 用 [gsbench](gsbench/README.md) 直接制作对照报告，可以跳过发题流程 |

## 先看一次编辑结果

在解压后的仓库根目录打开终端，建议使用 Python 3.11–3.13 的独立环境。Windows、macOS、Linux 都可以用 CPU 跑参考实现。首次调用时 Numba 会花一些时间编译。

```sh
python -m pip install -r requirements.txt
python -m gsbench demo balloon
```

打开 **`balloon/report/index.html`**。气球要整体向右移动，暖色条纹改成冷色，云和太阳留在原位。这里的几份模型都是脚本预先造好的教学样本，没有调用智能体。先猜一下哪张图的位置不准，再勾选误差图。

| 页面里的图 | 可以用它判断什么 |
| --- | --- |
| 目标 PNG | 委托完成后，同一台相机应该看见什么 |
| 编辑前 G0 | 哪些东西原来就存在，哪些缺陷原本就有 |
| 候选 1 | 模拟作者的交稿。条纹换了，气球却少移动了一段 |
| 完成态高斯参照 G★ | 另一份近似模型。位置正确，配色故意有偏差。它不是候选的下一稿，也不是精度上限 |

想试自己的编辑？保留这组相机和目标，在同一个坐标系下改一份 `balloon/original.ply`，另存为 `my-edit.ply`。把它和示范稿放到一起看。

```sh
python -m gsbench compare --cameras balloon/cameras.json --original balloon/original.ply --candidate balloon/candidate.ply --candidate my-edit.ply --edited balloon/edited.ply --targets balloon/targets --masks balloon/masks --out comparison
```

打开 `comparison/index.html`。没有 G★ 或区域掩码时，可分别省去 `--edited` 和 `--masks`。缺少可靠对齐的目标图时，使用下面的 `visual` 流程。

## 走进观察室

刚才的气球示例还生成了一份可以互动的展示包。在仓库根目录运行下面的命令，浏览器会打开本机观察室。

```sh
python -m dreamlab observe --only balloon
```

选择第一个证据框，看吊篮边缘离目标差了多少。点候选稿上方的「看三维」，拖动分隔线比较编辑前后。切到「椭圆」，点中一颗高斯，再选「在各机位追踪此点」，看看它在另一台相机里落在哪里。

有自己的实验后，可以登记一次，让观察室跟进从准备到结案的变化。也可以用 `python -m dreamlab observe --watch ../studies` 持续发现该目录下新建的工作区。

```sh
python -m dreamlab register ../my-lab
python -m dreamlab observe
```

[观察室接入指南](docs/observatory.md)说明如何发布中间稿、查看工具使用情况、接入外部结果，以及匿名阶段会隐藏哪些资料。观察室供组织者使用，正式初评仍单独发 `blind/review/`。

## 组织自己的第一轮

```mermaid
flowchart TD
    A["出题人写委托和 plan.toml"] --> B["组织者检查输入与私有评测材料"]
    B --> C["逐组生成独立题包"]
    C --> D["作者交静态 PLY、说明与实际成本"]
    D --> E["同一相机渲染，匿名看图并框出疑点"]
    E --> F{"有同机位目标图吗？"}
    F -->|有| G["看参考、误差和局部变化"]
    F -->|没有| H["沿观察路线复看，保留不确定性"]
    G --> I["另写复议，封存判断与版本"]
    H --> I
    I -.-> J["把失败改成下一题或一条工具建议"]
```

在仓库旁边建一个新目录，二选一。合成题和实拍题都可以有一位或多位作者。

```sh
python -m dreamlab init ../my-lab --template lab
```

```sh
python -m dreamlab init ../my-scan --template real
```

改工作目录里的 **`plan.toml`**，把待编辑素材放进 `input/`，把验收相机与答案留在 `private/`。用 `python -m dreamlab check ../my-lab` 检查合成题的准备情况。换成自己的目录名即可。任何阶段都可以用 `python -m dreamlab status ../my-lab` 查看下一步。

- [完整命令演练](docs/walkthrough.md)提供一份现成的教学委托、预设交稿和复议示例。
- [分工与交接协议](docs/roles.md)包含可直接交给出题人、做题人、图评者的文字，以及各自应该看到什么。
- [配置与目录约定](docs/config.md)解释哪些设置会影响程序，哪些要由组织者核查。结案后可以用 [table 汇总多轮 CSV](docs/config.md#把各轮合成一张表)。
- [实拍与本地／远端分工](docs/real.md)说明怎样准备输入、判断能否逐像素比较，以及怎样避免把参考答案一起拷给作者。

## 该记录什么

先问作品能否交付。保留明显的错误、观察角度、修正代价，以及看过参考后改变了什么判断。目标区误差很低，也可能伴随一根被抹掉的细线。程序不设通用及格线。

[effort](effort/README.md) 是试验性的开发过程记录，用来比较相同小任务的改写与重试。[profiler](profiler/README.md) 用来分析脚本内部的函数耗时。二者均不参与主评分。前者需要你另写验收脚本，后者只运行你指定的程序。

## 安全与测试

公开仓库只含代码、文档、配置模板和程序化示例。请把研究素材、答案、评语和工作目录保留在仓库之外。发题和盲评采用文件分离，同一账号的不同窗口仍可能读到同一批文件。严格盲测需要独立账号、容器或机器。只在可信环境中运行自己审核过的程序。

浏览器页面无需构建。安装 Node.js 18 或更新版后，下列测试也会检查图像联动和高斯预览的计算。缺少 Node.js 时，这部分会跳过。

```sh
python -m unittest discover -v
```
