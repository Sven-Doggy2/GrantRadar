"""把 site/ 上傳到 Hugging Face 的 static Space。

需要環境變數 HF_TOKEN（放在 GitHub Secrets）與 HF_SPACE（例如 DauTinTan/GrantRadar）。
只上傳網站檔案，不上傳抓取程式或原始資料。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    token, space = os.environ.get("HF_TOKEN"), os.environ.get("HF_SPACE")
    if not token or not space:
        print("沒有設定 HF_TOKEN 或 HF_SPACE，略過發布。")
        return
    from huggingface_hub import HfApi

    site = ROOT / "site"
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp)
        for f in ("index.html", "match.js", "app.js", "style.css", "data.json"):
            shutil.copy(site / f, dst / f)
        shutil.copy(site / "README.space.md", dst / "README.md")
        HfApi(token=token).upload_folder(folder_path=str(dst), repo_id=space, repo_type="space",
                                          commit_message="每日資料更新")
    print(f"已發布到 {space}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # 發布失敗要讓排程顯示失敗，GitHub 會寄信
        print(f"發布失敗：{e}", file=sys.stderr)
        sys.exit(1)
