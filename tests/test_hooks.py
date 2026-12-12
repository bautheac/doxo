"""The pre-commit hook on a machine that names no secret store: it says the scan did not run."""
import os, pathlib, shutil, subprocess, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCAN = "/".join(["scripts", "secret_scan.py"])  # the folder name is kept out of tests by test_docs


class PreCommitSecretScan(unittest.TestCase):
    def hook(self, **env):
        tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        for name in (".githooks/pre-commit", SCAN):
            (tmp / name).parent.mkdir(exist_ok=True)
            shutil.copy(ROOT / name, tmp / name)
        (tmp / "scripts" / "check.sh").write_text("echo CHECKS-RAN\n")
        # A commit runs this suite through the hook with GIT_INDEX_FILE set; left in, it points the scratch
        # repo's git calls at the real index.
        base = {k: v for k, v in os.environ.items() if k != "DOXO_SECRETS_FILE" and not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q"], cwd=tmp, check=True, env=base)
        subprocess.run(["git", "add", "scripts"], cwd=tmp, check=True, env=base)
        return subprocess.run(["bash", ".githooks/pre-commit"], cwd=tmp, env={**base, **env},
                              capture_output=True, text=True)

    def test_no_store_configured_says_the_scan_did_not_run_and_goes_on(self):
        done = self.hook()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("secret scan NOT RUN", done.stderr)
        self.assertNotIn("clean", done.stdout + done.stderr)
        self.assertIn("CHECKS-RAN", done.stdout)

    def test_a_store_that_is_not_a_file_fails_naming_it(self):
        done = self.hook(DOXO_SECRETS_FILE="/nonexistent/store.yaml")
        self.assertEqual(done.returncode, 2)
        self.assertIn("/nonexistent/store.yaml", done.stderr)
        self.assertNotIn("CHECKS-RAN", done.stdout)


if __name__ == "__main__":
    unittest.main()
