"""Local, model-free qualification of the independent verifiers.

Every workload's untouched start state must FAIL its verifier and the
reference solution must PASS. No agent or model is called.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build_repo import materialize  # noqa: E402


def run(workload: str, reference: bool) -> dict:
    with tempfile.TemporaryDirectory(prefix="stockroom-preflight-") as tmp:
        tree = materialize(Path(tmp) / "tree", workload, reference=reference)
        p = subprocess.run([sys.executable, str(HERE / "verify.py"), workload, str(tree)],
                           capture_output=True, text=True, timeout=600)
        result = json.loads(p.stdout)
        return {"workload": workload, "state": "reference" if reference else "start",
                "passed": result["passed"], "exit": p.returncode,
                "failed_checks": sorted(k for k, v in result["checks"].items() if not (v or {}).get("ok"))}


def main() -> int:
    rows = [run(w, ref) for w in ("debug", "explore", "implement") for ref in (False, True)]
    ok = all(r["passed"] == (r["state"] == "reference") for r in rows)
    print(json.dumps({"qualified": ok, "rows": rows}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
