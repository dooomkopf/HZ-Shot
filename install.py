"""Erstellt Menü- und optional Autostarteinträge für den aktuellen Benutzer."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def quote_exec(value):
    """Argument für das Exec-Feld einer Desktop-Datei maskieren."""
    text = str(value).replace("%", "%%")
    for char in ('\\', '"', '$', '`'):
        text = text.replace(char, '\\' + char)
    return '"' + text.replace('\\', '\\\\') + '"'


def launcher(template, folder):
    target = folder / "hz-shot.desktop"
    if target.is_symlink():
        raise SystemExit(f"Bestehende Verknüpfung bleibt unverändert: {target}")
    text = (ROOT / "desktop" / template).read_text(encoding="utf-8")
    command = f"{quote_exec(sys.executable)} {quote_exec(ROOT / 'hz_shot.py')}"
    icon = str(ROOT / "bereichshot.svg").replace("\\", "\\\\")
    folder.mkdir(parents=True, exist_ok=True)
    target.write_text(text.replace("@COMMAND@", command).replace("@ICON@", icon), encoding="utf-8")
    print(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--autostart", action="store_true", help="Beim Anmelden das Tray-Symbol starten")
    args = parser.parse_args()
    data = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    config = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    launcher("hz-shot.desktop.in", data / "applications")
    if args.autostart:
        launcher("hz-shot-autostart.desktop.in", config / "autostart")


if __name__ == "__main__":
    main()
