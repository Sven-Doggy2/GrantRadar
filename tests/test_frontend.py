"""前端比對規則（site/match.js）的測試用 Node 跑；沒有 Node 的環境就略過。"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not shutil.which("node"), reason="沒有安裝 Node")
def test_match_js():
    files = sorted(str(p) for p in (ROOT / "tests" / "js").glob("*.test.js"))
    r = subprocess.run(["node", "--test", *files], capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
