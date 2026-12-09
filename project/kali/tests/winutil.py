"""Capability helpers so the same suite can run on Windows CI without false failures from POSIX-only features."""
import os
import tempfile
import unittest

IS_WIN = os.name == "nt"


def _can_symlink() -> bool:
    d = tempfile.mkdtemp()
    try:
        os.symlink(d, os.path.join(d, "l"), target_is_directory=True)
        return True
    except (OSError, NotImplementedError, AttributeError):
        return False


CAN_SYMLINK = _can_symlink()
needs_symlink = unittest.skipUnless(CAN_SYMLINK, "symlinks need Developer Mode/admin on Windows")
posix_only = unittest.skipIf(IS_WIN, "POSIX-only behaviour (shell scripts, file modes)")
windows_only = unittest.skipUnless(IS_WIN, "Windows-only")
