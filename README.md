# KiCad One Click Production Repository

This repository provides the KiCad Plugin and Content Manager (PCM) feed for the **One Click Production** plugin.

## What It Does
The plugin runs your production flow in one click:
- JLC/Fabrication Toolkit output generation
- schematic PDF export
- 3D top and bottom image export

Boards with several schematic sheets work: the PDF is made from `<board name>.kicad_sch` and includes all sheets.

## Prerequisite
Install the **JLC / Fabrication Toolkit** KiCad plugin first. This plugin depends on it.

## Platforms
KiCad 9.0 or newer (tested on 10.0) on Windows, Linux and macOS. The plugin finds:
- `kicad-cli` next to KiCad, on `PATH` (`/usr/bin/kicad-cli` for the Ubuntu PPA), or in the default install folder
  (on Windows: installed for all users, or for the current user only)
- KiCad's Python (`python.exe` on Windows; `python3` on Linux/macOS, the interpreter KiCad's `pcbnew` module is built for)
- the JLC toolkit in KiCad's 3rd-party plugin folder for 10.0, 9.0 or 8.0
  (`~/.local/share/kicad/<ver>/3rdparty/plugins` on Linux, `Documents\KiCad\<ver>\3rdparty\plugins` on Windows)

## Repository URL
In KiCad, open **Plugin and Content Manager** -> **Manage** and paste:

```text
https://raw.githubusercontent.com/yathAg/KiCAD_prod_plugin/main/repository.json
```

## Manual install (without PCM)
Copy `kicad_plugins/com_yatha_one_click_production/` to
`~/.local/share/kicad/10.0/3rdparty/plugins/com_github_yatha_kicad-prod-plugin/` (Linux) or the matching
`Documents\KiCad\10.0\3rdparty\plugins\` folder (Windows), then restart the PCB Editor.

## Building a release
```bash
python3 scripts/export_pcm_repo.py --version <x.y.z> \
    --base-url https://raw.githubusercontent.com/yathAg/KiCAD_prod_plugin/main
```
This writes `one-click-production-<x.y.z>.zip`, `packages.json` and `repository.json` in the repo root.
It works on any OS; `scripts/export-kicad-pcm-repo.ps1` is the older Windows-only builder.
