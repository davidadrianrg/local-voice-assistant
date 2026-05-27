"""Punto de entrada para ``python -m voice_assistant``."""
from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    main(sys.argv[1:])
else:
    # Invocado como módulo: python -m voice_assistant <cmd>
    main(sys.argv[1:])
