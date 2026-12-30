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


class RepoTest(unittest.TestCase):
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

    def run_reduct(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), *args],
                           cwd=self.dir, env=self.env, capture_output=True, encoding="utf-8")
        return r.returncode, r.stdout + r.stderr


class LintTest(RepoTest):
    def lint(self, *args, med="med.md"):
        return self.run_reduct("lint", "HEAD~1..HEAD", "--med", med, *args)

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

    def test_チェックリストの印だけの変更は指摘しない(self):
        todo = MED.replace("\nc\n", "\n- [ ] c\n")
        self.commit(todo, "list")
        self.commit(todo.replace("[ ]", "[x]"), "done")
        self.assertIn("指摘 0件", self.lint()[1])
        self.commit(todo.replace("[ ] c", "[x] c2"), "change")
        self.assertIn("med-without-updated", self.lint()[1])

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


class GuessesTest(RepoTest):
    def guess(self, place="Deciding/戦術", subject="作る", text="Guessed: 色は青\n\n"):
        self.commit(MED, f"{subject}\n\n{text}Reduct-Guessed: {place}\n")

    def see(self, trailer, place="Deciding/戦術"):
        self.commit(MED, f"見た\n\n{trailer}: {place}\n")

    def guesses(self, *args):
        code, out = self.run_reduct("guesses", *args)
        self.assertEqual(code, 0, out)
        return out

    def test_推測を箇所とコミットと中身つきで出す(self):
        self.guess()
        out = self.guesses()
        for expected in ("Deciding/戦術", "作る", "色は青", "1か所、1コミット"):
            self.assertIn(expected, out)

    def test_あとのコミットで採用されたら出さない(self):
        self.guess()
        self.see("Reduct-Adopted")
        self.assertIn("0か所", self.guesses())

    def test_更新されただけの推測は_更新があったと添えて残す(self):
        self.guess()
        self.assertNotIn("このあと箇所を更新", self.guesses())
        self.see("Reduct-Updated")
        out = self.guesses()
        self.assertIn("1か所", out)
        self.assertIn("このあと箇所を更新", out)

    def test_ほかの箇所の採用では消えない(self):
        self.guess()
        self.see("Reduct-Adopted", "Deciding/戦略")
        self.assertIn("1か所", self.guesses())

    def test_採用のあとの推測は出す(self):
        self.guess(subject="前の推測")
        self.see("Reduct-Adopted")
        self.guess(subject="後の推測")
        out = self.guesses()
        self.assertIn("後の推測", out)
        self.assertNotIn("前の推測", out)

    def test_同じコミットの更新では消えない(self):
        self.commit(MED, "書き換える\n\nReduct-Updated: Deciding/戦術\nReduct-Guessed: Deciding/戦術\n")
        self.assertIn("1か所", self.guesses())

    def test_並行するブランチの採用では消えず_取り込んだあとの採用で消える(self):
        self.git("branch", "side")
        self.guess()
        self.git("checkout", "-q", "side")
        self.see("Reduct-Adopted")
        self.git("merge", "-q", "--no-edit", "-")
        self.assertIn("1か所", self.guesses())
        self.see("Reduct-Adopted")
        self.assertIn("0か所", self.guesses())

    def test_上の層から並べる(self):
        self.guess("Deciding/戦術")
        self.guess("Motivating/思い")
        out = self.guesses()
        self.assertLess(out.index("Motivating/思い"), out.index("Deciding/戦術"))

    def test_複数行のGuessedを次の項目の手前まで読む(self):
        self.guess(text="Guessed: 色は青\n形は丸\nRedirecting: 別の話\n\n")
        out = self.guesses()
        self.assertIn("色は青 形は丸", out)
        self.assertNotIn("別の話", out)

    def test_中身が書かれていない推測も出す(self):
        self.guess(text="")
        self.assertIn("本文に Guessed がない", self.guesses())

    def test_履歴が読めなければ推測なしと言わない(self):
        self.assertEqual(self.run_reduct("guesses", "none")[0], 2)


class WhyTest(RepoTest):
    PLACED = MED.replace("\nc\n", "\n### 戦術：今\n\nc\n\n### 戦略：何を\n\ne\n")

    def record(self, med, subject, trailer="Reduct-Updated: Deciding/戦術", reason="色を変えた"):
        self.commit(med, f"{subject}\n\nReflecting: {reason}\nRealizing: y\nRedirecting: z\n\n{trailer}\n")

    def why(self, *args, code=0):
        got, out = self.run_reduct("why", *args, "--med", "med.md")
        self.assertEqual(got, code, out)
        return out

    def test_更新と採用の理由を新しい順に出す(self):
        self.record(self.PLACED, "先の更新", reason="理由その一")
        self.record(self.PLACED, "後の採用", "Reduct-Adopted: Deciding/戦術", reason="理由その二")
        self.record(self.PLACED, "よその更新", "Reduct-Updated: Deciding/戦略")
        out = self.why("Deciding/戦術")
        self.assertLess(out.index("理由その二"), out.index("理由その一"))
        self.assertIn("採用 後の採用", out)
        self.assertNotIn("よその更新", out)
        self.assertNotIn("Reduct-Updated:", out)

    def test_見出しだけでも1つに決まれば受け付ける(self):
        self.record(self.PLACED, "更新")
        self.assertIn("Deciding/戦術", self.why("戦術"))

    def test_ない箇所には候補を出して失敗する(self):
        self.record(self.PLACED, "更新")
        self.assertIn("Deciding/戦略", self.why("Deciding/戦", code=2))

    def test_記録がなければ_ないと言う(self):
        self.record(self.PLACED, "更新")
        self.assertIn("更新も採用も記録がない", self.why("Deciding/戦略", code=1))

    def test_見ていない推測を_見分けられるように出す(self):
        self.record(self.PLACED, "更新", "Reduct-Updated: Deciding/戦術\nReduct-Guessed: Deciding/戦術")
        self.commit(self.PLACED, "作る\n\nGuessed: 形は丸\n\nReduct-Guessed: Deciding/戦術\n")
        out = self.why("戦術")
        self.assertIn("更新 更新（人間が見ていない推測を含む）", out)
        self.assertIn("形は丸", out)
        self.record(self.PLACED, "見た", "Reduct-Adopted: Deciding/戦術")
        out = self.why("戦術")
        self.assertNotIn("人間が見ていない", out)

    def test_見出しができたところから記録があれば_前の名前を疑えると知らせる(self):
        self.record(self.PLACED, "更新")
        self.assertIn("別の名前だったときの記録は、ここには出ない", self.why("戦術"))

    def test_見出しが先にあって記録がなければ_途切れを知らせる(self):
        self.commit(self.PLACED, "記録なしで作る")
        self.record(self.PLACED.replace("\nc\n", "\nc2\n"), "更新")
        self.assertIn("それより前の理由は記録がない", self.why("戦術"))

    def test_今のMEDにない名前の記録も_そうと断って出す(self):
        self.record(self.PLACED, "更新")
        self.record(self.PLACED.replace("戦術", "作戦"), "改名", "Reduct-Updated: Deciding/作戦")
        out = self.why("Deciding/戦術")
        self.assertIn("今のMEDに、この見出しはない", out)
        self.assertIn("更新 更新", out)

    def test_古い記録は見出しだけにし_allで中身も出す(self):
        for n in range(4):
            self.record(self.PLACED, f"更新{n}", reason=f"理由{n}")
        self.assertNotIn("理由0", self.why("戦術"))
        self.assertIn("更新0", self.why("戦術"))
        self.assertIn("理由0", self.why("戦術", "--all"))


if __name__ == "__main__":
    unittest.main()
