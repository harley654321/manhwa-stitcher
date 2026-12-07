#!/usr/bin/env python3
"""save_result.py — deja el resultado en results/ y lo marca con el tag del pedido."""
from __future__ import annotations

import json
import os
import pathlib


def main() -> None:
    src = pathlib.Path("out/result.json")
    if not src.is_file():
        print("sin out/result.json")
        return
    r = json.loads(src.read_text())
    tag = os.environ.get("TAG", "")
    if tag:
        r["tag"] = tag
    txt = json.dumps(r, indent=2, ensure_ascii=False)
    pathlib.Path("results").mkdir(exist_ok=True)
    pathlib.Path(f"results/{os.environ.get('GITHUB_RUN_ID', 'local')}.json").write_text(txt)
    pathlib.Path("results/latest.json").write_text(txt)
    print(f"resultado guardado ({r.get('status')})")


if __name__ == "__main__":
    main()
