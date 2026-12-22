"""PyInstaller entry point; `python -m chata` cannot be used for a frozen app."""
import multiprocessing

from chata import main

if __name__ == "__main__":
    # Without this a multiprocessing child of a frozen app starts a whole new GUI instead of its task.
    multiprocessing.freeze_support()
    main()
