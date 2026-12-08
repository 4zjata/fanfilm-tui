"""
    Plugin for ResolveURL — vidneo.cc
    Copyright (C) 2026 :)

    This program is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""

import re
import json
from urllib.parse import urljoin
from resolveurl.lib import helpers
from resolveurl import common
from resolveurl.resolver import ResolveUrl, ResolverError


class VidneoResolver(ResolveUrl):
    name = 'Vidneo'
    domains = ['vidneo.cc']
    pattern = r'(?://|\.)(vidneo\.cc)/(?:e/)?([0-9a-zA-Z]+)'

    def get_media_url(self, host, media_id, subs=False):
        web_url = self.get_url(host, media_id)
        headers = {
            'User-Agent': common.RAND_UA,
            'Referer': 'https://vidneo.cc/',
        }
        html = self.net.http_GET(web_url, headers=headers).content
        match = re.search(r'({\\"src.+})]}]', html)
        if match:
            try:
                data = json.loads(match.group(1).replace('\\', ''))
                if isinstance(data, dict) and isinstance(data.get('src'), str):
                    stream = urljoin(web_url, data['src']) + helpers.append_headers(headers)
                    if subs:
                        subtitles = {item['label']: urljoin(web_url, '/api' + item['vttPath'])
                                     for item in data.get('subtitleTracks', [])
                                     if isinstance(item, dict) and isinstance(item.get('label'), str)
                                     and isinstance(item.get('vttPath'), str)}
                        return stream, subtitles
                    return stream
            except (ValueError, TypeError):
                pass
        # vidneo is a Next.js embed; the HLS master path is embedded in the RSC
        # payload as  "src":"/hls/<id>/master.m3u8"  (quotes escaped in the raw HTML).
        m = re.search(r'(/hls/[a-zA-Z0-9]+/master\.m3u8)', html)
        if m:
            stream = 'https://vidneo.cc' + m.group(1)
            stream += helpers.append_headers(headers)
            return (stream, {}) if subs else stream
        raise ResolverError('Vidneo: nie znaleziono strumienia')

    def get_url(self, host, media_id):
        return self._default_get_url(host, media_id, template='https://{host}/e/{media_id}')
