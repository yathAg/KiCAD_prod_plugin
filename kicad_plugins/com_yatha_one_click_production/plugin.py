import json
import os
import subprocess
import sys
import tempfile
from typing import Callable, Dict, List, Tuple

import pcbnew  # type: ignore
import wx


class OneClickProductionPlugin(pcbnew.ActionPlugin):
    def __init__(self):
        self.name = "One Click Production"
        self.category = "Manufacturing"
        self.description = "Run JLC toolkit + schematic PDF + 3D top/bottom images"
        self.pcbnew_icon_support = hasattr(self, "show_toolbar_button")
        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        self.icon_file_name = icon_path
        self.dark_icon_file_name = icon_path
        self.show_toolbar_button = True

    def Run(self):
        board = pcbnew.GetBoard()
        board_path = board.GetFileName() if board else ""
        if not board_path:
            wx.MessageBox(
                "Save the PCB first before running One Click Production.",
                "One Click Production",
                wx.OK | wx.ICON_WARNING,
            )
            return

        runner = _ProductionRunner(board_path)
        steps: List[Tuple[str, Callable[[], None]]] = [
            ("JLC Toolkit generation", runner.run_jlc_toolkit),
            ("Schematic PDF export", runner.run_schematic_pdf),
            ("3D top image render", lambda: runner.run_render("top")),
            ("3D bottom image render", lambda: runner.run_render("bottom")),
        ]

        progress = wx.ProgressDialog(
            "One Click Production",
            "Preparing...",
            maximum=len(steps),
            parent=None,
            style=wx.PD_APP_MODAL | wx.PD_ELAPSED_TIME | wx.PD_AUTO_HIDE,
        )

        try:
            for idx, (label, action) in enumerate(steps, start=1):
                progress.Update(idx - 1, label)
                action()
            progress.Update(len(steps), "Done")
            pcbnew.Refresh()
            wx.MessageBox(
                "Production flow completed.\n\n"
                f"Output: {runner.production_dir}",
                "One Click Production",
                wx.OK | wx.ICON_INFORMATION,
            )
        except Exception as exc:
            wx.MessageBox(
                "Production flow failed.\n\n" f"{exc}",
                "One Click Production",
                wx.OK | wx.ICON_ERROR,
            )
        finally:
            progress.Destroy()


