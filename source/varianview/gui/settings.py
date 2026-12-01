"""Persistent per-user settings (QSettings) and the editable key-parameter list."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSettings

from ..params import KeyParamSpec, load_key_params, save_key_params

ORG, APP = "varianview", "varianview"
MAX_RECENT = 10


def settings() -> QSettings:
    # INI file on every OS (instead of the Windows registry / macOS plist) so it is easy to inspect
    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, ORG, APP)


def config_dir() -> Path:
    """Folder of the settings file: ~/.config/varianview (Linux, macOS) or %APPDATA%\\varianview (Windows)."""
    return Path(settings().fileName()).parent


def key_params_path() -> Path:
    return config_dir() / "key_params.json"


def load_specs() -> list[KeyParamSpec]:
    p = key_params_path()
    if p.is_file():
        try:
            return load_key_params(p)
        except Exception:  # noqa: BLE001 - fall back to defaults on a broken user file
            pass
    return load_key_params()


def save_specs(specs: list[KeyParamSpec]) -> None:
    save_key_params(specs, key_params_path())


def recent_studies() -> list[str]:
    v = settings().value("recent", [])
    if isinstance(v, str):
        v = [v]
    return [s for s in (v or []) if Path(s).exists()]


def add_recent(path: str) -> None:
    lst = [p for p in recent_studies() if p != path]
    lst.insert(0, path)
    settings().setValue("recent", lst[:MAX_RECENT])


def orientation_key(seqfil: str, orient: str) -> str:
    return f"display/{seqfil or 'unknown'}_{orient or 'unknown'}"


def load_display_transform(seqfil: str, orient: str) -> tuple[int, bool, bool]:
    v = settings().value(orientation_key(seqfil, orient), "")
    try:
        k, fh, fv = str(v).split(",")
        return int(k) % 4, fh == "1", fv == "1"
    except ValueError:
        return 0, False, False


def save_display_transform(seqfil: str, orient: str, k: int, fh: bool, fv: bool) -> None:
    settings().setValue(orientation_key(seqfil, orient), f"{k % 4},{int(fh)},{int(fv)}")
