# ReqPilotX workbench source comparison

Upstream revision [2e31e75](https://github.com/LiuChang0225/ReqPilotX/tree/2e31e75c94fe0b343aa397436736a785bdf923cf/packages/workbench-ui).

| ReqPilotX implementation | ReqPilot Skill integration |
| --- | --- |
| `features/extraction/RequirementTreePanel.tsx` | The upstream panel binds project, capture, calibration and publication contracts. The existing local three-pane shell keeps its source-first composition, source kinds, original hierarchy and source focus. It binds to the generated source-block index. |
| `features/extraction/CandidateReviewWorkspace.tsx` | Upstream uses a candidate bootstrap and provider to mount the same panel. The Skill uses locally versioned matrix entries and human review records. |
| `features/restoration/StructuredTable.tsx` and `restorationModel.ts` | Direct component and geometry-model reuse through a React mount and local host context. The adapter passes physical segment grids, original spans, cell images and a PDF-page callback. A small hook exposes cell IDs for rectangle focus. Segments remain in document order, including intervening prose and captions. |
| `features/pdf/PdfViewerPage.tsx`, `overlayGeometry.ts`, `canvasRender.ts` | Direct viewer reuse with its PDF.js worker, text layer, zoom/fit, overlay focus and page messages. Local endpoints provide the exact original bytes and bundled font data. The host supplies source bounds and translates PDF double-click coordinates back to source IDs. |
| `shared/ui/SplitWorkbench.tsx` | Retains the existing adaptation for pointer and keyboard resize, width bounds, and reset. |
| `styles/index.css` and `workbench.css` | Reuses selected shell styles and tokens carried by the original Skill workspace. Table and PDF selectors are vendored from the pinned source with a small local layout layer. |

The React/PDF.js code is shipped as running static assets. From `ui-dev/`, developers can run `npm install` and `npm run build` (Node.js 22.12+ and Python 3). The bundle packages the pinned PDF.js worker, character maps and fonts. Its third-party license texts are inside `runtime.zip`. Engineers install only the Python requirements and copy the full `reqpilot-skill/` folder, including `workbench/runtime.zip`.

The comparative source review covers component and data-contract differences. The original full ReqPilotX deployment and corporate Windows/Copilot are separate runtime acceptance environments.
