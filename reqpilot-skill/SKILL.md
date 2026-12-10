---

name: reqpilot-skill

description: "把技术规范 / 标准 / 客户要求 PDF（文字型、扫描型、混合型）转成可追踪的 Excel 合规矩阵。自动判定 PDF 类型与原文语言，并就翻译需求向用户确认；按条目原子化拆分并用 X.Y-N 编号；复杂表格一表一 Sheet 配索引与双向内链；预置状态下拉、条件格式与筛选；交付前自动做结构校验、原文一致性与数值核对并产出校验日志。适用于技术标准、测试规范、法规条款、客户要求的合规性追踪分析；不适用于产品说明书、宣传册、表单填写。"



---

# ReqPilot Skill · PDF → 合规矩阵（Compliance Matrix）

输入一份规范类 PDF，输出一份可逐条勾选状态、可溯源到原页、可供评审签字跟踪的 Excel 合规矩阵，外加一份校验日志。

本技能是编排层：业务规则、中间数据契约（`entries.json`）与全部可执行脚本都在本目录内，不依赖外部技能即可跑完整流程；环境若提供 PDF / Excel 能力，只作为加速手段复用。

## 什么时候用 / 不用



| 用 | 不用 |
| ------------------------------------- | -------------------------------------------- |
| 技术标准（STD/TB/ISO/SAE 等）、客户要求、测试规范、法规条款 | 产品说明书、宣传册、培训讲义 |
| 需要逐条判断合规与否、留证据、跟踪整改 | 只需把 PDF 转成 Excel 表格（用普通的 PDF/Excel 处理即可） |
| 有编号体系（1 / 1.1 / 3.3.1 / Annex A）的条文 | 没有条款结构的长篇文章、论文 |

## 硬约束（交付红线，违反即返工）



| 编号 | 约束 |
| --- | ----------------------------------------------------------------------------------------------------------------------------------- |
| H1 | **原文不改动**：数值、单位、符号、否定词（shall /shall not / ≥ / ≤ / ±）一字不改；概括只写在父级标题里，不得改写正文。 |
| H2 | **列档位固定**：表头必须逐字等于所选 profile 的表头，列数不符即视为模板用错。 |
| H3 | **双语档位必译**：`bilingual` / `audit` / `bilingual_rev` 下，译文列与译文标题列 **100% 非空**，不许留空、不许只译部分。 |
| H4 | **编号可溯源**：原文编号用点号（`2.1`、`3.3.1`），原子拆分条目用短横线（`2.1-1`、`3.3.1-5`）；父级只放概述，具体要求下沉到子条目。 |
| H5 | **表格不内嵌**：禁止在单元格里写 HTML 或空格拼表；每张复杂表格独立一个 Sheet（≤31 字符），并在 `Table_Index` 登记。 |
| H6 | **图片有归属**：默认进 `Figures` Sheet 并由主表链接；确需内联则放 J 列，宽度 ≤350px，不得塞进正文列把行高撑坏。 |
| H7 | **状态列可用**：必须带下拉（Compliant / Partially compliant / Non-compliant / N/A/ TBD）、条件格式、筛选、冻结窗格。 |
| H8 | **校验闸门**：`validate_matrix.py` 必须 `exit 0` 才能交付；校验日志与 Excel 一起交付。 |
| H9 | **术语一致**：遵循 `assets/glossary_automotive.csv`；出现新术语先定译法并回写词表。 |
| H10 | **不动用户文件**：永远输出新文件；对已有产物做修改时先确认是哪一个版本。 |
| H11 | **本地交付**：产物一律是本地 `.xlsx` 文件路径，**不上传在线表格、不给在线链接、不做在线转换**。用户明确要求在线协作时，先给本地文件并提示"内链在部分在线表格可能失效"，由用户自行上传；不要替用户把文件搬上任何平台。 |

## 工作流（8 步）

### Step 0 环境与前置



```
python -c "import pymupdf, openpyxl, PIL; print('deps ok')"
# 缺依赖时： python -m pip install pymupdf openpyxl pillow
```

