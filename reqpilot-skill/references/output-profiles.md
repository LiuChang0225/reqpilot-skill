# 语言策略与列档位

翻译是**用户决定的功能**，不是默认动作。本文件定义怎么问、问完怎么落到列集上。

## 1. 决策规则

`detect_pdf_type.py` 给出 `language` 后：

| language | 默认建议 | 必须问的一句 | 选项 |
|---|---|---|---|
| `en` / `other` | 需要中文对照 | 原文为英文，是否需要中文标题 + 中文翻译？ | 需要（bilingual）/ 不需要（mono）/ 需要并加责任人与期限（audit） |
| `zh` | 不需要翻译 | 原文为中文，是否需要英文译文？ | 不需要（mono）/ 需要（bilingual_rev） |
| `bilingual` | 取决于业务语言 | 双列（如 SV/EN），用哪一列作原文？是否需要中文对照？ | 英文列 + 中文（bilingual）/ 英文列不翻译（mono）/ 中文列 + 英文（bilingual_rev） |

规则细化：
- 用户此前已明确说过翻译需求 → 直接定档，**不要重复问**，把结论写进 `entries.json` 的 `profile`。
- 一次只问一个决策点；选项写成 A/B 两条，不要用"是否上传文件"这类操作当选项。
- 无论用户选什么，`profile` 必须落在四个已实现档位之一，否则 `build_xlsx.py` 会拒绝执行。

## 2. 四个列档位

### mono（原文即目标语言）

| A | B | C | D | E | F | G | H | I |
|---|---|---|---|---|---|---|---|---|
| No. | Section No. | Section Title | Page | Original Requirement Text | Link to Detail | Compliance Status | Evidence / Remarks | Source Locator |

### bilingual（外文 → 中文，默认）

| A | B | C | D | E | F | G | H | I | J | K |
|---|---|---|---|---|---|---|---|---|---|---|
| No. | Section No. | Section Title | 中文标题 | Page | Original Requirement Text | 中文翻译 | Link to Detail | Compliance Status | Evidence / Remarks | Source Locator |

### bilingual_rev（中文 → 英文）

列位置与 bilingual 相同，表头反向：

| 列 | 表头 |
|---|---|
| C | Section Title (原文) |
| D | English Title |
| F | Original Requirement Text |
| G | English Translation |

### audit（外文 → 中文 + 责任人）

在 bilingual 基础上追加：

| 列 | 表头 |
|---|---|
| L | Owner / Due Date |

## 3. 状态取值（唯一字典）

`Compliant` / `Partially compliant` / `Non-compliant` / `N/A` / `TBD`，定义在 `scripts/_styles.py` 的 `STATUS_OPTIONS`，同时驱动：
- 状态下拉的取值列表
- 条件格式的配色（绿 / 琥珀 / 红 / 灰 / 蓝）
- `validate_matrix.py` 的 E6 校验

**改字典必须改代码**，不要在 Excel 里手工改下拉，否则下一轮重生成会被覆盖。

## 4. 要新增一个档位时

1. `scripts/_styles.py`：在 `PROFILES` 里加列键列表；若表头文案需要变，加进 `PROFILE_HEADERS`；
2. `scripts/build_xlsx.py` 与 `validate_matrix.py` 不需要改（都通过 `header_for` / `profile_headers` 读取）；
3. 在 `scripts/selftest.py` 加一条构建断言；
4. 在本文件补一张列结构表。

## 5. 列宽与冻结

列宽、对齐、字体都定义在 `_styles.py` 的 `COLUMNS`（宽度单位：字符）。冻结窗格固定为 `C2`（横向滚动时始终看得见 No. 与 Section No.），不要改成 `A2`，否则长标题文档失去参照。
