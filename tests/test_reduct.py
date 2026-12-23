import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "src" / "reduct.py"
MED = "# P\n\n## Motivating：なぜ\n\na\n\n## Envisioning：なに\n\nb\n\n## Deciding：どう\n\nc\n\n---\n\n## 未決事項\n\nd\n"
RES = "Reflecting: x\nRealizing: y\nRedirecting: z\n\n"
UPDATED = "Reduct-Updated: Deciding/戦術\n"


class LintTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for who in ("AUTHOR", "COMMITTER"):
            self.env[f"GIT_{who}_NAME"] = "t"
            self.env[f"GIT_{who}_EMAIL"] = "t@example.com"
        self.git("init", "-q")
        self.commit(MED, "init")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.dir, env=self.env, check=True, capture_output=True)

    def commit(self, med, message):
        (self.dir / "med.md").write_text(med, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def lint(self, *args, med="med.md"):
        r = subprocess.run([sys.executable, str(SCRIPT), "lint", "HEAD~1..HEAD", "--med", med, *args],
                           cwd=self.dir, env=self.env, capture_output=True, encoding="utf-8")
        return r.returncode, r.stdout + r.stderr

    def test_MEDを変えてトレーラーがなければ知らせる(self):
        self.commit(MED.replace("c", "c2"), "change")
        code, out = self.lint()
        self.assertIn("warn med-without-updated", out)
        self.assertEqual(code, 0)

    def test_使い手が選んだルールだけ失敗させる(self):
        self.commit(MED.replace("c", "c2"), "change")
        self.assertEqual(self.lint("--error", "med-without-updated")[0], 1)
        self.assertEqual(self.lint("--error", "updated-without-res")[0], 0)

    def test_型どおりなら指摘しない(self):
        self.commit(MED.replace("c", "c2"), "change\n\n" + RES + UPDATED)
        self.assertIn("指摘 0件", self.lint()[1])

    def test_MEDの外だけの変更は指摘しない(self):
        self.commit(MED.replace("\nd\n", "\nd2\n"), "change")
        self.assertIn("指摘 0件", self.lint()[1])

    def test_欠けているReと空のReを挙げる(self):
        body = "Reflecting: x\nRealizing:\n\n"
        self.commit(MED.replace("c", "c2"), "change\n\n" + body + UPDATED)
        self.assertIn("Realizing・Redirecting がない", self.lint()[1])

    def test_最後の段落にないトレーラーは数えない(self):
        self.commit(MED.replace("c", "c2"), "change\n\n" + RES + UPDATED + "\nあとがき\n")
        self.assertIn("med-without-updated", self.lint()[1])

    def test_MEDが見つからなければ問題なしと言わない(self):
        self.commit(MED, "same")
        self.assertEqual(self.lint(med="none.md")[0], 2)


if __name__ == "__main__":
    unittest.main()
