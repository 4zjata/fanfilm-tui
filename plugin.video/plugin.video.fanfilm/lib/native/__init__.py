"""Natywna warstwa platformowa FanFilm (bez Kodi).

Zastępuje dawne mocki `lib/fake` prawdziwymi usługami:

- `vfs`            — system plików + resolver ścieżek `special://`
- `addon`          — konteksty addonów (ścieżki, addon.xml, strings.po) i magazyn ustawień
- `log`            — sink logowania
- `dialogs`        — dialogi/progres z hakiem rejestracji frontendu (TUI)
- `state`          — proces-globalny stan (właściwości okien, sygnał zamknięcia)
- `runtime`        — drobne usługi runtime (sleep, media, info-labels)

Moduły `kodi_shim/` eksportują to samo pod nazwami API Kodi (`xbmc`,
`xbmcaddon`, ...) wyłącznie dla scraperów, resolveurl i starszego kodu lib,
który hard-koduje te importy. Nowy kod powinien importować `lib.native.*`.
"""
