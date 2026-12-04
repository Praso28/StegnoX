"""
StegnoX worker example.

The worker now lives in ``jobqueue/worker.py``. This script is kept so the
old command still works:

    python examples/worker.py --data-dir data
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jobqueue.worker import main  # noqa: E402

if __name__ == "__main__":
    main()
