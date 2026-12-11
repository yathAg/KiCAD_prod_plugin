# One Click Production (KiCad Action Plugin)

Runs this flow from KiCad PCB Editor in one click:

1. JLC Fabrication Toolkit generation (using `fabrication-toolkit-options.json`)
2. Schematic PDF export
3. 3D top/bottom image export

Defaults used for images:
- preset: `Production` (falls back to KiCad's default 3D view settings if that preset does not exist)
- quality: `basic`

Output folder:
- `<project>/production`

Expected environment:
- KiCad 9.0 or newer (Windows, Linux, macOS)
- Installed JLC plugin (`com_github_bennymeg_JLC-Plugin-for-KiCad`) in KiCad's 3rd-party plugins directory
