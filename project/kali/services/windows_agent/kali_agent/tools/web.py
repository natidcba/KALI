from __future__ import annotations

import re
import urllib.parse

from .context import ToolError

_BAD = re.compile(r"[\s\x00-\x1f\x7f]")


def open_url(ctx, args: dict) -> dict:
    url = args["url"]
    if _BAD.search(url):
        raise ToolError("invalid_url", "URL contains whitespace or control characters.", rejected=True)
    u = urllib.parse.urlsplit(url)
    if u.scheme.lower() not in ("http", "https"):
        raise ToolError("scheme_not_allowed", "Only http and https links can be opened.", rejected=True)
    if not u.hostname or u.username is not None or u.password is not None or "@" in u.netloc:
        raise ToolError("invalid_url", "URL must have a host and no embedded credentials.", rejected=True)
    try:
        u.port  # raises ValueError for bad ports
    except ValueError:
        raise ToolError("invalid_url", "Invalid port.", rejected=True) from None
    ok = ctx.url_opener(url)
    if ok is False:
        raise ToolError("no_browser", "No default browser could be opened.")
    return {"opened": url}
