#!/usr/bin/env python3
"""
Robô de testes contínuo — reexecuta pytest quando arquivos do app mudam.

Uso:
  python scripts/robot_watch.py
  python scripts/robot_watch.py --interval 5
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WATCH_DIRS = ("app", "tests")
WATCH_SUFFIXES = {".py", ".html", ".css", ".js"}


def snapshot_mtimes() -> dict[Path, float]:
    state: dict[Path, float] = {}
    for folder in WATCH_DIRS:
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.suffix.lower() in WATCH_SUFFIXES and path.is_file():
                try:
                    state[path] = path.stat().st_mtime
                except OSError:
                    pass
    return state


def run_robot() -> int:
    print("\n" + "=" * 60)
    print("🤖 Serial Hub Robot — executando testes…")
    print("=" * 60)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=line"],
        cwd=ROOT,
        env={**dict(**__import__("os").environ), "SERIAL_HUB_TESTING": "1"},
    )
    if result.returncode == 0:
        print("✅ Todos os testes passaram.\n")
    else:
        print("❌ Falha nos testes — corrija antes de seguir.\n")
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Robô de testes contínuo do Serial Hub")
    parser.add_argument("--interval", type=float, default=3.0, help="Segundos entre verificações")
    parser.add_argument("--once", action="store_true", help="Roda uma vez e sai")
    args = parser.parse_args()

    last = snapshot_mtimes()
    exit_code = run_robot()
    if args.once:
        return exit_code

    print(f"Observando {', '.join(WATCH_DIRS)}/ (intervalo {args.interval}s). Ctrl+C para parar.\n")
    try:
        while True:
            time.sleep(args.interval)
            current = snapshot_mtimes()
            if current != last:
                changed = set(current) ^ set(last)
                if changed:
                    sample = next(iter(changed), None)
                    if sample:
                        print(f"Alteração detectada ({sample.relative_to(ROOT)})…")
                last = current
                exit_code = run_robot()
    except KeyboardInterrupt:
        print("\nRobô encerrado.")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
