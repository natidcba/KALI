import os
import unittest
import urllib.parse

from harness import AgentEnv
from kali_agent.tools import files, media
from kali_agent.tools.context import ToolError


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.e = AgentEnv()

    def tearDown(self):
        self.e.cleanup()

    def run_media(self, provider, query):
        return media.open_in_app(self.e.ctx, {"provider": provider, "query": query})

    def test_spotify_prefers_the_installed_app(self):
        out = self.run_media("spotify", "Blinding Lights")
        self.assertEqual(self.e.uris, ["spotify:search:Blinding%20Lights"])
        self.assertEqual((self.e.urls, out["via"], out["opened"]), ([], "app", "Spotify"))
        self.assertIn("does not press play", out["note"].replace("KALI does not", "does not").replace("; KALI", ""))

    def test_spotify_falls_back_to_the_web_player_when_app_missing(self):
        self.e.uri_ok = False
        out = self.run_media("spotify", "Blinding Lights")
        self.assertEqual((self.e.urls, out["via"]), (["https://open.spotify.com/search/Blinding%20Lights"], "web"))

    def test_youtube_providers_use_fixed_https_templates(self):
        self.run_media("youtube", "lofi beats")
        self.run_media("youtube_music", "the weeknd")
        self.assertEqual(self.e.urls, ["https://www.youtube.com/results?search_query=lofi%20beats", "https://music.youtube.com/search?q=the%20weeknd"])
        self.assertEqual(self.e.uris, [])

    def test_query_can_never_change_scheme_host_or_path(self):
        evil = ['x"; calc.exe', "a&b=c#frag", "file:///etc/passwd", "spotify:track:evil", "../../etc", "http://evil.example/", "javascript:alert(1)",
                "x y/z?q=1", "日本語 🎵", "%00%0a", "a" * 120, "\\\\server\\share\\x.exe", "|| shutdown /s"]
        for provider, host in (("spotify", "open.spotify.com"), ("youtube", "www.youtube.com"), ("youtube_music", "music.youtube.com")):
            for q in evil:
                self.e.uris.clear(); self.e.urls.clear(); self.e.uri_ok = False
                self.run_media(provider, q)
                (url,) = self.e.urls
                u = urllib.parse.urlsplit(url)
                self.assertEqual((u.scheme, u.netloc, u.username), ("https", host, None), (provider, q))
                self.assertNotIn("\n", url)
                encoded = url.split("search/")[-1] if provider == "spotify" else url.split("=")[-1]
                self.assertEqual(urllib.parse.unquote(encoded), q.strip())  # round-trips exactly: nothing was interpreted
                for bad in ("&", "#", "/", ":", " ", '"', "|"):
                    self.assertNotIn(bad, encoded)
        self.e.uri_ok = True; self.e.uris.clear()
        self.run_media("spotify", "spotify:track:evil")
        self.assertEqual(self.e.uris, ["spotify:search:spotify%3Atrack%3Aevil"])  # even a hostile URI in the query stays inside the query

    def test_control_characters_and_blank_queries_rejected(self):
        for q in ("line1\nline2", "tab\there", "bell\x07", "   "):
            with self.assertRaises(ToolError, msg=repr(q)) as cm:
                self.run_media("spotify", q)
            self.assertEqual((cm.exception.code, cm.exception.rejected), ("invalid_query", True))
        self.assertEqual((self.e.uris, self.e.urls), ([], []))

    def test_unknown_provider_cannot_reach_the_handler(self):
        with self.assertRaises(KeyError):  # schema layer blocks this first; the handler itself has no template for it
            media.open_in_app(self.e.ctx, {"provider": "netflix", "query": "x"})


class FindAndOpenTests(unittest.TestCase):
    def setUp(self):
        self.e = AgentEnv()
        self.rid = self.e.indexer.add_root(self.e.files)

    def tearDown(self):
        self.e.cleanup()

    def run_fo(self, **a):
        return files.find_and_open(self.e.ctx, a)

    def test_opens_the_newest_match_and_lists_alternatives(self):
        self.e.write("chem old.pdf", b"%PDF-1.4 chemistry", mtime=1_600_000_000)
        self.e.write("chem new.pdf", b"%PDF-1.4 chemistry", mtime=1_700_000_000)
        self.e.write("chem mid.pdf", b"%PDF-1.4 chemistry", mtime=1_650_000_000)
        self.e.indexer.scan_root(self.rid)
        out = self.run_fo(query="chem", category="pdf", sort="newest")
        self.assertEqual(out["opened"], "chem new.pdf")
        self.assertEqual(self.e.opened, [os.path.join(os.path.realpath(self.e.files), "chem new.pdf")])
        self.assertEqual([a["name"] for a in out["alternatives"]], ["chem mid.pdf", "chem old.pdf"])  # "no, the other one" is possible
        self.assertIn("device", out)

    def test_no_match_is_an_error_not_a_guess(self):
        self.e.indexer.scan_root(self.rid)
        with self.assertRaises(ToolError) as cm:
            self.run_fo(query="nothing here")
        self.assertEqual(cm.exception.code, "no_match")
        self.assertEqual(self.e.opened, [])

    def test_never_opens_unsafe_types_even_if_they_match(self):
        self.e.write("chemistry setup.exe", b"MZ"); self.e.write("chemistry run.bat", b"x")
        self.e.indexer.scan_root(self.rid)
        with self.assertRaises(ToolError) as cm:
            self.run_fo(query="chemistry")
        self.assertIn("none of those file types", cm.exception.message)
        self.assertEqual(self.e.opened, [])
        self.e.write("chemistry notes.pdf", b"%PDF-1.4"); self.e.indexer.scan_root(self.rid)
        self.assertEqual(self.run_fo(query="chemistry")["opened"], "chemistry notes.pdf")  # skips past the unsafe top hit

    def test_only_approved_roots_are_searched(self):
        other = os.path.join(self.e.tmp, "unapproved"); os.makedirs(other)
        self.e.write("secret plan.pdf", b"%PDF-1.4", root=other)
        self.e.indexer.scan_root(self.rid)
        with self.assertRaises(ToolError):
            self.run_fo(query="secret")


if __name__ == "__main__":
    unittest.main()
