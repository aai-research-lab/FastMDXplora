"""The state a page is told in a browser test, held against its own poll.

The page asks ``/api/app-state`` every few seconds. A test that only sent
the event by hand was undone by the next answer: a Stop button shown for a
run "going" was hidden again before a slow machine had pressed it.
"""

from __future__ import annotations

import json
from typing import Any


def tell(page: Any, **detail: Any) -> None:
    """Have the server's answers say ``detail`` from now on, and the page
    hear it at once."""
    def answered(route: Any) -> None:
        try:
            response = route.fetch()
            route.fulfill(response=response, body=json.dumps({**response.json(), **detail}))
        except Exception:  # noqa: BLE001 - the page was left while it asked
            pass

    page.unroute("**/api/app-state")
    page.route("**/api/app-state", answered)
    page.evaluate("d => window.dispatchEvent(new CustomEvent('dashboard:app-state', {detail: d}))",
                  detail)
