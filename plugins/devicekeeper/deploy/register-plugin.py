#!/usr/bin/python3
"""Register devicekeeper in the Xiaomi NAS user plugin list."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from pathlib import Path


PLUGIN = "devicekeeper"


def _replace_symlink(target: Path, link: Path) -> bool:
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink():
        if Path(os.readlink(link)) == target:
            return False
        link.unlink()
    elif link.exists():
        raise RuntimeError(f"refusing to replace non-symlink path: {link}")
    link.symlink_to(target)
    return True


def _sync_file(source: Path, target: Path, mode: int = 0o644) -> bool:
    target.parent.mkdir(parents=True, exist_ok=True)
    source_bytes = source.read_bytes()
    if target.is_file() and target.read_bytes() == source_bytes:
        return False
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    temporary.write_bytes(source_bytes)
    os.chmod(temporary, mode)
    os.replace(temporary, target)
    return True


def _backup(path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak-{PLUGIN}-{stamp}")
    shutil.copy2(path, backup)
    return backup


def _write_json_atomic(path: Path, payload: dict) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)


def _read_json_with_retry(path: Path, retries: int = 3, delay: float = 0.2) -> dict:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt + 1 < retries:
                time.sleep(delay)
                continue
            raise
        if not isinstance(data, dict):
            raise RuntimeError("plugin list root must be an object")
        return data
    raise RuntimeError(f"failed to read plugin list: {last_error}")


def _build_entry(info_path: Path, info: dict, config: dict, changetime: int) -> dict:
    return {
        "resource": {
            "mpk": str(info_path),
            "icon": f"/icon/{PLUGIN}.icon",
            "preview": [],
        },
        "status": "running",
        "install": True,
        "upgrade": False,
        "enable": True,
        "changetime": changetime,
        "icon": f"/icon/{PLUGIN}.icon",
        "progress": "100",
        "info": info,
        "frontend": config,
    }


def _entry_matches(existing: object, expected: dict) -> bool:
    if not isinstance(existing, dict):
        return False
    for key, value in expected.items():
        if key == "changetime":
            continue
        if existing.get(key) != value:
            return False
    return True


def register_plugin(
    *,
    uid: str,
    root: Path,
    plugin_data: Path = Path("/data/plugin"),
    home: Path = Path("/home"),
    ensure: bool = False,
    no_backup: bool = False,
    create_symlinks: bool = True,
) -> dict[str, object]:
    normalized_uid = str(uid).strip()
    if normalized_uid.startswith("u"):
        normalized_uid = normalized_uid[1:]
    if not normalized_uid or not normalized_uid.isdigit():
        raise ValueError(f"invalid numeric uid: {uid!r}")

    resolved_root = root.resolve()
    user_dir = f"u{normalized_uid}"
    info_path = resolved_root / "INFO"
    config_path = resolved_root / "ui" / "config"
    icon_source = resolved_root / "ui" / "icon.png"
    list_path = plugin_data / f"{user_dir}.list"
    user_www = plugin_data / "www" / user_dir
    icon_dir = plugin_data / "www" / "icon"
    home_plugin = home / user_dir / "plugin" / PLUGIN

    info = json.loads(info_path.read_text(encoding="utf-8"))
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if info.get("plugin") != PLUGIN:
        raise RuntimeError("INFO.plugin must be devicekeeper")
    if not icon_source.is_file():
        raise RuntimeError(f"missing icon: {icon_source}")
    if not list_path.is_file():
        raise RuntimeError(f"plugin list not found: {list_path}")

    links_changed = False
    if create_symlinks:
        src_dir = resolved_root / "src"
        links_changed |= _replace_symlink(resolved_root / "ui", src_dir / "ui")
        links_changed |= _replace_symlink(resolved_root, home_plugin)
        links_changed |= _replace_symlink(resolved_root / "ui", user_www / PLUGIN)

    icon_target = icon_dir / f"{PLUGIN}.icon"
    icon_changed = _sync_file(icon_source, icon_target, mode=0o644)

    original = _read_json_with_retry(list_path)
    now = int(time.time())
    expected = _build_entry(info_path, info, config, now)

    if ensure and _entry_matches(original.get(PLUGIN), expected):
        return {
            "changed": False,
            "links_changed": links_changed,
            "icon_changed": icon_changed,
            "backup": None,
        }

    backup: Path | None = None
    if not no_backup:
        backup = _backup(list_path)

    original[PLUGIN] = expected
    _write_json_atomic(list_path, original)
    return {
        "changed": True,
        "links_changed": links_changed,
        "icon_changed": icon_changed,
        "backup": str(backup) if backup else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--uid", default=os.environ.get("DEVICEKEEPER_UID", ""))
    parser.add_argument("--root", default="/data/plugins/devicekeeper")
    parser.add_argument("--plugin-data", default="/data/plugin")
    parser.add_argument("--home", default="/home")
    parser.add_argument(
        "--ensure",
        action="store_true",
        help="Only rewrite the plugin list if the devicekeeper entry is missing or changed.",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Skip creating a timestamped backup before rewriting the plugin list.",
    )
    args = parser.parse_args()
    if not args.uid:
        parser.error("--uid or DEVICEKEEPER_UID is required")

    result = register_plugin(
        uid=args.uid,
        root=Path(args.root),
        plugin_data=Path(args.plugin_data),
        home=Path(args.home),
        ensure=args.ensure,
        no_backup=args.no_backup,
    )
    if not result["changed"]:
        print(f"{PLUGIN} already registered; no changes needed")
    elif result["backup"]:
        print(f"registered {PLUGIN}; backup={result['backup']}")
    else:
        print(f"registered {PLUGIN}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
