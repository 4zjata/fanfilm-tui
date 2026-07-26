#!/usr/bin/env python3
def main() -> None:
    import tui.environment  # noqa: F401  This MUST be imported first to setup sys.path and mock Kodi components
    from tui.app import FanFilmApp

    app = FanFilmApp()
    app.run()


if __name__ == "__main__":
    main()
