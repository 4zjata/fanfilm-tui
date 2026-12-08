import os
import shutil
from pathlib import Path


def find_tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found

    executable = f"{name}.exe" if os.name == "nt" else name
    roots = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    user_profile = os.environ.get("USERPROFILE")
    if local_app_data:
        roots.extend([
            Path(local_app_data) / "Microsoft" / "WinGet" / "Links",
            Path(local_app_data) / "Microsoft" / "WinGet" / "Packages",
        ])
    if user_profile:
        roots.append(Path(user_profile) / "scoop" / "shims")
    roots.extend([
        Path("C:/Tools/mpv"),
        Path("C:/Program Files/mpv"),
        Path("C:/Program Files/MPV.NET"),
    ])

    for root in roots:
        if not root.is_dir():
            continue
        direct = root / executable
        if direct.is_file():
            return str(direct)
        for candidate in root.rglob(executable):
            if candidate.is_file():
                return str(candidate)
    return None