环境若自带 PDF 处理能力（渲染页面、裁剪图片、扫描件识读）或 Excel 处理能力（openpyxl 样式与单元格格式），可直接复用，但产物结构、列档位与校验标准仍以本文件为准；环境没有这些能力时，按本文件与 `references/` 的脚本执行，结果一致。

### Step 1 判定 PDF 类型与原文语言



```
python scripts/detect_pdf_type.py input.pdf --out detect.json
```

读四个关键字段：



* `overall_type`：`text-based` / `scanned` / `mixed` → 决定是否整本视觉识读

* `mixed_pages`：必须逐页视觉识读的页码清单

* `language`：`en` / `zh` / `bilingual` / `other` → 直接决定 Step 2 的问法

* `recommended.text_zoom` / `image_zoom` / `vision_batch_pages` → 渲染倍率与识读分批

### Step 2 语言策略与输出档位确认（不可省略）

**翻译由用户决定，不要默认替用户决定。** 按 `language` 主动问一句，把选项列成 A/B/C，用户答一条即可；答过就不再重复问。

* `language = en`（或其它外文）：原文是外文，**建议**加中文标题与中文翻译。

```
原文为英文，是否需要中文标题 + 中文翻译？
  A. 需要（推荐，bilingual）
  B. 不需要，仅保留原文（mono）
  C. 需要，并加责任人与整改期限（audit）
```

* `language = zh`：原文是中文，**建议**不翻译，只在用户要做英文版时问。

```
原文为中文，是否需要英文译文？
  A. 不需要（推荐，mono）
  B. 需要（bilingual_rev）
```

* `language = bilingual`（如 SV/EN 双列）：先确认取哪一列作原文，再按上面问翻译。

用户此前已经明确说明过（如 "要中文翻译"" 不要翻译 "）→ 不要重复询问，直接定档并把结论写进 `entries.json` 的 `profile`。

四个档位的列集见 `references/output-profiles.md`；档位一旦确定，**列数、表头、状态列位置**全部随之固定。

### Step 3 渲染与识读（按需）



```
python scripts/render_pages.py input.pdf --outdir pages --pages 1-6 --zoom 2.5
python scripts/render_pages.py input.pdf --outdir figures --pages 7 --crop 70,300,520,560 --quality 85
```



* 文字页：优先用 `extract_entries.py` 出的文本，不必逐页看图。

* `mixed_pages` 与扫描件：按 `vision_batch_pages`（默认 5 页）分批 Read，**一次不要超过 6 页**，否则细节会丢。

* 扫描件识读后必须回填：页码、章节号、表格行列、图注编号；页码一律记 PDF 物理页（1 起）。

* 关键示意图用 `--crop` 直接裁切，按 `Fig1`、`Fig2` 命名，登记到 `figures`。

### Step 4 条目原子化拆分



```
python scripts/extract_entries.py input.pdf --out entries.json
```

脚本产出的是**草稿**：所有条目 `needs_review: true`。必须按 `references/entry-splitting-rules.md` 逐条处理：



1. 父级只保留一句话概述，具体参数、并列条件、每个报文 / 试验 / 偏差全部下沉；

2. 拆出来的子条目编号改成 `2.1-1`、`2.1-2`，紧跟在父条目下方，按原文顺序连续编号；

3. 原文无编号的段落走回退规则（`APP1`、`INTRO`、`P-1`），不得自造章节号；

4. 补齐 `title_zh` / `text_zh`（档位需要时），术语查 `glossary_automotive.csv`；

5. 表格页与图注单独整理成 `detail_tables` / `figures`，不要把表格文字塞进正文。

### Step 5 表格与图片



* 每个复杂表格一个 Sheet，命名用实际含义（`Signal_DATA1`、`TB1_Signal`、`Deviations_APP1`），不用 `Tables1`。

* 表格结构进 `detail_tables`：`columns` + `rows`，`source_page` 与 `entry_ref` 必填。

