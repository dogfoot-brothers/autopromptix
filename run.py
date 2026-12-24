#!/usr/bin/env python3
"""Start AutoPromptix from a checkout. Same as ``autopromptix serve``."""

import sys

from autopromptix.cli import main

if __name__ == "__main__":
    sys.exit(main(["serve", *sys.argv[1:]]))
