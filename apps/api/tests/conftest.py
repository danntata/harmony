"""Makes `_tenants` importable from the suites regardless of how pytest is
invoked (rootdir, `-p no:cacheprovider`, a single file by path). pytest's
prepend import mode usually does this on its own; being explicit costs nothing
and removes a class of "works on my invocation" failure."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
