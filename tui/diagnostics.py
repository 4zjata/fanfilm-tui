"""Offline checks used by the CLI and by installed-wheel verification."""
import xml.etree.ElementTree as ET


def check_installation():
    from tui.environment import ADDON_DIR, PROFILE_DIR
    from tui import __version__
    from tui.external_tools import find_tool
    from lib.defs import MediaRef, VideoIds
    from lib.ff.item import FFItem
    from lib.sources import scan_source_modules, source_load_errors
    from lib.resolvers import get_resolvers, resolver_load_errors
    from lib.native.addon import Addon
    import resolveurl

    failures = []
    item = FFItem(MediaRef("movie", VideoIds.ffid_from_tmdb_id(603)))
    item.title = "The Matrix"
    providers = scan_source_modules(ffitem=item)
    failures.extend(f"{name}: {error}" for name, error in source_load_errors().items())
    resolvers = resolveurl.relevant_resolvers()
    local_resolvers = get_resolvers()
    failures.extend(f'local resolver {name}: {error}' for name, error in resolver_load_errors().items())
    if not local_resolvers:
        failures.append('No local resolvers loaded')
    if not providers or not resolvers:
        failures.append("No providers or resolvers loaded")
    for path in ("addon.xml", "resources/settings.xml", "icon.png", "fanart.jpg", "web/index.html", "web/mod/fanfilm.user.js"):
        if not (ADDON_DIR / path).is_file():
            failures.append(f"Missing resource: {path}")
    dependency = Addon("script.module.resolveurl")
    if not (dependency.path / "resources/settings.xml").is_file():
        failures.append("Missing ResolveURL defaults")
    return {
        "ok": not failures,
        "version": __version__,
        "fanfilm_upstream": ET.parse(ADDON_DIR / "addon.xml").getroot().get("version"),
        "resolveurl_upstream": dependency.getAddonInfo("version"),
        "providers": len(providers),
        "resolvers": len(resolvers),
        "local_resolvers": len(local_resolvers),
        "profile": str(PROFILE_DIR),
        "tools": {name: bool(find_tool(name)) for name in ("mpv", "ffmpeg", "ffprobe", "yt-dlp")},
        "errors": failures,
    }
