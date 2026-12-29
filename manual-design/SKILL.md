---
name: manual-design
description: 全品类工业/消费品印刷说明书设计 Skill。基于第一性原理面积分页、原厂实拍锚定 CAD 线稿、排版前左右对照拼图、坐标网格精准标号、落点白纸硬检测 + FAIL/WARN 覆盖率审计与独立红队放大盲审，交付可直接付印的黑白说明书 PDF，并附带零依赖本地浏览器微调台与干净无杂物的目录规范。
---

# ManualDesign — 全品类印刷说明书设计 Skill

## 一、核心目标与分工边界

- **目标**：为实物产品（五金收纳、小家电、家具等）交付**可直接付印、买家不看视频也能一次装对**的黑白印刷说明书（70–80g 纸，开放极简、大图幅、零废话），重点覆盖 **US / IN / AU / BR**（英文与巴西葡语均由内置 `Inter` 字体原生覆盖）。
- **分工（模型主导设计，脚本守死硬底线）**：
  - 模型负责拆解事实、原厂实拍锚定生图、文案精简与视觉审美；
  - `scripts/press.py` 负责 7 项确定性工程能力：`plan`（面积分页计算）、`prep`（纯白清洗裁边）、`compare`（左原厂实拍 / 右 AI 线稿并排对照拼图）、`grid`（坐标网格读数）、`build`（`FAIL/WARN` 覆盖率 + **标号落点白纸硬检测** + 物理底线审计 + Typst 编译）、`crops`（100% 放大切片）、`edit`（本地浏览器微调台：改文字/改数量/拖标号/换单步图，一键重出 PDF）。
- **按需加载参考文档**：
  - 分页与版式细节 → 读 `references/pagination-and-layout.md`
  - 生图配方与防漂移 → 读 `references/cad-illustration-guide.md`
  - 回归验收标准 → 读 `references/evals-benchmark.md`
  - 品牌默认配置（如存在）→ 读工作区 `brand/brand.md`

## 二、干净目录规范（严禁把工程杂物散落在产品文件夹）

1. **所有中间工程文件一律放进 `<产品目录>/.manual-work/`**（macOS Finder 默认隐藏，用户打开文件夹完全看不到代码和草稿）：
   - `.manual-work/manual.typ`、`content.json`（推荐把标题/BOM/步骤文字抽到 `content.json`，方便后续直接用浏览器改字改数）、`_lib/`、`assets/`（含 `marks.json`）、`qa/`（含 `compare-sheet.png`、`build-report.json` 与 `crops/`）。
2. **成品存放不搞多余嵌套**：
   - **文件夹里没有其他原始资料/子目录时**：成品 `<SKU>_Manual_EN.pdf` 和 `preview*.png` **直接放在 `<产品目录>/` 根目录**，不要再多套一层 `output/` 文件夹。
   - **文件夹里已有原始资料（如 `0-安装步骤/` 或多张参考图/视频）或需保留多轮版本时**：成品放入 `<产品目录>/1-output/`（仅保留最终 PDF 与 `preview*.png`，不放 `build-report.json` 或 `crops/`）。

## 三、不可违背的 4 条红线

1. **事实绝对诚实**：动笔前锁死型号、BOM 编号/归类/数量、装配顺序与安装面；严格区分**安装用量**与**装箱实数**，未确认绝不编造。原资料若为纯无字线稿或关键结构（单/双门、是否伸缩、工具类型）不明，生图前**黄灯暂停**（发 ≤3 个简短问题请用户拍板）。
2. **第一性面积守恒（禁止盲目塞单页）**：先跑 `press.py plan` 算剩余步骤格高度（常规 ≥ 70 mm，高密度 ≥ 82 mm），自动在 **A4 单页 / A4 双面 2 页 / A5 骑马钉册** 间选型；五金 BOM 硬上限 **`hw-cols <= 4`**；A4 步骤默认 `step-grid(mode: "stack")` 上图下文。
3. **原厂实拍锚定 + 跨步锁形 + Delta 局部特写**：严禁只靠文字让 AI 脑补结构；生成 Step `k` 时必须同时传入**对应步骤的原厂实拍图**（从原厂 PDF/视频截取）+ 线宽锚图/母图；拧螺丝/卡扣/滑轨步骤采用 **1:4 Delta 特写**；图内严禁任何文字/数字/阴影。
4. **ASD-STE100 精简文案**：每句 1 个动作、≤ 12–18 词、主动祈使句，全篇术语绝对一致（如统一 `Hex key`）。

## 四、五环节执行流水线（上环节不过关，严禁进入下环节）

