# 表格 / 图片 / 超链接规范

所有结构由 `scripts/build_xlsx.py` 生成，样式取自 `scripts/_styles.py`。手工在 Excel 里改结构，下一轮重生成会被覆盖——要改就改代码或改 `entries.json`。

## 1. 表格处理（核心规则）

### 禁止
- ❌ 单元格内写 HTML 表格（`<table>`、`<tr>`、`<td>`）
- ❌ 用空格/换行拼假表格
- ❌ 把整张复杂表格压进一个单元格
- ❌ 多张不相关的长表挤在同一个 Sheet

### 必须：一个复杂表格一个独立 Sheet

| 表格类型 | 处理方式 |
|---|---|
| 单行参数列表（<5 行、≤4 列） | 留在主表，纯文本 |
| 信号 / 字节定义表 | 每个表一个 Sheet |
| 试验分组表 | 每个试验标准一个 Sheet |
| 偏差对照表 | 每个偏差标准一个 Sheet |
| 引用标准清单 | 单独一个 Sheet（整体不拆条） |

### Sheet 数量阈值（避免导航爆炸）

| 表格总数 | 处理 |
|---|---|
| ≤ 12 | 一表一 Sheet，`Table_Index` 全量登记 |
| > 12 | 一表一 Sheet 仍然保留，但 `Table_Index` 必须带"分组"列；同一主题连续表可合并到一个 Sheet，用表号小标题分隔 |
| > 20 | 必须聚合；`validate_matrix.py` 会给出提示（E12） |

### Sheet 命名

- 用"表号 + 主题"：`TB1_Signal`、`TB1901_TestGroups`、`APP1_Deviations`
- 长度 ≤ 31 字符，禁用 `\ / * ? : [ ]`
- 不用泛称：`CAN Tables`、`Sheet1`、`Tables` 一律不合格

### Sheet 内部结构（脚本已固定）

| 位置 | 内容 |
|---|---|
| A1（跨列合并） | 表号 + 表题，深绿加粗 12pt——表题独占一行，不会压到列头 |
| A2 | `← 返回主表`（超链接回主表 A1） |
| 同行最右列 | `Source: p8-9` |
| 第 3 行 | 列头（由 `detail_tables[].columns` 决定） |
| 第 4 行起 | 数据（`detail_tables[].rows`） |
| 冻结 | `A4` |
| 筛选 | 第 3 行起的表头区域 |

## 2. Table_Index（索引 Sheet）

有明细表时自动生成，列：

| Table No | Caption | Sheet | Source Page | Related Section | Go |
|---|---|---|---|---|---|

`Go` 列超链接直接跳到对应 Sheet 的 A1。它的作用是"一张纸看全册有几张表、分别在哪一页"，评审时先看这张表。

## 3. 图片处理

### 默认：进 Figures Sheet

| Figure ID | Caption | Source Page | Used In | Image |
|---|---|---|---|---|

- `Figure ID` 用 `Fig1`、`Fig2`；`Used In` 填引用它的条款号
- 图片宽度上限 **350px**，等比缩放；行高按"像素高 × 0.75 + 4"自动计算
- 文件按 `figures/Fig1_temperature_profile.png` 命名，路径写在 `entries.json`（相对它所在目录）

### 例外：内联到主表 J 列

仅当用户明确要求"图片就在条目旁边"或全书只有 1–2 张图时使用：
- `entries.json` 里设 `"figure_inline": true`
- 宽度同样 ≤350px；行高自动撑到图片高度
- 内联后主表行高会很大，`Ctrl+F` 检索体验变差，正式评审场景不推荐

### 裁剪方法

```bash
python scripts/render_pages.py input.pdf --outdir figures --pages 7 --crop 70,300,520,560 --quality 85
```

`--crop` 单位是 PDF 点（pt），原点左上角；`--quality` 输出 JPEG，体积通常是 PNG 的 1/5。裁完看一眼：图注、坐标轴、单位不能裁掉。

## 4. 超链接（双向）

- 主表 `Link to Detail` 列 → 明细 Sheet 的 `A1`；无表的条目留空
- 明细 Sheet `A2` → 主表 `A1`（A1 是表题，A2 才是返回链接）
- `Table_Index` 的 `Go` → 明细 Sheet `A1`
- 主表引用图片时，`Evidence / Remarks` 列写 `→ 图: Fig1` 链到 `Figures` Sheet 对应行
- 样式：`005E46`（brand forest）下划线，**不填底色**——让链接靠颜色区分，斑马纹不被切开；不要用 `=HYPERLINK()` 公式，兼容性差

> 兼容性提示：Excel / WPS 桌面版均支持 `#'Sheet'!A1` 内部链接，**本技能的默认交付就是本地 xlsx，内链可直接用**。若用户把工作簿上传到在线表格平台，内链可能失效，此时改为"Sheet 名 + 单元格"文字说明，并在 `Table_Index` 里列出。

## 5. 状态列（合规矩阵的"可用性核心"）

| 项目 | 要求 |
|---|---|
| 取值 | `Compliant` / `Partially compliant` / `Non-compliant` / `N/A` / `TBD` |
| 数据验证 | 列表下拉，覆盖全部数据行 |
| 条件格式 | 品牌色一一对应：`#E6F3EB`/`#005E46`、`#FCF3D9`/`#7A5C00`、`#FAE6E7`/`#B00A12`、`#EBEBEB`/`#646464`、`#EDF0F1`/`#476E75` |
| 筛选 | 主表启用 autofilter，便于按状态归并 |
| 冻结 | `C2` |

`validate_matrix.py` 的 E6 会逐项检查；缺任一项即阻断。

## 6. 列宽参考（由 `_styles.py` 统一）

| 列 | 宽度（字符） |
|---|---|
| No. | 6 |
| Section No. | 12 |
| Section Title | 34 |
| 中文标题 | 22 |
| Page | 9 |
| Original Requirement Text | 62 |
| 中文翻译 | 52 |
| Link to Detail | 24 |
| Compliance Status | 16 |
| Evidence / Remarks | 28 |
| Source Locator | 18 |

## 7. 其他工作表

| Sheet | 用途 |
|---|---|
| Cover | 文档号、版本、来源 PDF、PDF 类型、语言、档位、条目数、生成时间、状态图例 |
| Change_History | `Date / Version / Change / Author`，首行由脚本预填，后续人工追加 |
| Figures | 图片与引用关系 |

> 审计场景建议保留 `Cover` 与 `Change_History`：评审要看到"这是哪一版转换、谁转的、改过几次"。
