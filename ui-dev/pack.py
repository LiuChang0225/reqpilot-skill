"""Package the offline browser runtime deterministically."""

from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

build, pdfjs, output = map(Path, sys.argv[1:])
files = {
    "components.js": build / "components.js",
    "pdf.worker.min.mjs": pdfjs / "build" / "pdf.worker.min.mjs",
    "table.css": Path("upstream/styles/table.css"),
    "viewer.css": Path("upstream/styles/pdf.css"),
    "licenses/pdfjs.txt": pdfjs / "LICENSE",
}
for name in ("react", "react-dom", "scheduler", "lucide-react"):
    files[f"licenses/{name}.txt"] = pdfjs.parent / name / "LICENSE"
for folder in ("cmaps", "standard_fonts"):
    for path in (pdfjs / folder).iterdir():
        if path.is_file():
            files[f"{folder}/{path.name}"] = path
with ZipFile(output, "w") as archive:
    for name, path in sorted(files.items()):
        archive.writestr(ZipInfo(name), path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=9)
