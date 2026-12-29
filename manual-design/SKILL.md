---
name: manual-design
description: 全品类工业/消费品印刷说明书设计 Skill。基于第一性原理面积分页、双图锁形 CAD 线稿、坐标网格精准标号、FAIL/WARN 覆盖率硬校验与独立红队放大盲审，交付可直接付印的黑白说明书 PDF，并附带零依赖本地浏览器最后 10% 拖拽校对台。
---

# ManualDesign — 全品类印刷说明书设计 Skill

## 一、核心目标与分工边界

- **目标**：为实物产品（五金收纳、小家电、家具等）交付**可直接付印、买家不看视频也能一次装对**的黑白印刷说明书（70–80g 纸，开放极简、大图幅、零废话）。
- **分工（模型主导设计，脚本守死硬底线）**：
  - 模型负责拆解事实、生图锁形、文案精简与视觉审美；
  - `scripts/press.py` 负责 6 项确定性工程能力：`plan`（面积分页计算）、`prep`（纯白清洗）、`grid`（坐标网格读数）、`build`（`FAIL/WARN` 覆盖率与物理底线审计 + Typst 编译）、`crops`（100% 放大切片）、`edit`（本地浏览器拖拽微调 `marks.json`）。
- **按需加载参考文档**（保持主流程精简）：
  - 分页与版式细节 → 读 `references/pagination-and-layout.md`
  - 生图配方与防漂移 → 读 `references/cad-illustration-guide.md`
  - 回归验收标准 → 读 `references/evals-benchmark.md`
  - 品牌默认配置（如存在）→ 读工作区 `brand/brand.md`

## 二、不可违背的 4 条红线

1. **事实绝对诚实**：动笔前锁死型号、BOM 编号/归类/数量、装配顺序与安装面；严格区分**安装用量**与**装箱实数**，未确认绝不编造。原资料若为纯无字线稿或关键结构（单/双门、是否伸缩、工具类型）不明，生图前**黄灯暂停**（发 ≤3 个简短问题请用户拍板）。
2. **第一性面积守恒（禁止盲目塞单页）**：先跑 `press.py plan` 算剩余步骤格高度（常规 ≥ 70 mm，高密度 ≥ 82 mm），自动在 **A4 单页 / A4 双面 2 页 / A5 骑马钉册** 间选型；五金 BOM 硬上限 **`hw-cols <= 4`**；A4 步骤默认 `step-grid(mode: "stack")` 上图下文。
3. **跨步锁形 + Delta 局部特写**：严禁每步孤立文生图导致零件变脸；生成 Step `k` 时必须同时锚定 `assets/refs/style-lineweight-anchor.png` 与已定型的 **Hero 母图/前一步图**；拧螺丝/卡扣/滑轨步骤采用 **1:4 Delta 特写**；图内严禁任何文字/数字/阴影。
4. **ASD-STE100 精简英文**：每句 1 个动作、≤ 12–18 词、主动祈使句，全篇术语绝对一致（如统一 `Hex key`）。

## 三、五环节执行流水线（上环节不过关，严禁进入下环节）

| 环节 | 核心动作与命令 | 过关门禁（PASS） |
| :--- | :--- | :--- |
| **1. 事实拆解** | 读全原始资料与 `brand/brand.md`（如有），列出完整 BOM + 装配顺序 + 防呆点。 | 资料明确则绿灯直通；结构/工具不明则**黄灯提问 ≤3 句**，严禁猜词。 |
| **2. 面积分页** | 运行 `press.py plan --parts N --hw M --steps K [--complex]` 定开本与页数。 | 锁死 `a4-single` / `a4-duplex` / `a5-booklet` 与每页步骤分配，无跨页重复。 |
| **3. 线稿与清洗** | 隔离旧图写入新素材目录；同画布生成 BOM 网格再切分；先定型 Hero，再带母图/前步参考生成各步骤（关键装配用 Delta 特写）；全套过 `press.py prep`。 | 纯白底 `#FFFFFF` + `#111111` 双线宽，无文字、无灰底、无提前剧透件、跨步形态一致。 |
| **4. 网格标号与排版** | 跑 `press.py grid` 生成临时坐标网格图 → 精确读出 `(x, y)` 与 `to` 写入 `assets/marks.json` → 用 `_lib/{tokens,layout,primitives}.typ` 编写 `manual.typ` → 跑 `press.py build --crops`。 | `build-report.json` 返回 `status: PASS`（`Inter` 嵌入、`min_font >= 7.5pt`、BOM 与步骤标号 0 遗漏）。 |
| **5. 100% 放大独立盲审** | **有子代理环境必跑**：拉起零上下文只读子代理，**只给原资料 + `out/crops/` 100% 放大图**，按“默认有严重错误”逐格抓错（零件变脸、数量错、多画隔板、扳手悬空、黑点落空）；无子代理环境则自己逐张读取 `crops/` 放大核对。 | 0 严重结构错、0 计数错、0 标号点空/指错；如需微调标号，可启动 `press.py edit` 在浏览器拖拽 10 秒收尾。 |

## 四、交稿前 6 项强制巡检（须逐项核实）

1. **形态与数量一致**：BOM 图标、Hero、各步骤的管型/孔向/配件完全一致；高数量件（`qty >= 6`）精确点清绘制个数；
2. **步骤渐进连续**：后步保留前步已装件，不提前画出后续配件；
3. **100% 放大标号与物理逻辑**：每个黑点精准落在实体上、气泡不压线/不遮工具、扳手/螺丝符合真实啮合逻辑；
4. **BOM-步骤-正文闭环**：`build-report.json` 无未解决 `FAIL`，所有 `WARN` 已人工核实；
5. **版面红线**：页眉紧凑含成品总图、无方框灰块、五金 `<= 4` 列不撞字、页脚单行、无大块死白；
6. **诚实披露**：交稿时单列本版仍待工厂确认的假设项（如备件实装数）。

## 五、常用命令（工作区有 `.venv/bin/python` 时优先使用）

```bash
# 1. 第一性原理面积分页计算
python3 <SKILL_DIR>/scripts/press.py plan --parts 12 --hw 10 --steps 6 --complex

# 2. 线稿清洗（纯白底 + 紧贴裁边）
python3 <SKILL_DIR>/scripts/press.py prep "<原图>" "<目标.png>" --trim-watermark 0.08

# 3. 生成临时 0.1-0.9 坐标网格图（供读精确 marks 坐标）
python3 <SKILL_DIR>/scripts/press.py grid "<产品目录>/assets" --out "/tmp/manual_grids"

# 4. 覆盖率校验 + Typst 编译 + 预览图 + 100% 放大切片
python3 <SKILL_DIR>/scripts/press.py build "<产品目录>/manual.typ" --out "<输出目录>" --pdf-name "<SKU>_Manual_EN.pdf" --crops

# 5. 启动本地浏览器最后 10% 标号拖拽校对台（保存即自动重编 PDF）
python3 <SKILL_DIR>/scripts/press.py edit "<产品目录>" --out "<输出目录>"
```
