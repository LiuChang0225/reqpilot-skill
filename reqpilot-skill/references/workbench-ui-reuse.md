# ReqPilotX UI reuse — Skill workbench

Upstream: [ReqPilotX packages/workbench-ui](https://github.com/LiuChang0225/ReqPilotX/tree/2e31e75c94fe0b343aa397436736a785bdf923cf/packages/workbench-ui), pinned to `2e31e75c94fe0b343aa397436736a785bdf923cf`.

## Reuse vs adaptation
- **Direct source reuse:** selected CSS rules and tokens from `src/styles/index.css` and `src/styles/workbench.css`, copied verbatim into the self-contained HTML; the green compass symbol SVG from `src/assets/green-compass-v7/ReqPilotX-symbol-green.svg`.
- **Behavioral port:** `src/shared/ui/SplitWorkbench.tsx` (resize bounds, pointer, keyboard, reset, local layout), `src/features/extraction/SourceReviewToolbar.tsx` (search and review quick filters), and the hierarchy row styles.
- **Composition baseline:** the original-source review composition in `RequirementTreePanel.tsx` and `CandidateReviewWorkspace.tsx`: tree left, editable detail middle, PDF evidence right. Skill uses its own existing localhost API and entries.json contract.
- **Not reused at runtime:** React component bundle, host provider and full ReqPilotX routing/business UI. They require native workspace data and service contracts. A compact HTML adapter preserves no Node runtime/build requirement for engineers. Icons are equivalent inline strokes, not direct Lucide component imports.

## Scope
Only source document, source entry list/filter, review/edit, source page/real text localization, quality/coverage, save version, export Excel draft, optional Agent handoff. No project management, knowledge base, global settings, multi-stage extraction flow or independent model service.

## Acceptance
Chromium regression checks ordering, resizing, search/Enter selection, filter, source locator, save/resume and narrow screen horizontal overflow. CI produces a screenshot from the running app. Actual company Windows display and Copilot workflow remain to be validated. No visual claim of pixel-exact parity.
