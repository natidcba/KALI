"""PyInstaller entry point (a package __main__ with relative imports cannot be frozen directly)."""
import multiprocessing

from kali_agent.main import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
