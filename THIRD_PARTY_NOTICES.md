# Third-party code

FanFilm TUI includes FanFilm from
https://github.com/fanfilm-pl/repository.fanfilm (GPL-3.0-or-later) and
ResolveURL from https://github.com/Gujal00/ResolveURL (GPL-2.0-or-later).
Their copyright notices are retained in the source. Complete license texts are
in `LICENSE` and `licenses/ResolveURL-GPL-2.0.txt`; exact integrated revisions are
recorded in `upstream.json`.

## Bundled libraries

Code under `fanfilm_core/lib/3rd` retains its own license and attribution.
License files restored from the projects below, and notices from installed
upstream distributions, are shipped under `licenses/` in source distributions
and the wheel's license directory. Existing bundled license files and source
notices are also retained.

| Library | License | Attribution / license location |
| --- | --- | --- |
| attrs / attr | MIT | Hynek Schlawack; `licenses/attrs-LICENSE.txt` |
| cattrs / cattr | MIT | Tin Tvrtković; `licenses/cattrs-LICENSE.txt` |
| cfscrape | MIT | Anorov; `licenses/cfscrape-LICENSE.txt` |
| exceptiongroup | MIT | Alex Grönholm; `licenses/exceptiongroup-LICENSE.txt` |
| frozendict | LGPL-3.0 | Marco Sulla; `licenses/frozendict-LICENSE.txt` and root GPL text |
| graphlib | PSF-2.0 | Python Software Foundation; bundled `graphlib/LICENSE` |
| gql | MIT | GraphQL Python; `licenses/gql-LICENSE.txt` |
| graphql-core | MIT | GraphQL contributors; `licenses/graphql-core-LICENSE.txt` |
| requests-toolbelt | Apache-2.0 | Ian Cordasco, Cory Benfield; `licenses/requests-toolbelt-LICENSE.txt`, Apache text in `sty-LICENSE.txt` |
| platformdirs | MIT | Platformdirs contributors; `licenses/platformdirs-LICENSE.txt` |
| PTN (parse-torrent-name) | MIT | Divij Bindlish; `licenses/PTN-LICENSE.txt` |
| pyaes | MIT | Richard Moore; full notices in bundled source files |
| requests-cache | BSD-2-Clause | Requests-cache contributors; `licenses/requests-cache-LICENSE.txt` |
| segno | BSD-3-Clause | Lars Heuer; bundled `segno/LICENSE` |
| simpleeval | MIT | David Stowell; full notice in bundled `simpleeval/__init__.py` |
| sty | Apache-2.0 | Sty contributors; `licenses/sty-LICENSE.txt` |
| typing_extensions | PSF-2.0 | Python Software Foundation; bundled `typing_extensions/LICENSE` |
| url-normalize | MIT | Nikolay Panov; `licenses/url-normalize-LICENSE.txt` |
| wrapt | BSD-2-Clause | Graham Dumpleton; bundled `wrapt/LICENSE` |

Upstream license sources for restored files:

- https://github.com/divijbindlish/parse-torrent-name
- https://github.com/Marco-Sulla/python-frozendict
- https://github.com/feluxe/sty
- https://github.com/agronholm/exceptiongroup
- https://github.com/Anorov/cloudflare-scrape
- https://github.com/graphql-python/gql
- https://github.com/graphql-python/graphql-core
- https://github.com/requests/toolbelt

ResolveURL's internal crypto/websocket libraries retain the copyright and
license notices in their source files. Fork-specific providers likewise retain
the licenses stated in their files. Python dependencies installed separately
from the lock are distributed with their own license metadata.

Third-party services are independent of this project. Their availability,
account requirements, and geographic restrictions can change.
