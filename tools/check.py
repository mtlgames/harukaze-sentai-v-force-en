"""The one-command check (the pre-commit hook runs it): every test module in tests/ and the script lint, side by side."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(job):
    r = subprocess.run([sys.executable, "-X", "utf8", *job], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace")
    return job, r.returncode, r.stdout


if __name__ == "__main__":
    # each module works in its own temp folder, so they can overlap
    jobs = [["-m", "unittest", f"tests/{p.name}"] for p in sorted((ROOT / "tests").glob("test_*.py"))]
    assert jobs, "no tests found"
    jobs.append(["tools/batches.py", "lint"])
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(run, jobs))
    for job, code, out in results:
        print(f"{'ok  ' if code == 0 else 'FAIL'} {' '.join(job)}: {out.strip().splitlines()[-1] if out.strip() else ''}")
        if code:
            print(out)
    sys.exit(any(code for _, code, _ in results))
