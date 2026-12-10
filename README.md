# ReqPilot Skill

将技术规范 / 客户要求 PDF 转成可追溯的 Excel 合规矩阵。可在 GitHub Copilot 等支持 Agent Skills 的宿主中使用，也可选择本地原文审阅工作台。

## 使用
1. 将 `reqpilot-skill/` 复制到 `.github/skills/reqpilot-skill/`。
2. 从项目根目录安装依赖：`python -m pip install -r .github/skills/reqpilot-skill/requirements.txt`。
3. 在 Copilot 中说：“把这份技术规范生成双语合规矩阵，保留原文、页码和待复核项。”

## 可选工作台
```bash
python reqpilot-skill/scripts/workbench.py input.pdf --entries entries.json --outdir review-output
```
省略 `--entries` 时使用原有抽取器生成草稿。工作台仅监听本机，支持 PDF 原文定位、条目编辑、页覆盖核对、保存新版本和 Excel 草稿导出；不调用独立模型或云端服务。

质量闸门：PASS / REVIEW_REQUIRED / FAIL。技术检查通过不等于产品合规或签核。扫描件和遗漏候选必须有真实人工处置记录。

详见 [安装说明](安装说明.md)、[Skill](reqpilot-skill/SKILL.md) 与 [工作台契约](reqpilot-skill/references/workbench-contract.md)。
