import { build } from "esbuild";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const directory = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(import.meta.url);
const pdfjs = join(require.resolve("pdfjs-dist/package.json"), "..");
const temp = mkdtempSync(join(tmpdir(), "reqpilot-ui-"));
try {
  await build({
    absWorkingDir: directory,
    entryPoints: ["components.tsx"], bundle: true, minify: true, format: "esm",
    jsx: "automatic", target: "es2022", outfile: join(temp, "components.js"),
    define: { "process.env.NODE_ENV": '"production"' },
    legalComments: "inline",
    plugins: [{
      name: "local-workbench-host",
      setup(builder) {
        builder.onResolve({ filter: /shared\/api\/client$|^\.\.\/api\/client$/ }, () => ({
          path: join(directory, "client.ts"),
        }));
        builder.onResolve({ filter: /shared\/ui\/Brand$/ }, () => ({
          path: join(directory, "brand.tsx"),
        }));
        builder.onResolve({ filter: /pdf\.worker\.min\.mjs\?url$/ }, () => ({
          path: "worker", namespace: "asset-url",
        }));
        builder.onLoad({ filter: /.*/, namespace: "asset-url" }, () => ({
          contents: 'export default "/runtime/pdf.worker.min.mjs";',
        }));
      },
    }],
  });
  execFileSync(process.env.REQPILOT_BUILD_PYTHON || "python3",
    ["pack.py", temp, pdfjs, "../reqpilot-skill/workbench/runtime.zip"], { cwd: directory, stdio: "inherit" });
} finally {
  rmSync(temp, { recursive: true, force: true });
}
