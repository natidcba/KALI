#!/usr/bin/env python3
"""Regenerates packages/protocol/openapi.yaml and examples/signing_vector.json. Tests fail if the committed files are stale."""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in ("packages/protocol", "services/control_plane"):
    sys.path.insert(0, os.path.join(ROOT, p))
from kali_control_plane import openapi  # noqa: E402
from kali_control_plane.server import build_server  # noqa: E402
from kali_protocol import vectors  # noqa: E402
import tempfile  # noqa: E402

if __name__ == "__main__":
    srv = build_server(tempfile.mkdtemp(), db_path=":memory:")
    open(os.path.join(ROOT, "packages/protocol/openapi.yaml"), "w").write(openapi.render(srv))
    open(os.path.join(ROOT, "packages/protocol/examples/signing_vector.json"), "w").write(vectors.render())
    print("regenerated")
