"""Drobne usługi runtime (zastępują funkcje modułu `xbmc`).

- `sleep` przerywalny sygnałem zamknięcia,
- `Monitor` na realnym evencie (state.abort_event),
- realna lista rozszerzeń wideo (mock zwracał "" — psuło source_utils),
- info-labels na słowniku fake_api.INFO_LABEL.
"""
from __future__ import annotations

import time
from typing import Optional

from lib.native import state

#: Rozszerzenia wideo wspierane przez Kodi (xbmc.getSupportedMedia('video')).
SUPPORTED_VIDEO = (
    '.m4v|.3g2|.3gp|.nsv|.tp|.ts|.ty|.strm|.pls|.rm|.rmvb|.mpd|.m3u|.m3u8|'
    '.ifo|.mov|.qt|.divx|.xvid|.bivx|.vob|.nrg|.img|.iso|.udf|.pva|.wmv|'
    '.asf|.asx|.ogm|.m2v|.avi|.bin|.dat|.mpg|.mpeg|.mp4|.mkv|.mk3d|.avc|'
    '.vp3|.svq3|.nuv|.viv|.dv|.fli|.flv|.001|.wpl|.xspf|.zip|.vdr|.dvr-ms|'
    '.xsp|.mts|.m2t|.m2ts|.evo|.ogv|.sdp|.avs|.rec|.url|.pxml|.vc1|.h264|'
    '.rcv|.rss|.mpls|.mpl|.webm|.bdmv|.bdm|.wtv|.trp|.f4v'
)
SUPPORTED_MUSIC = (
    '.nsv|.m4a|.flac|.aac|.strm|.pls|.rm|.rmvb|.mpa|.wav|.wma|.ogg|.mp3|'
    '.mp2|.m3u|.gdm|.imf|.m15|.sfx|.uni|.ac3|.dts|.cue|.aif|.aiff|.wpl|'
    '.xspf|.ape|.mac|.mpc|.mp+|.mpp|.shn|.zip|.wv|.dsp|.xm|.hsc|.sap|'
    '.ay|.gbs|.gym|.kss|.nsf|.sid|.vgm|.opus|.dff|.dsf|.m4b'
)
SUPPORTED_PICTURE = '.png|.jpg|.jpeg|.bmp|.gif|.ico|.tif|.tiff|.tga|.pcx|.cbz|.zip|.rss|.webp|.jp2|.apng'


def get_supported_media(media_type: str) -> str:
    return {
        'video': SUPPORTED_VIDEO,
        'music': SUPPORTED_MUSIC,
        'picture': SUPPORTED_PICTURE,
    }.get(media_type, '')


def sleep(timemillis: int) -> None:
    """Przerywalny sleep w milisekundach (przerywa sygnał zamknięcia)."""
    deadline = time.monotonic() + timemillis / 1000.0
    while not state.abort_requested():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 1.0))


class Monitor:
    """Zgodny z xbmc.Monitor; oparty o state.abort_event."""

    def abortRequested(self) -> bool:
        return state.abort_requested()

    def waitForAbort(self, timeout: Optional[float] = None) -> bool:
        return state.wait_for_abort(timeout)

    # Callbacki Kodi — w środowisku natywnym nic nie emituje tych zdarzeń.
    def onSettingsChanged(self) -> None: ...
    def onScreensaverActivated(self) -> None: ...
    def onScreensaverDeactivated(self) -> None: ...
    def onDPMSActivated(self) -> None: ...
    def onDPMSDeactivated(self) -> None: ...
    def onScanStarted(self, library: str) -> None: ...
    def onScanFinished(self, library: str) -> None: ...
    def onCleanStarted(self, library: str) -> None: ...
    def onCleanFinished(self, library: str) -> None: ...
    def onNotification(self, sender: str, method: str, data: str) -> None: ...


def get_info_label(cLine: str) -> str:
    from lib.fake import fake_api
    label = fake_api.INFO_LABEL.get(cLine)
    if label is not None:
        return label
    if cLine == 'Container.PluginName':
        from lib.native.addon import Addon
        return Addon()._id
    return ''
