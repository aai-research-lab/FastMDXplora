"""Starting a GUI in a test.

Use `start_test_server` or `start_dashboard_session`: each launch has its own
key and the GUI answers only requests that carry it. A server built by hand
from `make_handler` gets one with `keyed(server)`. Then `urllib` requests and
Playwright's `page.goto` carry the key (see the fixture in `conftest.py`);
`http.client`, `requests`, async Playwright, and `context.request` before any
`goto`, do not, so send the `X-FastMDX-Key` header yourself there. A hosted
GUI has no key: its proxy admits a person.
"""

from __future__ import annotations

from typing import Any

from fastmdxplora.gui import launch_key


def keyed(server: Any) -> Any:
    """``server``, with a launch key of its own, as each launch has."""
    server.launch_key = launch_key.LaunchKey()
    launch_key.started(int(server.server_address[1]), server.launch_key)
    return server
