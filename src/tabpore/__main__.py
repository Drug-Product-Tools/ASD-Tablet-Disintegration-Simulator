"""``python -m tabpore ...`` runs the command line (``python -m tabpore app`` opens the app)."""

import sys

from .cli import main

sys.exit(main())
