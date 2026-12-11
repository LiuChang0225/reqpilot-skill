import { createRoot } from "react-dom/client";
import { PdfViewerPage } from "./upstream/features/pdf/PdfViewerPage";
import { StructuredTable } from "./upstream/features/restoration/StructuredTable";
import { WorkbenchHostContext } from "./upstream/features/workspace/WorkbenchHostContext";
import type { StructuredTableModel } from "./upstream/features/restoration/restorationModel";

export function mountTable(
  element: HTMLElement, table: StructuredTableModel, digest: string,
  token: string, onPageChange: (page: number) => void,
) {
  const host = {
    readOnly: true,
    pdfViewerUrl: () => "/pdf-viewer",
    resourceUrl: (path: string) => {
      const url = new URL(path, location.origin);
      url.searchParams.set("token", token);
      return "/api/crop?" + url.searchParams.toString();
    },
  };
  const root = createRoot(element);
  root.render(
    <WorkbenchHostContext.Provider value={host}>
      <StructuredTable table={table} tables={[table]} fitContainer
        projectId="local" documentId="source" sourceSha256={digest}
        onPageChange={onPageChange} initialRowLimit={80} />
    </WorkbenchHostContext.Provider>,
  );
  return () => root.unmount();
}

const viewer = document.getElementById("viewer-root");
if (viewer) {
  createRoot(viewer).render(<PdfViewerPage />);
  // A double click identifies a displayed point without replacing text selection or zoom.
  viewer.addEventListener("dblclick", (event) => {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const wrap = target.closest(".pdf-canvas-wrap");
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    if (!(rect.width > 0 && rect.height > 0)) return;
    window.parent.postMessage({
      type: "reqpilot-pdf-point",
      x: (event.clientX - rect.left) / rect.width,
      y: (event.clientY - rect.top) / rect.height,
    }, location.origin);
  });
}