class _ProductionRunner:
    def __init__(self, board_path: str):
        self.board_path = os.path.abspath(board_path)
        self.project_dir = os.path.dirname(self.board_path)
        self.board_name = os.path.splitext(os.path.basename(self.board_path))[0]
        self.schematic_path = self._resolve_single_file(self.project_dir, ".kicad_sch")
        self.production_dir = os.path.join(self.project_dir, "production")
        self.python_exe = self._resolve_kicad_python()
        self.kicad_cli = self._resolve_kicad_cli()
        self.jlc_plugin_dir = self._resolve_jlc_plugin_dir()

        os.makedirs(self.production_dir, exist_ok=True)
        self._append_log("=== One Click Production Start ===")
        self._append_log(f"Board: {self.board_path}")
        self._append_log(f"Schematic: {self.schematic_path}")
        self._append_log(f"Production: {self.production_dir}")
        self._append_log(f"KiCad CLI: {self.kicad_cli}")
        self._append_log(f"KiCad Python: {self.python_exe}")
        self._append_log(f"JLC Plugin: {self.jlc_plugin_dir}")

    def run_jlc_toolkit(self) -> None:
        options_args = self._build_jlc_option_args()
        bootstrap_code = (
            "import importlib.util, os, runpy, sys\n"
            "pkg_name = '_kicad_jlc_toolkit'\n"
            "pkg_dir = os.environ['JLC_TOOLKIT_DIR']\n"
            "spec = importlib.util.spec_from_file_location("
            "pkg_name, os.path.join(pkg_dir, '__init__.py'), "
            "submodule_search_locations=[pkg_dir])\n"
            "if spec is None or spec.loader is None:\n"
            "    raise RuntimeError(f'Unable to load package from {pkg_dir}')\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "sys.modules[pkg_name] = mod\n"
            "spec.loader.exec_module(mod)\n"
            "sys.argv = ['cli.py'] + sys.argv[1:]\n"
            "runpy.run_module(pkg_name + '.cli', run_name='__main__')\n"
        )

        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".py", encoding="ascii") as tf:
            tf.write(bootstrap_code)
            bootstrap_path = tf.name

        env = os.environ.copy()
        env["JLC_TOOLKIT_DIR"] = self.jlc_plugin_dir

        try:
            self._run_process(
                "JLC Toolkit generation",
                [self.python_exe, bootstrap_path, "--path", self.board_path] + options_args,
                cwd=self.jlc_plugin_dir,
                env=env,
            )
        finally:
            try:
                os.remove(bootstrap_path)
            except OSError:
                pass

    def run_schematic_pdf(self) -> None:
        pdf_path = os.path.join(self.production_dir, f"{self.board_name}.pdf")
        self._run_process(
            "Schematic PDF export",
            [self.kicad_cli, "sch", "export", "pdf", "--output", pdf_path, self.schematic_path],
        )

    def run_render(self, side: str) -> None:
        suffix = "TOP" if side == "top" else "BOT"
        out_path = os.path.join(self.production_dir, f"{self.board_name}_{suffix}.jpg")
        self._run_process(
            f"3D render ({side})",
            [
                self.kicad_cli,
                "pcb",
                "render",
                "--output",
                out_path,
                "--side",
                side,
                "--width",
                "2200",
                "--height",
                "1400",
                "--preset",
                "Production",
                "--quality",
                "basic",
                "--background",
                "opaque",
                self.board_path,
            ],
        )

    def _resolve_kicad_cli(self) -> str:
        candidates = [
            os.path.join(os.path.dirname(sys.executable), "kicad-cli.exe"),
            r"C:\Program Files\KiCad\9.0\bin\kicad-cli.exe",
            r"C:\Program Files\KiCad\8.0\bin\kicad-cli.exe",
            r"C:\Program Files\KiCad\bin\kicad-cli.exe",
        ]
        for candidate in candidates:
            if os.path.isfile(candidate):
                return candidate
        raise RuntimeError("kicad-cli.exe not found.")

    def _resolve_kicad_python(self) -> str:
        candidates = []

        if sys.executable:
            candidates.append(sys.executable)
            candidates.append(os.path.join(os.path.dirname(sys.executable), "python.exe"))

        candidates.extend(
            [
                r"C:\Program Files\KiCad\9.0\bin\python.exe",
                r"C:\Program Files\KiCad\8.0\bin\python.exe",
                r"C:\Program Files\KiCad\bin\python.exe",
            ]
        )

        for candidate in candidates:
            if not candidate:
                continue
            if not os.path.isfile(candidate):
                continue
            name = os.path.basename(candidate).lower()
            if name in ("python.exe", "python3.exe", "python"):
                return candidate

        raise RuntimeError(
            f"KiCad Python interpreter not found. sys.executable was: {sys.executable}"
        )

    def _resolve_jlc_plugin_dir(self) -> str:
        search_roots = []

        this_plugin_root = os.path.dirname(os.path.abspath(__file__))
        search_roots.append(os.path.dirname(this_plugin_root))

        home = os.path.expanduser("~")
        search_roots.append(os.path.join(home, "Documents", "KiCad", "9.0", "3rdparty", "plugins"))
        search_roots.append(os.path.join(home, "AppData", "Roaming", "KiCad", "9.0", "3rdparty", "plugins"))
        search_roots.append(os.path.join(home, "AppData", "Roaming", "kicad", "9.0", "3rdparty", "plugins"))

        matches: List[str] = []
        for root in search_roots:
            if not os.path.isdir(root):
                continue
            for name in os.listdir(root):
                path = os.path.join(root, name)
                if not os.path.isdir(path):
                    continue
                if os.path.isfile(os.path.join(path, "cli.py")) and os.path.isfile(
                    os.path.join(path, "__init__.py")
                ):
                    matches.append(path)

        if not matches:
            raise RuntimeError("Could not find the installed JLC plugin folder.")

        preferred = [m for m in matches if ("bennymeg" in m.lower() or "jlc" in m.lower())]
        if len(preferred) == 1:
            return preferred[0]
        if preferred:
            return sorted(preferred)[0]
        return sorted(matches)[0]

    def _resolve_single_file(self, folder: str, ext: str) -> str:
        entries = [f for f in os.listdir(folder) if f.lower().endswith(ext.lower())]
        if len(entries) != 1:
            raise RuntimeError(f"Expected exactly one '{ext}' file in {folder}, found {len(entries)}.")
        return os.path.join(folder, entries[0])

    def _build_jlc_option_args(self) -> List[str]:
        config_path = os.path.join(self.project_dir, "fabrication-toolkit-options.json")
        if not os.path.isfile(config_path):
            return []

        with open(config_path, "r", encoding="utf-8") as f:
            opts: Dict[str, object] = json.load(f)

        args: List[str] = []

        archive_name = opts.get("ARCHIVE_NAME")
        if archive_name:
            args += ["--archiveName", str(archive_name)]

        extra_layers = opts.get("EXTRA_LAYERS")
        if extra_layers:
            args += ["--additionalLayers", str(extra_layers)]

        if opts.get("ALTERNATIVE_EDGE_CUT") is True:
            args.append("--user2AltVCut")
        if opts.get("EXTEND_EDGE_CUT") is True:
            args.append("--user1VCut")
        if opts.get("AUTO TRANSLATE") is True:
            args.append("--autoTranslate")
        if opts.get("AUTO FILL") is True:
            args.append("--autoFill")
        if opts.get("EXCLUDE DNP") is True:
            args.append("--excludeDNP")
        if opts.get("ALL_ACTIVE_LAYERS") is True:
            args.append("--allActiveLayers")

        if opts.get("OPEN BROWSER") is True or opts.get("OPEN_BROWSER") is True:
            args.append("--openBrowser")
        if opts.get("NO_BACKUP_OPT") is True:
            args.append("--noBackup")

        return args

    def _run_process(self, step: str, cmd: List[str], cwd: str = "", env: Dict[str, str] = None) -> None:
        actual_cwd = cwd if cwd else self.project_dir
        self._append_log(f"--- {step} ---")
        self._append_log(f"CMD: {' '.join(cmd)}")
        self._append_log(f"CWD: {actual_cwd}")

        result = subprocess.run(
            cmd,
            cwd=actual_cwd,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

        if result.stdout:
            self._append_log(result.stdout.rstrip())
        if result.stderr:
            self._append_log(result.stderr.rstrip())

        if result.returncode != 0:
            tail = (result.stderr or result.stdout or "").strip()
            if len(tail) > 1200:
                tail = tail[-1200:]
            raise RuntimeError(f"{step} failed (exit code {result.returncode}).\n{tail}")

    def _append_log(self, line: str) -> None:
        _ = line
