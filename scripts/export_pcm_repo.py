#!/usr/bin/env python3
"""Build the KiCad PCM package and repository files for One Click Production.

Cross-platform replacement for export-kicad-pcm-repo.ps1. Unlike PowerShell's
Compress-Archive, zip entries always use forward slashes, so the package
installs on Linux and macOS as well as Windows.

Example (from the repo root, publishing to raw GitHub URLs):

    python3 scripts/export_pcm_repo.py --version 1.0.2 \
        --base-url https://raw.githubusercontent.com/yathAg/KiCAD_prod_plugin/main
"""

import argparse
import hashlib
import json
import os
import time
import zipfile
from collections import OrderedDict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = REPO_ROOT / "kicad_plugins" / "com_yatha_one_click_production"
SCHEMA_BASE = "https://gitlab.com/kicad/code/kicad/-/raw/master/kicad/pcm/schemas/pcm.v1.schema.json"
REQUIRED_FILES = ("__init__.py", "plugin.py", "icon.png")
# Fixed timestamp for zip entries so rebuilding unchanged sources gives the same sha256.
ZIP_DATE = (2026, 1, 1, 0, 0, 0)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=4, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def package_metadata(args) -> "OrderedDict[str, object]":
    contact = {"web": args.maintainer_web}
    return OrderedDict(
        [
            ("$schema", "https://go.kicad.org/pcm/schemas/v1"),
            ("name", "One Click Production"),
            ("description", "Runs JLC toolkit, schematic PDF, and top/bottom 3D images in one click."),
            (
                "description_full",
                "One click KiCad production flow for PCB projects: JLC toolkit generation using "
                "fabrication-toolkit-options.json, schematic PDF export, and 3D render export (TOP/BOT).",
            ),
            ("identifier", args.identifier),
            ("type", "plugin"),
            ("author", {"name": args.maintainer_name, "contact": contact}),
            ("maintainer", {"name": args.maintainer_name, "contact": contact}),
            ("license", "MIT"),
            ("resources", {"homepage": args.maintainer_web}),
            ("tags", ["kicad", "production", "jlcpcb"]),
        ]
    )


def version_entry(args) -> "OrderedDict[str, object]":
    return OrderedDict(
        [
            ("version", args.version),
            ("status", "stable"),
            ("kicad_version", args.kicad_version),
            ("runtime", "swig"),
            ("platforms", args.platforms),
        ]
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", required=True, help="package version, e.g. 1.0.2")
    ap.add_argument("--output-dir", type=Path, default=REPO_ROOT)
    ap.add_argument("--source-dir", type=Path, default=DEFAULT_SOURCE)
    ap.add_argument("--base-url", default="", help="URL the output dir is served at (default: file:// URL)")
    ap.add_argument("--identifier", default="com.github.yatha.kicad-prod-plugin")
    ap.add_argument("--maintainer-name", default="yatha")
    ap.add_argument("--maintainer-web", default="https://github.com/yatha")
    ap.add_argument("--kicad-version", default="9.0", help="minimum KiCad version")
    ap.add_argument("--platforms", nargs="+", default=["windows", "linux", "macos"])
    args = ap.parse_args()

    src = args.source_dir.resolve()
    for name in REQUIRED_FILES:
        if not (src / name).is_file():
            raise SystemExit(f"Missing required plugin file: {src / name}")

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    base = (args.base_url.strip() or out.as_uri()).rstrip("/")

    pkg_name = f"one-click-production-{args.version}.zip"
    pkg_path = out / pkg_name

    archive_meta = package_metadata(args)
    archive_meta["versions"] = [version_entry(args)]
    archive_meta_bytes = (json.dumps(archive_meta, indent=4, ensure_ascii=False) + "\n").encode("utf-8")

    entries = [(f"plugins/{name}", (src / name).read_bytes()) for name in REQUIRED_FILES]
    entries.append(("resources/icon.png", (src / "icon.png").read_bytes()))
    entries.append(("metadata.json", archive_meta_bytes))

    with zipfile.ZipFile(pkg_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, data in entries:
            info = zipfile.ZipInfo(arcname, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)

    entry = version_entry(args)
    entry["download_url"] = f"{base}/{pkg_name}"
    entry["download_sha256"] = sha256(pkg_path)
    entry["download_size"] = pkg_path.stat().st_size
    entry["install_size"] = sum(len(data) for _, data in entries)

    repo_meta = package_metadata(args)
    repo_meta["versions"] = [entry]
    packages_path = out / "packages.json"
    write_json(
        packages_path,
        OrderedDict([("$schema", f"{SCHEMA_BASE}#/definitions/PackageArray"), ("packages", [repo_meta])]),
    )

    now = int(time.time())
    repository_path = out / "repository.json"
    write_json(
        repository_path,
        OrderedDict(
            [
                ("$schema", f"{SCHEMA_BASE}#/definitions/Repository"),
                ("name", "yatha KiCad Production Plugins"),
                ("maintainer", {"name": args.maintainer_name, "contact": {"web": args.maintainer_web}}),
                (
                    "packages",
                    OrderedDict(
                        [
                            ("url", f"{base}/packages.json"),
                            ("sha256", sha256(packages_path)),
                            ("update_time_utc", time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now))),
                            ("update_timestamp", now),
                        ]
                    ),
                ),
            ]
        ),
    )

    print("PCM repository created:")
    for p in (repository_path, packages_path, pkg_path):
        print(f"  {os.path.relpath(p)}")


if __name__ == "__main__":
    main()
