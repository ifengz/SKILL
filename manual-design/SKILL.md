---
name: manual-design
description: 面向运营与 AI 助手的自包含产品安装说明书制作 Skill。内置环境自检、目录初始化、线稿去背景与转矢量 SVG（支持 vtracer/rembg 与零依赖兜底）、多语言 A4 公共模板、五金三数对账、防英文混中文、一键发布快照与改版标红找茬图（diff.png），可直接分享给任何同事独立使用。
---

# ManualDesign 说明书制作 Skill（自包含完整版）

本目录自带全部脚本（`scripts/`）、单页 A4 多语言公共模板（`assets/lib/`）与字段规范（`references/manual.schema.json`），既可在公司 `ManualDesign` 仓库内用，也可直接发给任意同事在空文件夹里独立运行。

> 下方 `<SKILL_DIR>` 指本 `SKILL.md` 所在目录（在 `ManualDesign` 仓库内即 `skills/manual-design`）。

---

## 人、模型与脚本的明确分工（不要什么都塞进脚本）

- **AI 模型负责“判断与理解”**（Skill 只给方向、要求和红线）：自己看视频/抽关键帧、识别零件与五金、拆步骤顺序、写精简英文文案、调用生图工具画无字黑白线稿、肉眼复核 `preview.png` / `diff.png`。
- **脚本负责“确定性门禁”**（绝不放任模型自由发挥）：`validate_manual.py` 算五金三数、`raster_to_svg.py` 裁白边转矢量、`manualctl.py release` 升版快照编译、`verify_manual.py` 查 A4/纯矢量/漏中文/像素差异标红。

---

## 第 0 步：首次使用先自检环境 + 找素材

1. **新电脑首次运行**：跑一次环境自检，缺什么直接按提示装：
   ```bash
   python3 <SKILL_DIR>/scripts/manualctl.py doctor
   ```
2. **找素材优先级（不要上来就反问）**：
   - 先查本地 `0-安装步骤/` 或用户指定目录；
   - 本地没有且仓库 `AGENTS.md` 配了钉盘总目录时，按 SKU 搜索唯一匹配文件夹并下载；
   - **只在 3 种情况反问用户**（且一次性问清）：本地与钉盘都找不到、撞款拿不准、或缺工厂确认的**五金装箱数** / 必须标红的防装反提醒。

---

## AI 助手标准执行 4 步（全闭环）

### 第 1 步：初始化或定位产品目录
- **新产品**：直接跑（自动生成 v1 `manual.yaml` + 本地 `_lib/` 多语言排版库 + 含上下两排配件/五金与步骤用量徽章的 `manual.typ`）：
  ```bash
  python3 <SKILL_DIR>/scripts/manualctl.py init "<SKU 中文名>" --model "<SKU>" --title "<英文标题>"
  ```
- **老产品改版**：只改产品根目录的 `manual.yaml`、`manual.typ`、`assets/`，**严禁覆盖** `1-output/rN/` 里的旧版本。

### 第 2 步：看视频抽帧 → 准备全新线稿（模型主导，不硬写死抽帧脚本）
- **由模型自主决定抽帧时机**：拿到工厂安装视频后，模型按安装阶段自行抽取关键帧（覆盖：开箱全貌、每个安装动作、五金细节特写、最终成品），直接读帧识别零件 A–N、五金 1–N、安装顺序与朝向风险。
- **禁止直接拿杂乱工厂实拍图硬转矢量**，先让图像模型按以下固定要求生成干净线稿 PNG：
  > **固定工业线稿 Prompt 规范**
  > - 视角：等轴测 3D 工业装配线稿（isometric technical line art）
  > - 色彩：**纯白背景 + 纯黑等粗线条**，零灰度、零阴影、零渐变、零彩色
  > - **严禁在图内生成任何文字、字母编号（A/B/1/2）、尺寸或箭头**（全部由 Typst 排版层叠加，避免变形发糊）
- 转矢量 SVG（默认自动裁白边 + 滤噪点；优先调用 `vtracer`，未装时走内置零依赖引擎；杂乱实拍图可加 `--remove-bg` 调用 `rembg` 去背景）：
  ```bash
  python3 <SKILL_DIR>/scripts/manualctl.py trace <产品目录>/assets/part-A.png
  ```

### 第 3 步：填写 `manual.yaml` 并严格核对五金三数与英文文案
- 遵循 `references/manual.schema.json`：
  - `document.status` 只能填 `draft`（草稿）、`blocked`（禁印）、`approved`（可下印）。
  - `document.language` 支持 `en / zh / de / fr / es`，公共模板里的 `DO NOT PRINT` / `FIXING DETAIL` 等标签会自动切换语言。
  - 每个五金件必须写清 `packed`（装箱数）、`installed`（安装用量）、`unused`（剩余备用），满足 `packed == installed + unused`。
  - **工厂未确认装箱数时**：`packed` 和 `unused` 必须填 `null`，且 `document.status` 只能是 `draft`（严禁编造数字或标 `approved`）。
- **英文步骤文案规范（吸收自 ASD-STE100 简化技术英语）**：
  - 每条动作只写 **1 个动作**、尽量 **≤ 20 个英文词**（超过 22 词时校验会自动提醒）；
  - 用**主动祈使句**（写 `Align shelf B with frames A.`，不写 `Shelf B should be aligned with frames A.`）；
  - 全篇术语统一（如统一叫 `Hex key`，不混用 `Allen wrench / L-key`）；不要从微信/钉钉直接粘贴带不可见零宽空格的文本（校验会自动揪出）。

### 第 4 步：一键发布 + 自动校验 + 改版标红图（一条命令全跑完）
```bash
python3 <SKILL_DIR>/scripts/manualctl.py release "<产品目录>" --note "本版改动说明"
```
这条命令会自动完成 6 件事：
1. 校验 `manual.yaml`（标了 `blocked` 或螺丝算错直接拦截）；
2. 自动递增新版本号 `1-output/r(N+1)/`（绝不覆盖旧版）；
3. 调 Typst 编译 A4 PDF，并自动渲染 `preview.png`；
4. 自动快照本版 `source/`（留作历史证据）；
5. 自动检查 A4 尺寸、页数、文字越界、**英文说明书是否混入中文**（加 `--require-vector` 可强制纯矢量零位图）；
6. 如有上一版，自动生成 **`diff.png` 改版标红找茬图**并按变动比例分级提醒（0% 提醒可能未重编、>15% 提醒重点防跑版）。

### 日常维护：检查上游开源工具更新（只读，不自动修改）
```bash
python3 <SKILL_DIR>/scripts/manualctl.py check-upstream
```
比对 `references/upstream-sources.yaml` 中各核心依赖与可选加速器的本机版本和 GitHub / PyPI 最新版。升级任意核心工具后，必须跑单元测试 + 1 个真实产品 `release` 并检查 `diff.png` 确认版面未跑偏。

---

## 视觉复核红线（出图后必须肉眼扫一眼 `preview.png` 和 `diff.png`）
- 源素材不能残留编辑器选框、控制点或脏背景；
- 纸面不能过空（正常单页有效填充约 60%–80%）也不能文字裁切/重叠；
- 红色防装反警示完整、配件区与步骤区编号一一对应。

## 给运营同学的交付格式（大白话，不甩技术术语）
只给运营看 4 样东西：
1. **成品 PDF 路径**；
2. **`preview.png` 预览图路径**；
3. **改版时附 `diff.png` 标红对比图路径**（附变动比例与提醒）；
4. **一句明确状态**：**可印刷（PASS）** 还是 **草稿（DRAFT / INCOMPLETE）**，未达标时直接写清还差哪一项。
