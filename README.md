# KiCad PCM Repository - One Click Production

This folder contains a KiCad custom repository for Plugin and Content Manager (PCM).

Files:
- repository.json
- packages.json
- one-click-production-1.0.1.zip

Current base URL:
- https://raw.githubusercontent.com/yathAg/KiCAD_prod_plugin/main

Usage in KiCad:
1. Open Plugin and Content Manager.
2. Click Manage.
3. Paste this exact repository URL:
   https://raw.githubusercontent.com/yathAg/KiCAD_prod_plugin/main/repository.json

If you publish this folder to GitHub Pages or raw GitHub URLs, rerun:

powershell -ExecutionPolicy Bypass -File scripts\export-kicad-pcm-repo.ps1 -OutputDir "C:\Users\yatha\Desktop\VSD\KiCAD_prod_plugin" -BaseUrl "https://your-host/path"