* Sheet 数量超过 12 个 → 按主题聚合，并在 `Table_Index` 标注分组（详见 `references/table-formatting.md`）。

* 图片进 `figures`：`id`、`caption`、`page`、`entry_ref`、`file`（相对 `entries.json` 所在目录）。

### Step 6 生成 Excel



```
python scripts/build_xlsx.py --entries entries.json --out <文档号>_Compliance_Matrix.xlsx --profile bilingual
```

产物固定包含：`Cover`、`Compliance Matrix`、`Table_Index`（有表时）、明细 Sheet、`Figures`（有图时）、`Change_History`。

样式全部来自 `scripts/_styles.py`；`assets/template_compliance_matrix.xlsx` 由同一份代码生成，二者不会脱节。

配色按公司品牌色板执行（品牌主色 `#00893D`、强调 `#005E46`、辅助 `#73B281`/`#476E75`，正文 `#2C2C2C`/`#646464`），封面使用 `assets/brand/schaeffler-logo.png`。**改配色只改 `_styles.py` 后重新跑 `make_template.py`，不要手改单元格或模板文件**——手改会被下次生成覆盖。

### Step 7 校验（闸门）



```
python scripts/validate_matrix.py --entries entries.json --xlsx out.xlsx --pdf input.pdf
```



* 只验证 "与原文一致"，不验证 "原文本身对不对"—— 数值仍须人工逐项核对。

* 日志 `*_verification.md` 含：结论、阻断项、警告、章节树、逐页核对表、表格 / 图片清单，交给用户即审核凭据。

* 有 ERROR：改 `entries.json` → 重新 build → 重新 validate，**不要**手改 Excel 了事。

* 扫描页会提示 "无文字层无法自动比对"，这类页必须人工抽样核对。

### Step 8 交付

交付三件：Excel（本地 `.xlsx`）、校验日志、`entries.json`（便于下轮返工只改数据）。说明清楚 I/J 列留空给用户填状态与证据。



* 用产物交付工具把**本地文件路径**交出去，不在正文贴裸链接，也不生成在线副本。

* 不上传在线表格，不把任何 token / 表单 ID 拼成链接当产物。
* 用户后续要在线协作时，由用户自行上传；提醒内部超链接在部分在线表格可能失效。

## entries.json 契约（唯一中间表示）

`build_xlsx.py` 与 `validate_matrix.py` 只读这个文件，不再解析 PDF。字段：



| 字段 | 必填 | 说明 |
| ------------------------------------------------------------------------ | -- | ----------------------------------------------------------------------- |
| `source.pdf` / `doc_no` / `title` / `revision` / `language` / `pdf_type` | 是 | Cover 与校验用 |
| `profile` | 是 | `mono` / `bilingual` / `bilingual_rev` / `audit` |
| `entries[].section_no` | 是 | 原文点号或原子短横线编号 |
| `entries[].level` | 是 | 1 章 / 2 节 / 3 原子拆分条目 |
| `entries[].page` / `page_end` | 是 | PDF 物理页，跨页填 `page_end` |
| `entries[].title_en` / `title_zh` | 是 | 原文标题 / 译文标题（档位需要时） |
| `entries[].text_en` / `text_zh` | 是 | 原文 / 译文，原文必须与 PDF 一致 |
| `entries[].locator` | 建议 | `p5 ¶2` 一类可回查位置 |
| `entries[].table_ref` / `figure_ref` | 否 | 指向 `detail_tables.sheet` / `figures.id` |
| `entries[].needs_review` | 是 | 草稿为 true，核对完改 false |
| `detail_tables[]` | 否 | `sheet` `table_no` `caption` `source_page` `entry_ref` `columns` `rows` |
| `figures[]` | 否 | `id` `caption` `page` `entry_ref` `file` |
| `figure_inline` | 否 | true 时图片嵌进 J 列，默认 false（进 Figures Sheet） |

## 常见失败模式（都真实发生过）



