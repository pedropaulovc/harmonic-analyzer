"""Make a doit state restored from the actions cache compare deps by content.

The ``Offline gates`` jobs keep doit's dependency state (``cad/out/.doit.db``)
and the gates' stamps (``cad/out/reports/check-*.ok``) between runs, so doit
skips a gate whose dependencies are unchanged since it last passed. dodo's
``ContentChecker`` takes a dependency whose mtime equals the recorded one as
unchanged without digesting it. On a fresh checkout that equality says nothing
about the content, so this zeroes every recorded mtime (doit's own marker for
a racy record) and doit digests every dependency against the recorded digest.

From the repository root, after restoring the cache:
``uv run --frozen python .github/scripts/ci_doit_state.py``
"""

from __future__ import annotations

import json
from pathlib import Path

DB = Path("cad/out/.doit.db")


def main() -> int:
    if not DB.is_file():
        print("doit state: none restored; every gate runs")
        return 0
    state = json.loads(DB.read_text(encoding="utf-8"))
    zeroed = 0
    for values in state.values():
        for dep, record in values.items():
            # A file dep's record is [mtime, size, digest]; the other keys of a
            # task's record end in ":" ("deps:", "checker:", "_values_:").
            if not dep.endswith(":") and isinstance(record, list) and len(record) == 3:
                record[0] = 0.0
                zeroed += 1
    DB.write_text(json.dumps(state), encoding="utf-8")
    print(f"doit state: {len(state)} tasks, {zeroed} dependency mtimes zeroed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
