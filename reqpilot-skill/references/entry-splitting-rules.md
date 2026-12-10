# 条目原子化拆分与编号规则

本文件覆盖：编号约定与校验强制项、拆分原则、拆分粒度、排序、无编号回退、层级样式、常见模式、自检。

- 1. 编号约定（校验脚本强制的规则）
- 2. 拆分原则
- 3. 拆分粒度参考
- 4. 排序规则
- 5. 原文没有编号时怎么办（回退规则）
- 6. 层级视觉区分
- 7. 常见拆分模式
- 8. 拆分后的自检三问

## 1. 编号约定（校验脚本强制的规则）

| 格式 | 含义 | 示例 |
|---|---|---|
| `X.Y` / `X.Y.Z` | 原文编号（点号连接） | `2.1`、`3.3.1` |
| `X.Y-N` | 原子拆分条目（短横线连接） | `2.1-1`、`3.3.1-5` |
| `APP1` / `APPA` | 附录（Annex / Appendix） | `APPA`、`APP1-2` |
| `INTRO` / `INTRO-1` | 前言、修订说明等无编号章节 | `INTRO-1` |
| `N.0` | 章（level 1） | `1.0`、`13.0` |

`validate_matrix.py` 会检查：
- 短横线编号必须 `level = 3`，点号编号必须 `level = 1 或 2`；
- 每个 `X.Y-N` 的父条目 `X.Y` 必须**先出现**；
- 同一父级下的 N 必须 `1..k` 连续、不缺不乱序；
- 编号不得重复；
- `level = 1` 只允许 `N.0` / `APPx` / `INTRO`。

## 2. 拆分原则

### 2.1 父级只放概述

父级条目（如 `2.1`）只保留一句话引言或范围说明，不重复子条目的具体数值。

**错误**（父级重复子内容）：

```
2.1 Measuring range and accuracy
  Measurement range: 0...3000ppm
  +/- 3ppm in 0...100ppm (ATS)
  +/- 5ppm in 0...100ppm (EO)
```

**正确**（父级只放概述）：

```
2.1 Measuring range and accuracy
  Required accuracy depends on mounting position.

2.1-1 Sensor mounted at ATS
  Measurement range: 0...3000ppm / +/- 3ppm in 0...100ppm

2.1-2 Sensor mounted at EO
  Measurement range: 0...3000ppm / +/- 5ppm in 0...100ppm
```

### 2.2 必须拆分的情况

- 并列的安装位置 / 配置（ATS vs EO、4-pin vs 6-pin）
- 独立的信号 / 报文定义（每个 CAN message 一条）
- 独立的试验项目（每个试验条件一条）
- 独立的偏差 / 例外说明（每个条款偏差一条）
- 多参数并列（电压、电流、短路保护分别拆条）
- 同一句里用 `or` / `;` / `a) b)` 列出的并列要求

### 2.3 不要拆分的情况

- 引用标准清单：保持整体，或整体进一个 Sheet（不逐标准拆条）
- 定义 / 缩写表：整体一条，或按术语成表进独立 Sheet
- 一句话内的限定条件（"在 23 °C 下"）：属于同一要求，不要拆成两条

## 3. 拆分粒度参考

| 原文章节类型 | 拆分粒度 |
|---|---|
| 性能参数（精度/范围/响应时间） | 按安装位置、信号类型拆分 |
| 通信协议 | 按每个报文/信号定义拆分 |
| 电气接口 | 按引脚、电源、接地分别拆分 |
| 机械尺寸 | 按 ECU、传感器元件、螺纹分别拆分 |
| 环境要求 | 按每个试验项目拆分 |
| 引用标准 | 保持整体，不拆分 |
| 文档 / 记录要求 | 按文件类型拆分，保留期限并入同一条 |

## 4. 排序规则

- 子条目紧跟父条目下方；
- 按原文出现顺序排列；
- 同一父级下的子条目用 `-1`, `-2`, `-3` 连续编号；
- 跨页条款的 `page` 记起始页，结束页写 `page_end`。

## 5. 原文没有编号时怎么办（回退规则）

扫描件、老标准、内部规范经常没有严格编号体系。禁止自造章节号，按下面回退：

| 原文形态 | 采用编号 | level |
|---|---|---|
| 有正式编号 `3.1` | `3.1` | 2 |
| 只有章标题、无节 | `3.0` | 1 |
| 附录 `Annex A` / `Appendix 1` | `APPA` / `APP1` | 1 |
| 附录内的条款 | `APPA-1`、`APP1-2` | 3 |
| 前言、修订说明、目录后的说明 | `INTRO-1` | 3 |
| 完全无编号的独立要求段落 | `P-1`、`P-2` | 3 |
| 无编号段落下再细分 | `P-1-1`（不建议；能合并就合并） | — |

配套要求：
- 用了回退编号，`locator` 必须写清依据，例如 `p4 ¶2（原文无编号）`；
- `P-` 序列在整个文档内连续，不按页重置；
- 回退编号不得与真实编号冲突（如文档里已有 `P1` 章节名，改用 `UNNUM-1`）。

## 6. 层级视觉区分（由脚本自动施加，不要在 Excel 里手改）

| 层级 | 字体 | 底色 |
|---|---|---|
| Level 1（章 `N.0`） | 森林绿粗体 `#005E46` | 浅绿 `#E6F3EB` |
| Level 2（节 `X.Y`） | 常规 `#2C2C2C` | 斑马纹 `#F5F5F5` |
| Level 3（拆分 `X.Y-N`） | 小一号 `#646464`（9pt） | 斑马纹 `#F5F5F5` |

## 7. 常见拆分模式

**模式 A：按安装位置**

```
X.1 Performance
X.1-1 Position A requirements
X.1-2 Position B requirements
X.1-3 Trade-off note
```

**模式 B：按报文**

```
X.Y.1 Communication
X.Y.1-1 Basic parameters (baud rate, protocol)
X.Y.1-2 Message 1: ID + byte layout
X.Y.1-3 Message 2: ID + byte layout
X.Y.1-4 Diagnostic message
```

**模式 C：按试验项目**

```
X.3 Environmental tests
X.3-1 Test group 1 (electrical loads)
X.3-2 Test group 2 (EMC)
X.3-3 Test group 3 (mechanical)
```

**模式 D：按偏差**

```
APP1 Deviations
APP1-1 Deviation to §3.1 (reduced temperature range)
APP1-2 Deviation to §5.2 (alternative connector)
```

## 8. 拆分后的自检三问

1. 每条子条目是否只包含**一个**可判定合规的要求？
2. 父条目是否已经**不再重复**子条目内容？
3. 随机抽 3 条，能否在 PDF 里一眼找到出处（页码 + locator）？
