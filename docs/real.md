# Dream Real · 用实拍场景开始

[首页](../README.md) · [计划模板](../dreamlab/plans/real.toml) · [文件格式](../gsbench/README.md#换成自己的输入)

最简单的分工是一台本机、一份已经重建的高斯、一段写给作者的委托和几个验收机位。可以由人直接编辑，也可以另开一次 Codex 会话。若只有照片，先用你们选定的重建流程获得高斯和相机，再接入此处。仓库不包含照片配准、模型训练、第三方编辑器或云端调度器。

## 先决定能评到哪一步

| 手里已有 | 可以开始做什么 | 还不能得出什么 |
| --- | --- | --- |
| 只有一个 PLY | 在支持相应格式的查看器里选代表机位，导出相机 | 还不能把不同作者的图片放到同一位置比较 |
| PLY 和几台相机 | 用 visual，检查侧面遮挡、误删、路面延续和多视角一致性 | 不能给出与真实完工照的像素误差 |
| 另有从近似位置拍的完工照 | 先把两次采集配准，检查与编辑无关的固定区域。配准不稳时仍以看图为主 | 同一文件编号不代表同一台相机 |
| 有可靠同机位目标图 | 用 paired，按区域和机位报告误差。可选另建 G★ 做参照 | 一张参考图不能穷尽所有合理的草地、烟雾或落叶 |

## 一份可用的本机环境

从仓库根目录运行。建议用 Python 3.11–3.13，下面以 Windows PowerShell 为例，无需修改系统执行策略。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m dreamlab init ../my-scan --template real
```

macOS 或 Linux 用 `.venv/bin/python`。若已经在独立环境中，可一直使用 `python`。后续命令也要用同一个解释器。

1. 把资产副本放进 `../my-scan/input/original.ply`。在 `input/brief.md` 说明单位、目标、不能破坏的东西、可以合理补画的区域和用户会走哪条路。
2. 把验收相机表放进 `private/cameras.json`。先用可共享的机位验证方向、焦距、主点和背景。相机要求世界到相机的变换。若拿到的是相机到世界的位姿，需先求逆并核对坐标轴。广角和畸变图像先校正。
3. 对原模型的采集照片、相机、标示图和补拍资料逐一决定能否发给作者。只把允许的部分列入 materials。去掉 EXIF 位置、文件夹名里的身份和不必要的人员信息。目标真值和隐藏相机留在组织者侧。
4. 检查 `plan.toml`，按实际模型大小决定是否限制点数。实拍模板默认不设上限。先用低分辨率和一两个可信视角检查运行成本，避免用超大 PLY 或极近相机压垮评测机。
5. 用下列命令准备题包，按[角色协议](roles.md)收件。已有同机位完工图时，在封包前把 mode 改为 paired，并填 targets。只有完成态重建时也可保留 visual，另设 post。

```powershell
.\.venv\Scripts\python.exe -m dreamlab check ../my-scan
.\.venv\Scripts\python.exe -m dreamlab prepare ../my-scan
```

## 用 Codex 时怎样交接

组织者解压 `pack/packets/editor.zip` 到一个只放本题资料的新目录。例如命名为 `editor-work`。在这个目录里创建新会话，发给作者的第一句话可以是

> 请先读当前目录的 TASK.md。你可以自己转动相机检查模型。用项目约定的 Python 环境工作，所有输出写在 return/ 里，只交一份 final/edited.ply，把实际用到的资料、工具、用时和无法确认的局部留在说明与 record.json 中。

在组织者的终端从仓库根目录接收返回文件。下面假设作者目录与仓库并列。若作者在远端，先把它的 return 复制回来。评议者另用一个没有解题历史的会话或请同学看图。

```powershell
.\.venv\Scripts\python.exe -m dreamlab submit ../my-scan editor ../editor-work/return
.\.venv\Scripts\python.exe -m dreamlab blind ../my-scan
```

只把 `../my-scan/blind/review/` 给评议者。收到 `review.json` 后放在 `../my-scan/` 下，解封后把 `reveal/` 给同一位评议者。对方返回的复议文字另存为 `../my-scan/reflection.md`。

```powershell
.\.venv\Scripts\python.exe -m dreamlab reveal ../my-scan ../my-scan/review.json
```

等复议回来再运行

```powershell
.\.venv\Scripts\python.exe -m dreamlab finish ../my-scan ../my-scan/reflection.md
```

## 什么时候需要另一台机器

一台 CPU 就能完成小场景的发题、重绘和评议。远端通常用于重建、训练、显存较大的编辑或加速迭代。是否使用 GPU 取决于编辑器和工作量。若要比较不同工具，先保证它们能读回同一个原件，检查球谐阶数、坐标、颜色和透明度有没有变化。

```mermaid
flowchart LR
    subgraph H["组织者本机"]
      S["输入与私有答案分开"] --> P["封包"]
      R["收件并重绘"] --> J["匿名看图"]
    end
    subgraph E["独立作者环境 · 本机或远端"]
      T["只解压一个 ZIP"] --> A["人或智能体编辑"] --> F["成品与记录"]
    end
    P -->|本组材料| T
    F -->|回传交件目录| R
```

每位作者分配独立目录与缓存。若共享 GPU，错开重任务或记录竞争情况。已有连接工具就沿用它，无需为这个仓库配一套专用 SSH 服务。不要把整个组织者目录挂到作者端。保存模型与说明后只回传交件，核实收件后再自行结束计费资源。远端断线和重启的影响记在 record.json 的 notes 里。

## 可以先试的一个问题

在一段有台阶、树叶和阴影的小路上，要求把一件临时物品移走。台阶边线需要接得上，地面上的叶子允许换一种分布，原有石缝不能凭空消失。先让作者从自己选择的角度复查。评议者再沿一条没有提前给出的侧向路线，看补画的区域是否悬浮。若有实拍参考，只把确实需要一一对应的区域用于精确比较。
