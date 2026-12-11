# ReqPilot Skill

将技术规范 / 客户要求 PDF 转成可追溯的 Excel 合规矩阵。可在 GitHub Copilot 等支持 Agent Skills 的宿主中使用，也可选择本地原文审阅工作台。

> 宿主 Agent 需具备视觉识读能力（扫描页、图和复杂表格）。无视觉能力时仅能处理文字型 PDF，技能会先给出限制提醒。

## 使用
1. 将 `reqpilot-skill/` 复制到 `.github/skills/reqpilot-skill/`。
2. 从项目根目录安装依赖：`python -m pip install -r .github/skills/reqpilot-skill/requirements.txt`。
3. 在 Copilot 中说：“把这份技术规范生成双语合规矩阵，保留原文、页码和待复核项。”

## 可选工作台
```bash
python reqpilot-skill/scripts/workbench.py input.pdf --entries entries.json --outdir review-output
```
省略 `--entries` 时使用原有抽取器生成草稿。工作台在本机打开原始 PDF，并按阅读顺序展示可选择的文字、表格、图片和题注。可核对物理页与坐标，按需编辑矩阵条目、保存新版本并导出带来源追踪的 Excel 草稿。安装 Python 依赖即可使用预构建界面。

质量闸门：PASS / REVIEW_REQUIRED / FAIL。技术检查通过不等于产品合规或签核。扫描件和遗漏候选必须有真实人工处置记录。

详见 [安装说明](安装说明.md)、[Skill](reqpilot-skill/SKILL.md) 与 [工作台契约](reqpilot-skill/references/workbench-contract.md)。
