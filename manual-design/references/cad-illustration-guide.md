# 精细线稿生成与跨步防漂移指南

## 1. 核心铁律

- **单一后端**：同一本说明书只用同一个生图后端，严禁混用导致线宽/笔触分裂。
- **严禁图内文字**：插图内禁止出现任何字母、数字、文字、边框或灰色阴影；全部标号由 Typst 通过 `assets/marks.json` 矢量叠加。
- **3D/2D 路线止损**：复杂 3D 成品总图与步骤图必须走多模态生图 + `press.py prep`；代码 SVG 仅限极简平面剖面或纯箭头。环境无生图能力时直接告知用户，严禁用代码硬搓 3D 线稿。

## 2. 双图锚定 + 母图参考链（Anti-Drift Lock）

独立文生图必然导致跨步变脸（阶梯支架变直立、6 个挂钩变 7 个、凭空多隔板）。生图必须按以下顺序锁形：

1. **画风锁**：每次生图都传入 `<SKILL_DIR>/assets/refs/style-lineweight-anchor.png`（仅作纯黑 2:1 双线宽 CAD 锚点，严禁裁剪贴进成品）。
2. **BOM 同画布一次出图**：主件放一张 2K 网格图（如 4×3 或 4×2），五金+工具放一张 2K 网格图（如 5×2 或 4×1），一次出齐再切分，天然锁死统一粗细与比例。
3. **Hero 母图先定型**：对照原产品实拍/原厂图，先生成 1 张结构 100% 准确的成品总图（`hero.png`）。
4. **步骤图“母图/前步锁形”**：生成 Step `k` 时，将 **`style-lineweight-anchor.png` + `hero.png`（或 `step-(k-1).png`）** 一并作为 `image_references` 传入，并显式写明“Do NOT draw <后续步骤配件> yet”，防止剧透或变形。

## 3. 跨模型通用英文制图配方

```text
Clean IKEA-style 30-degree isometric industrial CAD technical line art on pure #FFFFFF white background, strict 2:1 dual line-weight (#111111 black ink: bold outer contours, thin inner details), sparse open wire grid (draw 1/2 to 1/3 simplified bars with >=70% white space), clean hidden-line removal. Strictly NO shading, NO grayscale fills, NO gradients, NO hatching, NO shadows, NO text, NO numbers, NO letters, NO borders.
```

## 4. Delta 局部特写配方（用于拧螺丝/卡扣/滑轨）

- 构图写明 `Tight zoomed-in Delta close-up (1:4 scale) focused on the <joint/track>`；
- 已装好的旧结构用 `drawn in slightly lighter secondary linework` 退后，本步新增件 + 螺栓 + 螺母 + 扳手 + 虚线轴线用粗黑主线突出；
- 涉及卡扣/穿孔细节时，可生成独立放大图挂入 `loupe`（严禁多步复用同一张放大图）。

## 5. 坐标网格读数（消灭盲猜标号）

生成并清洗 `step-*.png` 后，**严禁肉眼盲估 `(x, y)`**：
1. 运行 `press.py grid <assets_dir> --out /tmp/grids` 生成带 `0.1–0.9` 坐标线的临时图；
2. 视觉读取每个零件实体中心 `to: [tx, ty]` 与外侧空白区圆圈位 `(x, y)`，写入 `assets/marks.json`；
3. 严禁把临时 `grid-*.png` 放进正式 `assets/` 或 `1-output/`。
