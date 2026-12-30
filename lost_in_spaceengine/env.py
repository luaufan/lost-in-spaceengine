"""Portable isolated 1920x1080 off-screen SpaceEngine environment (Linux Steam Proton + Xvfb + VirtualGL)."""

from __future__ import annotations

import ctypes
import os
import pathlib
import re
import shutil
import signal
import subprocess
import time
from typing import Optional

from .coords import (
    CameraPose,
    SaveState,
    SpawnSpec,
    build_pose_teleport_script,
    build_save_user_cfg,
    build_teleport_script,
    ly_to_pc,
    parse_save_cfg,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
WIDTH = 1920
HEIGHT = 1080
DEG_PER_SEC_TURN = 38.0
DEG_PER_SEC_ROLL = 38.0

# Clean 6-DOF look/fly bindings; every other SpaceEngine binding is wiped to "" for strict anti-cheat lockdown.
BENCH_KEY_REBINDS = {
    "Console": ("F12", ""),
    "CamMoveForward": ("W", ""),
    "CamMoveBack": ("S", ""),
    "CamMoveLeft": ("A", ""),
    "CamMoveRight": ("D", ""),
    "CamMoveUp": ("R", ""),
    "CamMoveDown": ("F", ""),
    "CamTurnLeft": ("J", ""),
    "CamTurnRight": ("L", ""),
    "CamTurnUp": ("I", ""),
    "CamTurnDown": ("K", ""),
    "CamTurnCCW": ("Q", ""),
    "CamTurnCW": ("E", ""),
    "CamStopMotion": ("Z", ""),
    "CamStopRotation": ("X", ""),
    "ZoomIn": ("Page Up", ""),
    "ZoomOut": ("Page Down", ""),
    "ResetZoom": ("Home", ""),
    "CamIncSpeed": ("+", ""),
    "CamDecSpeed": ("-", ""),
}

ALLOWED_AGENT_KEYS = {
    "w": b"w",
    "s": b"s",
    "a": b"a",
    "d": b"d",
    "r": b"r",
    "f": b"f",
    "j": b"j",
    "l": b"l",
    "i": b"i",
    "k": b"k",
    "q": b"q",
    "e": b"e",
    "z": b"z",
    "x": b"x",
    "Page_Up": b"Page_Up",
    "Page_Down": b"Page_Down",
    "Home": b"Home",
    "plus": b"plus",
    "minus": b"minus",
}


def discover_steam_dir() -> pathlib.Path:
    env_val = os.environ.get("STEAM_DIR")
    if env_val:
        return pathlib.Path(env_val).expanduser().resolve()
    candidates = [
        pathlib.Path.home() / ".steam/debian-installation",
        pathlib.Path.home() / ".local/share/Steam",
        pathlib.Path.home() / ".steam/steam",
    ]
    for c in candidates:
        if (c / "steamapps").exists():
            return c.resolve()
    raise FileNotFoundError("Steam directory not found. Set STEAM_DIR to your Steam installation path.")


def discover_spaceengine_dir(steam_dir: pathlib.Path) -> pathlib.Path:
    env_val = os.environ.get("SPACEENGINE_DIR")
    if env_val:
        return pathlib.Path(env_val).expanduser().resolve()
    cand = steam_dir / "steamapps/common/SpaceEngine"
    if (cand / "system/SpaceEngine.exe").exists():
        return cand.resolve()
    raise FileNotFoundError("SpaceEngine.exe not found. Set SPACEENGINE_DIR to your SpaceEngine install directory.")


def discover_proton_dir(steam_dir: pathlib.Path) -> pathlib.Path:
    env_val = os.environ.get("PROTON_DIR")
    if env_val:
        return pathlib.Path(env_val).expanduser().resolve()
    common = steam_dir / "steamapps/common"
    preferred = ["Proton - Experimental", "Proton 10.0", "Proton 9.0 (Beta)", "Proton 9.0"]
    for name in preferred:
        p = common / name
        if (p / "proton").exists():
            return p.resolve()
    for p in sorted(common.glob("Proton*")):
        if (p / "proton").exists():
            return p.resolve()
    raise FileNotFoundError("Steam Proton not found. Set PROTON_DIR to your Proton directory.")


def discover_deps_root() -> Optional[pathlib.Path]:
    env_val = os.environ.get("SPACEENGINE_BENCH_DEPS")
    if env_val:
        p = pathlib.Path(env_val).expanduser().resolve()
        if p.exists():
            return p
    for cand in [
        REPO_ROOT / ".deps/root",
        REPO_ROOT.parent / "spaceengine-bench/.deps/root",
    ]:
        if cand.exists():
            return cand.resolve()
    return None


def resolve_binary(name: str, deps_root: Optional[pathlib.Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    if deps_root:
        cand = deps_root / "usr/bin" / name
        if cand.exists():
            return str(cand)
    raise FileNotFoundError(
        f"Required binary {name!r} not found in PATH or .deps/root. "
        "Install it via your package manager or run scripts/setup_linux_deps.sh."
    )


def resolve_vgl_preload(deps_root: Optional[pathlib.Path]) -> str:
    env_val = os.environ.get("VGL_PRELOAD")
    if env_val:
        return env_val
    search_dirs: list[pathlib.Path] = [
        pathlib.Path("/usr/lib"),
        pathlib.Path("/usr/lib/x86_64-linux-gnu"),
        pathlib.Path("/opt/VirtualGL/lib"),
    ]
    if deps_root:
        search_dirs.insert(0, deps_root / "usr/lib")
        search_dirs.insert(1, deps_root / "usr/lib/x86_64-linux-gnu")
    for d in search_dirs:
        dlf = d / "libdlfaker.so"
        vgl = d / "libvglfaker.so"
        if dlf.exists() and vgl.exists():
            return f"{dlf}:{vgl}"
    raise FileNotFoundError(
        "VirtualGL preload libraries (libdlfaker.so + libvglfaker.so) not found. "
        "Install VirtualGL or run scripts/setup_linux_deps.sh."
    )


class _XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int),
        ("l", ctypes.c_long * 5),
    ]


class X11Controller:
    """Direct libX11 + libXtst input injection scoped strictly to our isolated Xvfb display."""

    def __init__(self, display: str) -> None:
        self.display_str = display
        self.display_bytes = display.encode("ascii")
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.xtst = ctypes.CDLL("libXtst.so.6")

        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x11.XKeysymToKeycode.restype = ctypes.c_uint
        self.x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
        self.x11.XStringToKeysym.restype = ctypes.c_ulong
        self.x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        self.x11.XInternAtom.restype = ctypes.c_ulong
        self.x11.XSendEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_long,
            ctypes.c_void_p,
        ]
        self.xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeMotionEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_ulong,
        ]
        self.xtst.XTestFakeButtonEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]

    def key_hold(self, keysym: bytes, duration_s: float = 0.1, shift: bool = False) -> None:
        d = self.x11.XOpenDisplay(self.display_bytes)
        if not d:
            raise RuntimeError(f"Failed to open X11 display {self.display_str}")
        try:
            sh = self.x11.XKeysymToKeycode(d, self.x11.XStringToKeysym(b"Shift_L"))
            kc = self.x11.XKeysymToKeycode(d, self.x11.XStringToKeysym(keysym))
            if not kc:
                raise ValueError(f"Unknown X11 keysym: {keysym!r}")
            if shift:
                self.xtst.XTestFakeKeyEvent(d, sh, 1, 0)
            self.xtst.XTestFakeKeyEvent(d, kc, 1, 0)
            self.x11.XFlush(d)
            time.sleep(max(0.015, duration_s))
            self.xtst.XTestFakeKeyEvent(d, kc, 0, 0)
            if shift:
                self.xtst.XTestFakeKeyEvent(d, sh, 0, 0)
            self.x11.XFlush(d)
        finally:
            self.x11.XCloseDisplay(d)

    def park_cursor(self, x: int = WIDTH // 2, y: int = 50) -> None:
        """Park cursor away from screen edges so SpaceEngine auto-hide toolbars never pop up."""
        d = self.x11.XOpenDisplay(self.display_bytes)
        if not d:
            return
        try:
            self.xtst.XTestFakeMotionEvent(d, -1, x, y, 0)
            self.x11.XFlush(d)
        finally:
            self.x11.XCloseDisplay(d)

    def click(self, x: int, y: int, button: int = 1) -> None:
        d = self.x11.XOpenDisplay(self.display_bytes)
        if not d:
            return
        try:
            self.xtst.XTestFakeMotionEvent(d, -1, x, y, 0)
            self.x11.XFlush(d)
            time.sleep(0.05)
            self.xtst.XTestFakeButtonEvent(d, button, 1, 0)
            self.x11.XFlush(d)
            time.sleep(0.05)
            self.xtst.XTestFakeButtonEvent(d, button, 0, 0)
            self.x11.XFlush(d)
        finally:
            self.x11.XCloseDisplay(d)

    def run_console_script_via_f12(self, script_name: str) -> None:
        """Open console via F12, focus input box, execute script, close via X button, re-park cursor."""
        char_map = {
            " ": (b"space", False),
            '"': (b"quotedbl", True),
            ".": (b"period", False),
            "_": (b"underscore", True),
            "/": (b"slash", False),
            "-": (b"minus", False),
            "+": (b"plus", True),
            "\n": (b"Return", False),
        }
        self.key_hold(b"F12", duration_s=0.04)
        time.sleep(0.22)
        self.click(959, 754)
        time.sleep(0.08)
        # Prepend two leading spaces: SpaceEngine swallows the first keystroke when focusing the input box.
        command = f'  run "{script_name}"\n'
        for ch in command:
            if ch in char_map:
                ks, sh = char_map[ch]
                self.key_hold(ks, duration_s=0.016, shift=sh)
            elif ch.isupper():
                self.key_hold(ch.lower().encode("ascii"), duration_s=0.016, shift=True)
            else:
                self.key_hold(ch.encode("ascii"), duration_s=0.016, shift=False)
            time.sleep(0.012)
        time.sleep(0.24)
        self.click(1267, 311)
        time.sleep(0.12)
        self.park_cursor()
        time.sleep(0.16)

    def has_spaceengine_window(self) -> bool:
        wtree = subprocess.run(
            ["xwininfo", "-root", "-tree", "-display", self.display_str],
            capture_output=True,
            text=True,
            check=False,
        )
        return bool(re.search(r'^\s+(0x[0-9a-f]+)\s+"SpaceEngine', wtree.stdout, re.M))

    def send_wm_delete_spaceengine(self) -> bool:
        wtree = subprocess.run(
            ["xwininfo", "-root", "-tree", "-display", self.display_str],
            capture_output=True,
            text=True,
            check=False,
        )
        wids = re.findall(r'^\s+(0x[0-9a-f]+)\s+"SpaceEngine', wtree.stdout, re.M)
        if not wids:
            return False
        d = self.x11.XOpenDisplay(self.display_bytes)
        if not d:
            return False
        try:
            wm_proto = self.x11.XInternAtom(d, b"WM_PROTOCOLS", 0)
            wm_del = self.x11.XInternAtom(d, b"WM_DELETE_WINDOW", 0)
            for wid in wids:
                ev = _XClientMessageEvent()
                ev.type = 33
                ev.window = int(wid, 16)
                ev.message_type = wm_proto
                ev.format = 32
                ev.l[0] = wm_del
                self.x11.XSendEvent(d, ev.window, 0, 0, ctypes.byref(ev))
            self.x11.XFlush(d)
            return True
        finally:
            self.x11.XCloseDisplay(d)


class SpaceEngineEnv:
    """Off-screen 1920x1080 SpaceEngine virtual desktop for visual navigation benchmarks."""

    def __init__(
        self,
        profile_dir: Optional[pathlib.Path] = None,
        display: str = ":99",
        vram_mb: int = 2800,
    ) -> None:
        self.steam_dir = discover_steam_dir()
        self.se_dir = discover_spaceengine_dir(self.steam_dir)
        self.proton_dir = discover_proton_dir(self.steam_dir)
        self.compat_data = self.steam_dir / "steamapps/compatdata/314650"
        self.wineprefix = self.compat_data / "pfx"
        self.deps_root = discover_deps_root()
        self.xvfb_bin = resolve_binary("Xvfb", self.deps_root)
        self.wm_bin = resolve_binary("matchbox-window-manager", self.deps_root)
        self.vgl_preload = resolve_vgl_preload(self.deps_root)

        default_prof = pathlib.Path(
            os.environ.get("SPACEENGINE_BENCH_PROFILE", str(REPO_ROOT / ".runtime_profile"))
        )
        self.profile_dir = (profile_dir or default_prof).expanduser().resolve()
        self.display = display
        self.vram_mb = vram_mb
        self.x11 = X11Controller(display)
        self._xvfb: Optional[subprocess.Popen] = None
        self._wm: Optional[subprocess.Popen] = None
        self._se: Optional[subprocess.Popen] = None
        self._launch_log = None
        self.current_speed_ly_s: float = 0.5
        self.current_fov_deg: float = 45.0

    def _to_win_dir(self, p: pathlib.Path) -> str:
        return "Z:" + str(p.resolve()) + "/"

    def _prepare_profile(self, spawn: SpawnSpec) -> pathlib.Path:
        for sub in ["config", "save", "logs", "cache", "screenshots", "addons/scripts/menu"]:
            (self.profile_dir / sub).mkdir(parents=True, exist_ok=True)

        # Reuse precompiled shader cache if present in a sibling workspace profile.
        prof_shaders = self.profile_dir / "cache/shaders"
        if not prof_shaders.exists():
            for cand in [
                REPO_ROOT.parent / "spaceengine-bench/runtime_profile/cache/shaders",
                REPO_ROOT.parent / "spaceengine-bench/smoke_profile/cache/shaders",
            ]:
                if cand.exists():
                    shutil.copytree(cand, prof_shaders)
                    break

        paths_cfg = (self.se_dir / "system/paths-def.cfg").read_text(errors="ignore")
        paths_cfg = re.sub(r'(?m)^(UserDir\s+)"[^"]*"', rf'\1"{self._to_win_dir(self.profile_dir)}"', paths_cfg)
        paths_cfg = re.sub(
            r'(?m)^(CacheDir\s+)"[^"]*"', rf'\1"{self._to_win_dir(self.profile_dir / "cache")}"', paths_cfg
        )
        paths_cfg = re.sub(
            r'(?m)^(UserAddonsDir\s+)"[^"]*"', rf'\1"{self._to_win_dir(self.profile_dir / "addons")}"', paths_cfg
        )
        paths_file = self.profile_dir / "bench_paths.cfg"
        paths_file.write_text(paths_cfg)

        src_cfg = self.profile_dir / "config/main-user.cfg"
        txt = (src_cfg if src_cfg.exists() else (self.se_dir / "config/main-def.cfg")).read_text(errors="ignore")
        overrides = {
            "WindowSizeX": str(WIDTH),
            "WindowSizeY": str(HEIGHT),
            "WindowPosX": "0",
            "WindowPosY": "0",
            "Maximized": "false",
            "FullScreen": "1",
            "ScreenResX": str(WIDTH),
            "ScreenResY": str(HEIGHT),
            "VSync": "0",
            "VideoMemoryStrategy": "0",
            "VideoMemorySize": str(self.vram_mb),
            "CacheSizeLandTextures": "128",
            "CacheSizeLandNode": "4000",
            "SkyboxResolution": "0.5",
            "EnvmapDimensions": "128",
            "EnvmapFP16": "true",
            "PowerSaveMaxFPS": "10",
            "SoundVolume": "0",
            "MusicVolume": "0",
            "ShowSeizureWarning": "false",
            "ShowFPSMeter": "false",
            "ShowFrametimeMeter": "false",
            "ShowMessages": "false",
            "ShowSelectionPointer": "false",
            "ShowConstellations": "false",
            "LabelsMode": "0",
            "ShowOrbits": "false",
            "ShowMarkers": "false",
            "ShowGrids": "false",
            "TextMode": "0",
            "BottomInfoHUD": "false",
            "Use3Dmenu": "false",
            "TurnSmoothing": "0",
            "TurnKeyAccel": "50",
            "TurnKeyDecel": "50",
            "MoveKeyAccel": "50",
            "MoveKeyDecel": "50",
            "FOV": f"{spawn.fov_deg:.4g}",
            "DefaultFOV": f"{spawn.fov_deg:.4g}",
            "LockMainPanel": "0",
            "LockViewPanel": "0",
            "LockNaviPanel": "0",
            "LockMagnPanel": "0",
            "LockShipPanel": "0",
        }
        for k, v in overrides.items():
            txt = re.sub(rf"(?m)^(\s*{k}\s+)\S+", rf"\g<1>{v}", txt)
        (self.profile_dir / "config/main-user.cfg").write_text(txt)

        keys_dst = self.profile_dir / "config/keys.cfg"
        if not keys_dst.exists():
            for cand in [
                REPO_ROOT.parent / "spaceengine-bench/runtime_profile/config/keys.cfg",
                REPO_ROOT.parent / "spaceengine-bench/smoke_profile/config/keys.cfg",
            ]:
                if cand.exists():
                    shutil.copy2(cand, keys_dst)
                    break
        if keys_dst.exists():
            self._sanitize_keys_cfg(keys_dst)

        (self.profile_dir / "addons/scripts/menu/Scene1.se").write_text(
            'ContinueSession { ShowLoadingScreen false }\n'
            'WaitTrigger "LoadingComplete" { MaxWaitTime 30 }\n'
            "HideAllDialogs\n"
            "HideAllToolbars\n"
            'UserTimeControl "Disabled"\n'
            "Unselect\n"
        )

        (self.profile_dir / "save/save-user.cfg").write_text(build_save_user_cfg(spawn))
        self.current_speed_ly_s = spawn.velocity_ly_s
        self.current_fov_deg = spawn.fov_deg
        return paths_file

    def _sanitize_keys_cfg(self, keys_path: pathlib.Path) -> None:
        """Allowlist-only lockdown: wipe every binding in keys.cfg, then bind only BENCH_KEY_REBINDS."""
        kt = keys_path.read_text(errors="ignore")
        kt = re.sub(
            r'(?m)^(\s*Key\s*\{\s*"[^"]+"\s+)"[^"]*"(\s+)"[^"]*"(\s*\})',
            r'\1""\2""\3',
            kt,
        )
        for act, (k1, k2) in BENCH_KEY_REBINDS.items():
            kt = re.sub(
                rf'(?m)^(\s*Key\s*\{{\s*"{act}"\s+)"[^"]*"(\s+)"[^"]*"(\s*\}})',
                rf'\1"{k1}"\2"{k2}"\3',
                kt,
            )
        keys_path.write_text(kt)

    def _kill_wineserver(self) -> None:
        wineserver = self.proton_dir / "files/bin/wineserver"
        subprocess.run(
            [str(wineserver), "-k"],
            env={**os.environ, "WINEPREFIX": str(self.wineprefix)},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    def start(self, spawn: SpawnSpec, timeout_s: int = 120) -> float:
        """Boot isolated Xvfb + matchbox + SpaceEngine directly into Planetarium at `spawn`."""
        self.stop(graceful=False)
        paths_file = self._prepare_profile(spawn)
        se_log = self.profile_dir / "logs/se.log"
        if se_log.exists():
            se_log.unlink()

        self._kill_wineserver()
        time.sleep(0.3)

        self._xvfb = subprocess.Popen(
            [
                self.xvfb_bin,
                self.display,
                "-screen",
                "0",
                f"{WIDTH}x{HEIGHT}x24",
                "+extension",
                "GLX",
                "+render",
                "-noreset",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(0.9)

        wm_env = os.environ.copy()
        wm_env["DISPLAY"] = self.display
        if self.deps_root:
            extra_lib = str(self.deps_root / "usr/lib/x86_64-linux-gnu")
            wm_env["LD_LIBRARY_PATH"] = f"{extra_lib}:{wm_env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
        self._wm = subprocess.Popen(
            [self.wm_bin, "-use_titlebar", "no", "-use_cursor", "no"],
            env=wm_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(0.4)

        rel_paths = os.path.relpath(paths_file, self.se_dir / "system").replace("\\", "/")
        se_env = os.environ.copy()
        se_env.pop("WAYLAND_DISPLAY", None)
        se_env["DISPLAY"] = self.display
        se_env["VGL_DISPLAY"] = os.environ.get("VGL_DISPLAY", "egl")
        se_env["LD_PRELOAD"] = self.vgl_preload
        se_env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(self.steam_dir)
        se_env["STEAM_COMPAT_DATA_PATH"] = str(self.compat_data)
        se_env["SteamAppId"] = "314650"
        se_env["SteamGameId"] = "314650"
        se_env["WINEDEBUG"] = "-all"

        self._launch_log = open(self.profile_dir / "logs/proton_launch.log", "w")
        t0 = time.time()
        self._se = subprocess.Popen(
            [
                "python3",
                str(self.proton_dir / "proton"),
                "run",
                str(self.se_dir / "system/SpaceEngine.exe"),
                f"-paths={rel_paths}",
            ],
            cwd=str(self.se_dir / "system"),
            env=se_env,
            stdout=self._launch_log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

        for _ in range(timeout_s):
            time.sleep(1.0)
            if self._se.poll() is not None:
                raise RuntimeError(f"SpaceEngine exited during boot with rc={self._se.returncode}")
            if se_log.exists():
                log_txt = se_log.read_text(errors="ignore")
                if (
                    "Loading planetarium (6): Loading complete" in log_txt
                    or "Loading planetarium (6): Aborting loading screen" in log_txt
                ):
                    time.sleep(1.5)
                    keys_dst = self.profile_dir / "config/keys.cfg"
                    if keys_dst.exists():
                        self._sanitize_keys_cfg(keys_dst)
                    self.x11.park_cursor()
                    time.sleep(0.2)
                    return time.time() - t0
        raise TimeoutError(f"SpaceEngine did not finish loading Planetarium within {timeout_s}s")

    def _run_se_script(self, script_body: str, filename: str = "bench_cmd.se") -> None:
        script_path = self.profile_dir / "addons/scripts" / filename
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(script_body.rstrip() + "\nHideAllDialogs\nHideAllToolbars\n")
        self.x11.run_console_script_via_f12(filename)

    def teleport_pose(self, pose: CameraPose, settle_s: float = 0.25) -> None:
        """Instantly teleport to an exact 128-bit CameraPose inside an active Planetarium session."""
        self._run_se_script(build_pose_teleport_script(pose), filename="r.se")
        self.current_speed_ly_s = pose.velocity_ly_s
        self.current_fov_deg = pose.fov_deg
        if settle_s > 0:
            time.sleep(settle_s)

    def _is_alive(self) -> bool:
        return self._se is not None and self._se.poll() is None and self.x11.has_spaceengine_window()

    def _ensure_alive(self, pose: CameraPose) -> None:
        if self._is_alive():
            return
        print("[SpaceEngineEnv] SpaceEngine window lost/exited; auto-rebooting at current pose...", flush=True)
        recovery_spawn = SpawnSpec(
            seed=0,
            abs_pos=pose.abs_pos,
            orientation=pose.orientation,
            velocity_ly_s=pose.velocity_ly_s,
            fov_deg=pose.fov_deg,
            dist_sol_ly=0.0,
        )
        self.start(recovery_spawn)

    def render_pose(self, pose: CameraPose, output_path: pathlib.Path, settle_s: float = 0.25) -> pathlib.Path:
        """Teleport SpaceEngine to `pose` and capture a 1920x1080 PNG frame, auto-rebooting if SpaceEngine crashed."""
        for attempt in range(2):
            self._ensure_alive(pose)
            self.teleport_pose(pose, settle_s=settle_s)
            self.capture_frame(output_path)
            if self._is_alive():
                return output_path
            if attempt == 0:
                print("[SpaceEngineEnv] SpaceEngine died during render_pose; rebooting and retrying...", flush=True)
        raise RuntimeError("SpaceEngine failed to stay alive across render_pose retry")

    def teleport(self, spawn: SpawnSpec) -> None:
        """Instantly teleport inside an active Planetarium session via console script."""
        self.teleport_pose(CameraPose.from_spawn(spawn), settle_s=0.4)

    def set_speed(self, ly_per_sec: float) -> float:
        clamped = max(1e-10, min(10.0, float(ly_per_sec)))
        pc_s = ly_to_pc(clamped)
        self._run_se_script(f"Speed {pc_s:.10g}", filename="r.se")
        self.current_speed_ly_s = clamped
        time.sleep(0.15)
        return clamped

    def set_fov(self, fov_deg: float) -> float:
        clamped = max(0.5, min(110.0, float(fov_deg)))
        self._run_se_script(f"FOV {clamped:.4g}", filename="r.se")
        self.current_fov_deg = clamped
        time.sleep(0.20)
        return clamped

    def capture_frame(self, output_path: pathlib.Path) -> pathlib.Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "x11grab",
                "-video_size",
                f"{WIDTH}x{HEIGHT}",
                "-i",
                self.display,
                "-vframes",
                "1",
                str(output_path),
            ],
            env={"DISPLAY": self.display, "PATH": os.environ["PATH"]},
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if r.returncode != 0 or not output_path.exists():
            raise RuntimeError(f"Frame capture failed: {r.stderr.strip()}")
        return output_path

    def execute_action(self, action: dict) -> dict:
        """Execute a validated agent action on the isolated virtual desktop."""
        # Unwrap occasional nested {"action": {"action": "look", ...}} model replies.
        if isinstance(action.get("action"), dict):
            action = action["action"]
        kind = str(action.get("action", "")).strip().lower()
        result: dict = {"action": kind, "status": "ok"}

        if kind == "look":
            yaw = max(-180.0, min(180.0, float(action.get("yaw_deg", 0.0))))
            pitch = max(-90.0, min(90.0, float(action.get("pitch_deg", 0.0))))
            roll = max(-180.0, min(180.0, float(action.get("roll_deg", 0.0))))
            if abs(yaw) >= 0.1:
                self.x11.key_hold(b"l" if yaw > 0 else b"j", duration_s=max(0.015, abs(yaw) / DEG_PER_SEC_TURN))
                time.sleep(0.12)
            if abs(pitch) >= 0.1:
                self.x11.key_hold(b"i" if pitch > 0 else b"k", duration_s=max(0.015, abs(pitch) / DEG_PER_SEC_TURN))
                time.sleep(0.12)
            if abs(roll) >= 0.1:
                self.x11.key_hold(b"e" if roll > 0 else b"q", duration_s=max(0.015, abs(roll) / DEG_PER_SEC_ROLL))
                time.sleep(0.12)
            self.x11.key_hold(b"x", duration_s=0.05)
            time.sleep(0.2)
            result.update({"yaw_deg": yaw, "pitch_deg": pitch, "roll_deg": roll})

        elif kind == "fly":
            direction = str(action.get("direction", "forward")).strip().lower()
            dir_map = {
                "forward": b"w",
                "back": b"s",
                "left": b"a",
                "right": b"d",
                "up": b"r",
                "down": b"f",
            }
            if direction not in dir_map:
                raise ValueError(f"Invalid fly direction: {direction!r}")
            duration = max(0.05, min(8.0, float(action.get("duration_s", 1.0))))
            self.x11.key_hold(dir_map[direction], duration_s=duration)
            time.sleep(0.08)
            self.x11.key_hold(b"z", duration_s=0.05)
            time.sleep(0.25)
            result.update(
                {
                    "direction": direction,
                    "duration_s": duration,
                    "approx_distance_ly": round(duration * self.current_speed_ly_s, 6),
                }
            )

        elif kind == "set_speed":
            val = self.set_speed(float(action.get("ly_per_sec", 0.5)))
            result["ly_per_sec"] = val

        elif kind == "set_fov":
            val = self.set_fov(float(action.get("fov_deg", 45.0)))
            result["fov_deg"] = val

        elif kind == "key_hold":
            key = str(action.get("key", ""))
            if key not in ALLOWED_AGENT_KEYS:
                raise ValueError(f"Disallowed key {key!r}; allowed: {sorted(ALLOWED_AGENT_KEYS)}")
            duration = max(0.03, min(6.0, float(action.get("duration_s", 0.5))))
            self.x11.key_hold(ALLOWED_AGENT_KEYS[key], duration_s=duration)
            time.sleep(0.2)
            result.update({"key": key, "duration_s": duration})

        elif kind == "wait":
            duration = max(0.05, min(5.0, float(action.get("duration_s", 0.5))))
            time.sleep(duration)
            result["duration_s"] = duration

        elif kind == "declare_found":
            result["reasoning"] = str(action.get("reasoning", ""))
            result["terminal"] = True

        else:
            raise ValueError(f"Unknown action type: {kind!r}")

        return result

    def stop_and_read_state(self) -> Optional[SaveState]:
        """Gracefully close SpaceEngine so save-user.cfg flushes exact 128-bit coordinates."""
        self.stop(graceful=True)
        return parse_save_cfg(self.profile_dir / "save/save-user.cfg")

    def stop(self, graceful: bool = True) -> None:
        if self._se is not None and self._se.poll() is None:
            if graceful:
                try:
                    if self.x11.send_wm_delete_spaceengine():
                        self._se.wait(timeout=14)
                except Exception:
                    pass
            if self._se.poll() is None:
                try:
                    os.killpg(self._se.pid, signal.SIGKILL)
                except Exception:
                    pass
        self._se = None
        self._kill_wineserver()
        if self._launch_log is not None:
            try:
                self._launch_log.close()
            except Exception:
                pass
            self._launch_log = None
        for proc in (self._wm, self._xvfb):
            if proc is not None and proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except Exception:
                    pass
        self._wm = None
        self._xvfb = None
