"""Open a music/video service at a search. URLs/URIs are built ONLY from fixed templates with a fully percent-encoded query,
so the model or phone cannot choose the scheme, host or any other part. This opens results; it never presses play."""
from __future__ import annotations

import re
import urllib.parse

from .context import ToolError

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
# provider -> (native URI template or None, web URL template). The scheme/host are constants.
PROVIDERS = {
    "spotify": ("spotify:search:{q}", "https://open.spotify.com/search/{q}"),
    "youtube": (None, "https://www.youtube.com/results?search_query={q}"),
    "youtube_music": (None, "https://music.youtube.com/search?q={q}"),
}
LABELS = {"spotify": "Spotify", "youtube": "YouTube", "youtube_music": "YouTube Music"}


def open_in_app(ctx, args: dict) -> dict:
    provider, query = args["provider"], args["query"].strip()
    if _CTRL.search(query) or not query:
        raise ToolError("invalid_query", "Query must be plain text.", rejected=True)
    native, web = PROVIDERS[provider]
    q = urllib.parse.quote(query, safe="")
    via = None
    if native and ctx.uri_opener(native.format(q=q)):
        via = "app"
    else:
        url = web.format(q=q)
        if ctx.url_opener(url) is False:
            raise ToolError("no_browser", "Neither the app nor a browser could be opened.")
        via = "web"
    return {"opened": LABELS[provider], "query": query, "via": via,
            "note": f"Opened the {LABELS[provider]} results for this search. Press play there; KALI does not press play for you."}
