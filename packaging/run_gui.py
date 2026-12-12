"""PyInstaller entrypoint that imports video_src_extractor as a proper package."""

import sys

from video_src_extractor.gui import main

if __name__ == "__main__":
    sys.exit(main())
