import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "prove", "summary.py")


def run(log, status, seconds="7"):
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "summary.md")
        env = dict(os.environ, GITHUB_STEP_SUMMARY=out, RATTLE_SUMMARY_COMPILER="cargo rattle 0.1.0-preview.1+57318d650629")
        done = subprocess.run([sys.executable, "-I", SCRIPT, os.path.join(HERE, "fixtures", log), str(status), seconds],
                              capture_output=True, text=True, env=env, encoding="utf-8")
        with open(out, encoding="utf-8") as f:
            return done.returncode, done.stdout, f.read()


class Summary(unittest.TestCase):
    def test_proved(self):
        code, annotations, text = run("proved.log", 0)
        self.assertEqual(code, 0)
        self.assertEqual(annotations, "")
        self.assertTrue(text.startswith("## Rattle: proved"))
        self.assertIn("| Steps | 5 |", text)
        self.assertIn("4.4 s for the proof", text)
        self.assertIn("`mid`", text)

    def test_proved_names_the_target_since_0_1_0(self):
        code, annotations, text = run("proved-0.1.0.log", 0)
        self.assertEqual(code, 0)
        self.assertEqual(annotations, "")
        self.assertTrue(text.startswith("## Rattle: proved"))
        self.assertIn("4.4 s for the proof", text)

    def test_refused_names_the_counterexample_first(self):
        code, annotations, text = run("refused.log", 101)
        self.assertEqual(code, 1)
        self.assertTrue(text.startswith("## Rattle: refused"))
        self.assertLess(text.index("**Counterexample:**"), text.index("goal `overflow_add-result`"))
        self.assertIn("**Counterexample:** a = 2147483648, b = 2147483648", text)
        self.assertIn("`midpoint` (src/main.rt:3)", text)
        self.assertIn("<details>", text)
        self.assertIn("::error title=Rattle refused,file=src/main.rt,line=8::", annotations)
        self.assertIn("counterexample: a = 2147483648, b = 2147483648", annotations)

    def test_open_goals_without_a_counterexample(self):
        code, annotations, text = run("no-tactic.log", 101)
        self.assertEqual(code, 1)
        self.assertIn("No counterexample was found", text)
        self.assertNotIn("**Counterexample:**", text)
        self.assertIn("goal `returns` (line 8)", text)
        self.assertEqual(annotations.count("::error"), 2)

    def test_a_status_that_is_not_zero_is_never_a_proof(self):
        code, _, text = run("proved.log", 1)
        self.assertEqual(code, 1)
        self.assertTrue(text.startswith("## Rattle: not proved") or text.startswith("## Rattle: refused"))

    def test_a_zero_without_the_word_proved_is_not_a_proof(self):
        code, _, text = run("empty.log", 0)
        self.assertEqual(code, 1)
        self.assertIn("did not say `Proved`", text)

    def test_any_other_error_shows_the_log(self):
        code, _, text = run("windows.log", 1)
        self.assertEqual(code, 1)
        self.assertIn("nothing models Windows", text)
        self.assertIn("What it said last:", text)

    def test_the_log_cannot_close_the_fence(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "x.log")
            with open(log, "w", encoding="utf-8") as f:
                f.write("error: x\n```\n## injected\n")
            out = os.path.join(tmp, "s.md")
            subprocess.run([sys.executable, "-I", SCRIPT, log, "1", "1"], env=dict(os.environ, GITHUB_STEP_SUMMARY=out),
                           capture_output=True)
            with open(out, encoding="utf-8") as f:
                text = f.read()
        self.assertIn("````", text)


if __name__ == "__main__":
    unittest.main()
