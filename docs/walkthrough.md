# 和同学走一遍交接流程

[回到首页](../README.md) · [换自己的题](config.md) · [分工协议](roles.md)

第一次可以自己扮演组织者和图评者。示例已经有一份故意少移动一段的气球交稿。整套操作不会调用智能体，也没有真实作者的成绩。想看结果，可以只读首页的气球示例。想知道“哪个目录该发给谁”，再继续这里的步骤。

以下命令都在仓库根目录运行。推荐 Python 3.11–3.13。请选一个不存在的工作目录。下文统一使用仓库旁的 `../balloon-study`。网页在本机打开，给同学时把对应的整个目录复制过去。

## 1　组织者准备材料

```sh
python -m pip install -r requirements.txt
python -m dreamlab init ../balloon-study --template balloon
python -m dreamlab check ../balloon-study
```

打开工作目录里的 `plan.toml`。这个例子只有一组，名叫 `solo`。作者能看见编辑前照片、相机参数、原高斯和委托。组织者另有三个验收机位，其中一个也是公开视角。教学示例给出了生成代码，当然不能拿它作严格盲测。

```text
balloon-study/
├─ plan.toml                本轮设置
├─ input/                   委托和可发放材料
├─ private/                 评审相机、目标图、掩码和完成态重建
├─ teaching/                组织者的教学素材，含参考答案
├─ example-return/          教学用的整份交稿
└─ example-reflection.md    复议格式示例
```

确认材料后再封包。

```sh
python -m dreamlab prepare ../balloon-study
python -m dreamlab status ../balloon-study
```

**只给作者 `pack/packets/solo.zip`。** 打开看一眼，里面没有其他组的条件、答案或评分脚本。发出去的文字和实际文件以这个 ZIP 为准。封包后修改原始素材不会更新已发的题包。若要改题，请另建一轮。

## 2　作者交稿，组织者收件

真实做题时，作者会按包内 `TASK.md` 交回包含 `final/edited.ply`、`README.md`、`record.json` 的目录，可附 `src/`。约定和交件样本见[做题人协议](roles.md#做题人)。这里用教学稿代替。

```sh
python -m dreamlab submit ../balloon-study solo ../balloon-study/example-return
python -m dreamlab blind ../balloon-study
```

`submit` 读模型，先确认能在指定机位渲染，再保存副本。它不会导入交稿人的代码。交件后原文件再改动，不会替换已收副本。每组只能交一次，别把试片交到这里。

<details>
<summary>下一轮换成同学的作品，应该改哪几处？</summary>

先用一个新目录，例如 `../class-a`。改好计划和共同题面，准备并发出题包。如果沿用热气球模板，请先把 `author` 从“教学示例”改成真实的作者条件。作者读到题包后，自己决定怎样写程序。假设这一轮只有 solo，交件目录叫 `../return-a`，那么收件与看图命令为

```sh
python -m dreamlab submit ../class-a solo ../return-a
python -m dreamlab blind ../class-a
```

若配置了第二组，先为它再运行一次 `submit`，然后才运行 `blind`。下文所有目录也要相应替换。真实试做请使用图评者导出的文件，不使用预设评语。

</details>

## 3　先独立看图

只把 **`blind/review/`** 整个文件夹交给图评者。打开其中的 `index.html`，先读委托，在候选稿上圈一个可核对的位置，例如吊篮和云的相对位置。选另一个视角看看同一问题是否还存在。也可以保留空框列表，只写整体判断。

点「导出 review.json」，把下载的文件交给组织者。请把它放在封存目录之外，例如 `../balloon-study/review.json`，不要直接改动 `blind/` 中的文件。

## 4　带着原来的判断看参考

以下两条命令**只选一条**。如果上一步自己写了判断，运行

```sh
python -m dreamlab reveal ../balloon-study ../balloon-study/review.json
```

如果只是确认整条流程能否跑通，也可以使用教学材料中的预设初评。它由 `blind` 生成，带有本轮校验码。

```sh
python -m dreamlab reveal ../balloon-study ../balloon-study/blind/example-review.json
```

把 **`reveal/`** 交回同一位图评者，打开 `index.html`。这时能看到当初的框坐标、评语、目标图、误差图和分区结果。注意位置更准的模型，其颜色未必更准。复议可以推翻原判断，但要另写一个 Markdown 文件。

## 5　保存复议

```sh
python -m dreamlab finish ../balloon-study ../balloon-study/example-reflection.md
python -m dreamlab status ../balloon-study
```

真实复议时把最后一个参数换成自己的文件。看到「已结案」后，组织者打开 `completed/run.json`。每组的计划、自报成本、实际工具、盲评代号和交件指纹都在里面。初评和复议分别留在 `reveal/review.json` 与 `completed/reflection.md`。新题可以复用配置，别直接复用已经看过答案的会话。

想用表格查看记录，可以导出 CSV。此例的时间和费用留空，因为没有实际作者参与。

```sh
python -m dreamlab table ../balloon-study --out ../balloon-summary.csv
```

## 常见卡点

- **命令提示目录已存在。** 先用 `status` 查进度。已有结果不会被覆盖。同一个教学例子想试第二次，换目录。
- **拿到了网页，却没有图。** 连同旁边的 images 文件夹一起复制。打开 ZIP 预览通常不能正常加载，请完整解压。
- **选错初评文件。** 每次盲评有独立校验码，不能把上一轮的意见交给这一轮。
- **只有模型和相机。** 从 [实拍模板](../dreamlab/plans/real.toml) 开始，用 visual 看图，等以后有对齐参考再开新一轮。