| 现象 | 根因 | 正确做法 |
| ----------------------- | ----------------------- | -------------------------------------- |
| 主表只有 8 列、没有中文翻译 | 把 "可选" 当默认不做 | Step 2 先问，档位定死；H3 强制校验 |
| 用户返回 "中文翻译没做" | 生成后才想起补译 | 译文写在 `entries.json` 里，build 一次成型 |
| 拆分子条目用了 `2.1.1` 或 `2.2` | 编号规则含糊 | 原子条目一律短横线，`2.1-1` 紧跟 `2.1` |
| 9 张信号表挤在一个 Sheet | 规则只说 "复杂表格拆 Sheet" 没给粒度 | 一表一 Sheet + `Table_Index`；超过 12 个按主题聚合 |
| 父级重复子条目内容 | 拆分时图省事整段复制 | 父级只留概述，正文下沉 |
| 页码错位 | 用了印刷页码 | 一律记 PDF 物理页，印刷页写进 `locator` |
| 扫描件漏章 | 只看首页就开写 | `mixed_pages` 与 `scanned` 页逐页识读并回填 |
| 数值抄错（±3 → ±5） | 手工转录 | 校验脚本 5-gram 覆盖率 + 数值逐项核对 |
| 图片塞进正文列 | 没有归属规则 | 进 Figures 或 J 列，宽度 ≤350px |

## 交付清单



* [ ] Excel：档位列数正确、表头逐字一致、状态下拉与条件格式生效、筛选与冻结生效

* [ ] 双语档位：译文列 100% 非空，术语与词表一致

* [ ] 每个复杂表格独立 Sheet，且出现在 `Table_Index`、有返回主表链接

* [ ] 图片在 `Figures` 或 J 列，宽度合规

* [ ] `validate_matrix.py` exit 0；日志已交付

* [ ] `entries.json` 已保留

* [ ] 产物是本地 `.xlsx` 路径，未生成在线副本、未贴裸链接

* [ ] 已告知用户 I/J 列留空、数值需人工复核

## 命令速查



```
python scripts/detect_pdf_type.py input.pdf --out detect.json
python scripts/render_pages.py input.pdf --outdir pages --pages 1-6 --zoom 2.5
python scripts/render_pages.py input.pdf --outdir figures --pages 7 --crop 70,300,520,560 --quality 85
python scripts/extract_entries.py input.pdf --out entries.json
python scripts/build_xlsx.py --entries entries.json --out out.xlsx --profile bilingual
python scripts/validate_matrix.py --entries entries.json --xlsx out.xlsx --pdf input.pdf
python scripts/make_template.py            # 重新生成模板资产
python scripts/selftest.py                 # 改动规则后跑回归
```

## 资源索引



* `scripts/detect_pdf_type.py`：PDF 类型 + 语言 + 渲染建议

* `scripts/render_pages.py`：按倍率 / 裁剪渲染页面与图片

* `scripts/extract_entries.py`：生成 entries.json 草稿

* `scripts/build_xlsx.py`：按档位渲染工作簿

* `scripts/validate_matrix.py`：结构、链接、译文、原文一致性校验（闸门）

* `scripts/_styles.py` / `_common.py`：样式与公共能力的单一来源

* `scripts/make_template.py` / `scripts/make_sample.py` / `scripts/selftest.py`：模板、样张、回归

* `assets/template_compliance_matrix.xlsx`：模板资产（由 `make_template.py` 生成）

* `assets/glossary_automotive.csv`：术语表（新增术语请回写）
* `assets/brand/schaeffler-logo.png`：公司 logo（由品牌 SVG 光栅化，封面使用）

* `assets/samples/`：回归样张（PDF + entries.json + 图）

* `references/entry-splitting-rules.md`：拆分与编号规则

* `references/table-formatting.md`：表格 / 图片 / 超链接规范

* `references/output-profiles.md`：语言策略与四个列档位

* `references/pdf-layout-cases.md`：双列双语、跨页表、旋转页、修订标记等版式处理

* `references/verification-checklist.md`：校验项、阻断条件与日志

