import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Dict, List, Tuple

import pcbnew  # type: ignore
import wx

# Newest first: used for default install and 3rd-party plugin folders.
_KICAD_VERSIONS = ("10.0", "9.0", "8.0")
_PYTHON_NAME = re.compile(r"^python(3(\.\d+)?)?(\.exe)?$")


def _imports_pcbnew(python_exe: str) -> bool:
    try:
        result = subprocess.run(
            [python_exe, "-c", "import pcbnew"],
            capture_output=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _windows_kicad_bins() -> List[str]:
    """KiCad bin folders on Windows: installed for all users, or for the current user only."""
    roots = [r"C:\Program Files\KiCad"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        roots.append(os.path.join(local, "Programs", "KiCad"))
    bins = [os.path.join(root, ver, "bin") for root in roots for ver in _KICAD_VERSIONS]
    return bins + [os.path.join(root, "bin") for root in roots]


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
        self.schematic_path = self._resolve_schematic()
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
            # The JLC toolkit's __init__.py registers a pcbnew ActionPlugin.
            # Outside the KiCad GUI that trips a wxWidgets assert
            # (action_plugin.cpp: PgmOrNull()); silence the assert dialog.
            "try:\n"
            "    import wx\n"
            "    wx.DisableAsserts()\n"
            "except Exception:\n"
            "    pass\n"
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
            retry_without_preset=True,
        )

    def _resolve_kicad_cli(self) -> str:
        exe_dir = os.path.dirname(sys.executable) if sys.executable else ""
        candidates: List[str] = []
        if exe_dir:
            candidates += [
                os.path.join(exe_dir, "kicad-cli.exe"),
                os.path.join(exe_dir, "kicad-cli"),
            ]
        on_path = shutil.which("kicad-cli")
        if on_path:
            candidates.append(on_path)
        candidates += [
            "/usr/bin/kicad-cli",
            "/usr/local/bin/kicad-cli",
            "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
        ]
        candidates += [os.path.join(folder, "kicad-cli.exe") for folder in _windows_kicad_bins()]

        for candidate in candidates:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        raise RuntimeError("kicad-cli not found (checked next to KiCad, PATH and default install folders).")

    def _resolve_kicad_python(self) -> str:
        candidates: List[str] = []

        if sys.executable:
            exe_dir = os.path.dirname(sys.executable)
            candidates.append(sys.executable)
            candidates.append(os.path.join(exe_dir, "python.exe"))
            candidates.append(os.path.join(exe_dir, "python3"))

        if os.name == "nt":
            candidates += [os.path.join(folder, "python.exe") for folder in _windows_kicad_bins()]
        else:
            # Inside pcbnew on Linux/macOS sys.executable is often the KiCad binary itself.
            # Distro packages install pcbnew for the system python3, which may not be the
            # first python3 on PATH (conda, pyenv, venvs), so the system paths come first.
            candidates += [
                "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
                "/usr/bin/python3",
                "/usr/local/bin/python3",
            ]
            on_path = shutil.which("python3")
            if on_path:
                candidates.append(on_path)

        checked: List[str] = []
        for candidate in candidates:
            if not candidate or candidate in checked or not os.path.isfile(candidate):
                continue
            checked.append(candidate)
            if not _PYTHON_NAME.match(os.path.basename(candidate).lower()):
                continue
            if os.name == "nt" or _imports_pcbnew(candidate):
                return candidate

        raise RuntimeError(
            "No Python interpreter that can import KiCad's pcbnew module was found. "
            f"sys.executable was: {sys.executable}; checked: {', '.join(checked) or 'none'}"
        )

    def _resolve_jlc_plugin_dir(self) -> str:
        search_roots: List[str] = []

        this_plugin_root = os.path.dirname(os.path.abspath(__file__))
        search_roots.append(os.path.dirname(this_plugin_root))

        for ver in _KICAD_VERSIONS:
            env_root = os.environ.get(f"KICAD{ver.split('.')[0]}_3RD_PARTY")
            if env_root:
                search_roots.append(os.path.join(env_root, "plugins"))

        home = os.path.expanduser("~")
        bases = [
            os.path.join(home, ".local", "share", "kicad"),
            os.path.join(home, ".var", "app", "org.kicad.KiCad", "data", "kicad"),
            os.path.join(home, "Documents", "KiCad"),
            os.path.join(home, "AppData", "Roaming", "KiCad"),
            os.path.join(home, "AppData", "Roaming", "kicad"),
        ]
        xdg = os.environ.get("XDG_DATA_HOME")
        if xdg:
            bases.insert(0, os.path.join(xdg, "kicad"))
        for base in bases:
            for ver in _KICAD_VERSIONS:
                search_roots.append(os.path.join(base, ver, "3rdparty", "plugins"))

        matches: List[str] = []
        seen = set()
        for root in search_roots:
            if not os.path.isdir(root):
                continue
            for name in sorted(os.listdir(root)):
                path = os.path.join(root, name)
                real = os.path.realpath(path)
                if real in seen or not os.path.isdir(path):
                    continue
                if os.path.isfile(os.path.join(path, "cli.py")) and os.path.isfile(
                    os.path.join(path, "__init__.py")
                ):
                    seen.add(real)
                    matches.append(path)

        if not matches:
            raise RuntimeError("Could not find the installed JLC plugin folder.")

        # Keep search order (this KiCad's plugin folder first, newest KiCad version next).
        preferred = [m for m in matches if ("bennymeg" in m.lower() or "jlc" in m.lower())]
        return preferred[0] if preferred else matches[0]

    def _resolve_schematic(self) -> str:
        # Hierarchical projects have several .kicad_sch files (root + sub-sheets).
        # The root sheet shares the board name; its PDF includes the full hierarchy.
        root = os.path.join(self.project_dir, f"{self.board_name}.kicad_sch")
        if os.path.isfile(root):
            return root

        entries = [f for f in os.listdir(self.project_dir) if f.lower().endswith(".kicad_sch")]
        if len(entries) == 1:
            return os.path.join(self.project_dir, entries[0])

        raise RuntimeError(
            f"Could not identify the root schematic in {self.project_dir}. "
            f"Expected '{self.board_name}.kicad_sch' next to the board file."
        )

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

    def _run_process(
        self,
        step: str,
        cmd: List[str],
        cwd: str = "",
        env: Dict[str, str] = None,
        retry_without_preset: bool = False,
    ) -> None:
        if retry_without_preset and "--preset" in cmd:
            try:
                self._run_process(step, cmd, cwd=cwd, env=env)
                return
            except RuntimeError:
                i = cmd.index("--preset")
                fallback = cmd[:i] + cmd[i + 2 :]
                self._append_log(f"{step}: retrying without '--preset {cmd[i + 1]}'")
                self._run_process(step, fallback, cwd=cwd, env=env)
                return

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
