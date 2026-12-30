#!/usr/bin/env python3
"""Unit tests proving HWD's three-proof release verifier handles non-checkout / [skip ci]
commits cleanly WITHOUT allowing any commit to bypass checkout safeguards.

Run: python tests/test_verify_production_release.py
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import verify_production_release as vpr


# Preserve the leading dot in .github for local diffs and API comparisons.
for protected in vpr.PROTECTED_CHECKOUT_PATTERNS:
    sample = protected.replace("**", "index.html").replace("*", "test")
    for variant in (sample, "./" + sample, sample.replace("/", chr(92))):
        assert vpr.path_matches_any(variant), variant
assert not vpr.path_matches_any("github/workflows/unrelated.yml")


def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def _init_repo(tmp):
    repo = pathlib.Path(tmp) / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Tester")
    _git(repo, "config", "user.email", "tester@example.com")
    (repo / "content").mkdir()
    (repo / "content" / "names.bin").write_text("v1\n", encoding="utf-8")
    (repo / "pricing.js").write_text("console.log('v1');\n", encoding="utf-8")
    (repo / "build.py").write_text("print('v1')\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "initial verified checkout")
    return repo, _git(repo, "rev-parse", "HEAD")


def main():
    with tempfile.TemporaryDirectory(prefix="hwd_verifier_test_") as tmp:
        repo, base_sha = _init_repo(tmp)
        runs = [{"id": 1001, "status": "completed", "conclusion": "success", "head_sha": base_sha, "updated_at": "2026-12-30T12:00:00Z"}]

        # 1. Exact verified SHA passes
        ok, detail = vpr.evaluate_regression_coverage(base_sha, runs, repo_dir=repo)
        assert ok, f"Exact verified SHA should pass: {detail}"
        print(f"[PASS] exact verified SHA: {detail}")

        # 2. Non-checkout automated refresh (like content/names.bin) passes by inheriting base_sha
        (repo / "content" / "names.bin").write_text("v2\n", encoding="utf-8")
        _git(repo, "add", "content/names.bin")
        _git(repo, "commit", "-m", "Names: refresh the sealed account list [skip ci]")
        names_sha = _git(repo, "rev-parse", "HEAD")
        ok, detail = vpr.evaluate_regression_coverage(names_sha, runs, repo_dir=repo)
        assert ok, f"Non-checkout names.bin refresh should pass: {detail}"
        print(f"[PASS] non-checkout automated commit: {detail}")

        # 3. [skip ci] commit touching a protected checkout file MUST FAIL CLOSED
        (repo / "pricing.js").write_text("console.log('tampered');\n", encoding="utf-8")
        _git(repo, "add", "pricing.js")
        _git(repo, "commit", "-m", "chore: harmless tweak [skip ci]")
        tampered_sha = _git(repo, "rev-parse", "HEAD")
        ok, detail = vpr.evaluate_regression_coverage(tampered_sha, runs, repo_dir=repo)
        assert not ok and "pricing.js" in detail, f"[skip ci] commit touching pricing.js MUST fail: {ok} {detail}"
        print(f"[PASS] [skip ci] touching pricing.js rejected: {detail}")

        # 4. Subsequent non-checkout commit AFTER tampered_sha STILL FAILS CLOSED until regression passes
        (repo / "content" / "names.bin").write_text("v3\n", encoding="utf-8")
        _git(repo, "add", "content/names.bin")
        _git(repo, "commit", "-m", "Names: refresh again [skip ci]")
        after_sha = _git(repo, "rev-parse", "HEAD")
        ok, detail = vpr.evaluate_regression_coverage(after_sha, runs, repo_dir=repo)
        assert not ok and "pricing.js" in detail, f"Later non-checkout commit MUST NOT launder unverified checkout edit: {ok} {detail}"
        print(f"[PASS] unverified checkout edit cannot be laundered by later bot commit: {detail}")

        # 5. Once Checkout & Partner Regression passes on after_sha, it passes again
        runs_after = [{"id": 1002, "status": "completed", "conclusion": "success", "head_sha": after_sha, "updated_at": "2026-12-30T13:00:00Z"}] + runs
        ok, detail = vpr.evaluate_regression_coverage(after_sha, runs_after, repo_dir=repo)
        assert ok, f"Passing regression at HEAD should pass: {detail}"
        print(f"[PASS] verified after new regression run: {detail}")

        # 6. Remote API fallback with >=300 files (truncation) MUST FAIL CLOSED
        def fake_truncated_api(_url):
            return {"status": "ahead", "files": [{"filename": f"content/f{i}.bin"} for i in range(300)]}

        ok, detail = vpr.evaluate_regression_coverage("deadbeef" * 5, [{"id": 9, "status": "completed", "conclusion": "success", "head_sha": "cafebabe" * 5}], repo_dir=None, api_get=fake_truncated_api)
        assert not ok and "300-file truncation" in detail, f"300-file truncated API diff MUST fail closed: {ok} {detail}"
        print(f"[PASS] 300-file GitHub API truncation fails closed: {detail}")

    print("ALL HWD VERIFIER NON-BYPASS TESTS PASSED")


if __name__ == "__main__":
    main()
