# -*- coding: utf-8 -*-
"""【兼容入口】统一增量取数 → 已迁移到 etl.py（2026-11-27）

本脚本保留旧命令习惯，内部转调新的元数据驱动 ETL 引擎：

    python scripts/db_update.py                 # 增量更新全部
    python scripts/db_update.py --full          # 全量校准
    python scripts/db_update.py --source wind   # 只更新某源（映射到 --metric wind.*）

新的推荐用法（支持指定指标、前缀通配、dry-run、按通道）：
    python scripts/etl.py
    python scripts/etl.py --metric wind.*,bond.y10
    python scripts/etl.py --channel w.edb --full
    python scripts/etl.py --dry-run

旧 --source 值到新 --metric 前缀的映射：
    wind→wind.*  bond→bond.*  active→active.*  sw2→sw2.*
    margin→margin.*  ma60→ma60.*（衍生）
"""
import os
import subprocess
import sys

# 旧 source → 新 metric 前缀
SOURCE_PREFIX = {
    "wind": "wind.*", "bond": "bond.*", "active": "active.*",
    "sw2": "sw2.*", "margin": "margin.*", "ma60": "ma60.*",
}


def main():
    old = [a for a in sys.argv[1:] if a not in ("--no-derive",)]
    no_derive = "--no-derive" in sys.argv[1:]
    new_args = []

    if "--source" in old:
        i = old.index("--source")
        if i + 1 < len(old):
            src = old[i + 1]
            prefix = SOURCE_PREFIX.get(src, src + ".*")
            new_args += ["--metric", prefix]
            del old[i:i + 2]
            # sw2 更新后需要重算 ma60；其它源不必
            if src != "sw2":
                no_derive = True
    new_args += old
    if no_derive:
        new_args.append("--no-derive")

    cmd = [sys.executable, os.path.join(os.path.dirname(__file__), "etl.py")] + new_args
    print("[db_update] 转调 etl.py：%s" % " ".join(new_args), flush=True)
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