| 环节 | 核心动作与命令 | 过关门禁（PASS） |
| :--- | :--- | :--- |
| **1. 事实拆解** | 读全原始资料与 `brand/brand.md`（如有），列出完整 BOM + 装配顺序 + 防呆点。 | 资料明确则绿灯直通；结构/工具不明则**黄灯提问 ≤3 句**，严禁猜词。 |
| **2. 面积分页** | 运行 `press.py plan --parts N --hw M --steps K [--complex]` 定开本与页数。 | 锁死 `a4-single` / `a4-duplex` / `a5-booklet` 与每页步骤分配，无跨页重复。 |
| **3. 线稿、清洗与左右对照** | **必须传入对应步骤的原厂实拍图**生图 → 写入 `.manual-work/assets/` → 全部先过 `press.py prep` 裁白边 → **排版前必跑 `press.py compare` 生成“左原厂实拍 / 右 AI 线稿”对照拼图**。 | 纯白底 `#FFFFFF` + `#111111`；左右对照确认 **杆件长度比例、中间横档、层板上下顺序、管口形状与堵头插装朝向（肋条朝内/光面朝外）、紧固件虚线严格同轴穿过立柱通孔**，不符当场只重画该步，严禁带病进排版。 |
| **4. 网格标号与排版** | **必须在 `prep` 裁边之后**跑 `press.py grid` 生成临时坐标网格图 → 精确读出 `(x, y)` 与 `to` 写入 `.manual-work/assets/marks.json` → 编写 `.manual-work/content.json` 与 `.manual-work/manual.typ` → 跑 `press.py build "<产品目录>" --crops`。 | `.manual-work/qa/build-report.json` 返回 `status: PASS`（`Inter` 嵌入、`min_font >= 7.5pt`、BOM 0 遗漏、**所有标号 `to` 落点踩在实体黑线上，落空白纸直接 `FAIL` 拦死**）。 |
| **5. 100% 放大独立盲审** | **有子代理环境必跑**：拉起零上下文只读子代理，**同时给原厂实拍图 + `compare-sheet.png` + `.manual-work/qa/crops/` 100% 放大图**，按“默认有严重错误”逐格抓错；无子代理环境则自己逐张读取放大核对。 | 0 严重结构错、0 计数错、0 物理穿孔/朝向错、0 标号点空/指错；后续小改动直接开 `press.py edit` 在浏览器 10 秒改完重出 PDF。 |

## 五、交稿前 6 项强制巡检（须逐项核实）

1. **形态、比例与朝向一致**：BOM 图标、Hero、各步骤的管型/底杆外伸比例/中间横档/堵头肋条朝向与实物一致；高数量件（`qty >= 6`）精确点清绘制个数；
2. **步骤渐进连续**：后步保留前步已装件，不提前画出后续配件；
3. **100% 放大标号与物理啮合**：每个黑点精准落在实体上（`build` 白纸硬检 0 报错）、紧固件虚线严格同轴穿过立柱通孔、扳手与螺丝头真实啮合；
4. **BOM-步骤-正文闭环**：`build-report.json` 无未解决 `FAIL`，所有 `WARN` 已人工核实；
5. **版面与目录整洁**：无方框灰块、五金 `<= 4` 列不撞字、页脚单行；产品文件夹内无散落工程杂物；
6. **诚实披露**：交稿时单列本版仍待工厂确认的假设项（如备件实装数）。

## 六、常用命令（工作区有 `.venv/bin/python` 时优先使用）

```bash
# 1. 第一性原理面积分页计算
python3 <SKILL_DIR>/scripts/press.py plan --parts 12 --hw 10 --steps 6 --complex

# 2. 线稿清洗（纯白底 + 紧贴裁边，必须在读坐标前执行）
python3 <SKILL_DIR>/scripts/press.py prep "<原图>" "<产品目录>/.manual-work/assets/step-1.png" --trim-watermark 0.08

# 3. 排版前生成“左原厂实拍 / 右 AI 线稿”对照拼图（10 秒核对比例、朝向与孔位）
python3 <SKILL_DIR>/scripts/press.py compare --pair "Step 1|<原厂图1>|<线稿1>" --pair "Step 2|<原厂图2>|<线稿2>" --out "<产品目录>/.manual-work/qa/compare-sheet.png"

# 4. 生成临时 0.1-0.9 坐标网格图（放 /tmp，不污染产品目录）
python3 <SKILL_DIR>/scripts/press.py grid "<产品目录>" --out "/tmp/manual_grids"

# 5. 覆盖率 + 落点白纸硬检 + Typst 编译 + 预览图（无其他资料时直出产品根目录；有原始资料时加 --out "<产品目录>/1-output"）
python3 <SKILL_DIR>/scripts/press.py build "<产品目录>" --pdf-name "<SKU>_Manual_EN.pdf" --crops

# 6. 启动本地浏览器微调台（改文字/改数量/拖标号/换单步图，保存即自动重编 PDF）
python3 <SKILL_DIR>/scripts/press.py edit "<产品目录>"
```
