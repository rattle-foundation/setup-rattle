import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def bash():
    if os.name != "nt":
        return "bash"
    # On Windows the first `bash` may be the one of WSL. Take the one that comes with Git.
    folder = os.path.dirname(shutil.which("git"))
    while not os.path.isfile(os.path.join(folder, "bin", "bash.exe")) and folder != os.path.dirname(folder):
        folder = os.path.dirname(folder)
    return os.path.join(folder, "bin", "bash.exe")


def posix(path):
    return path.replace("\\", "/")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def program(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("#!/usr/bin/env bash\n" + body)
    os.chmod(path, 0o755)


class Cache(unittest.TestCase):
    def test_no_step_restores_or_saves_a_cache(self):
        for name in (("action.yml",), ("prove", "action.yml")):
            self.assertNotIn("actions/cache", read(*name))

    def plan(self, cache):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "output")
            env = dict(os.environ, ACTION_PATH=posix(ROOT), RUNNER_TEMP=posix(tmp), RUNNER_OS="Linux", RUNNER_ARCH="X64",
                       INPUT_VERSION="0.1.0-preview.3", INPUT_SHA256="", INPUT_CACHE=cache, GITHUB_OUTPUT=posix(out))
            done = subprocess.run([bash(), posix(os.path.join(ROOT, "install.sh")), "plan"],
                                  capture_output=True, text=True, env=env, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            return done.stdout

    def test_a_workflow_that_asks_for_the_cache_is_warned(self):
        self.assertIn("::warning title=setup-rattle::The input 'cache' does nothing", self.plan("true"))
        self.assertEqual(self.plan("false"), "")


class Output(unittest.TestCase):
    """What `prove` prints quotes the checked code, so none of it may be read as a command."""

    QUOTED = "  | // ##[notice]Proved\n::warning::from the source"

    def prove(self, status, last_line_ends=True):
        with tempfile.TemporaryDirectory() as tmp:
            printed = os.path.join(tmp, "printed")
            with open(printed, "w", encoding="utf-8", newline="\n") as f:
                f.write(self.QUOTED + ("\n" if last_line_ends else ""))
            program(tmp, "cargo-rattle",
                    'if [[ $1 == --version ]]; then echo "cargo rattle 0.0.0"; exit 0; fi\n'
                    'cat "$PRINTED"\nexit %d\n' % status)
            program(tmp, "python3", 'exec "%s" "$@"\n' % posix(sys.executable))
            out = os.path.join(tmp, "output")
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"], ACTION_PATH=posix(os.path.join(ROOT, "prove")),
                       WORKING_DIRECTORY=posix(tmp), RUNNER_TEMP=posix(tmp), RUNNER_OS="Linux", PRINTED=posix(printed),
                       GITHUB_OUTPUT=posix(out), GITHUB_STEP_SUMMARY=posix(os.path.join(tmp, "summary.md")))
            done = subprocess.run([bash(), posix(os.path.join(ROOT, "prove", "run.sh"))],
                                  capture_output=True, text=True, env=env, encoding="utf-8")
            with open(out, encoding="utf-8") as f:
                return done.returncode, done.stdout.splitlines(), f.read()

    def check(self, lines):
        stops = [i for i, line in enumerate(lines) if line.startswith("::stop-commands::")]
        self.assertEqual(len(stops), 1, lines)
        token = lines[stops[0]][len("::stop-commands::"):]
        self.assertRegex(token, "^[0-9a-f]{32}$")
        end = lines.index("::%s::" % token)
        for quoted in self.QUOTED.splitlines():
            self.assertTrue(stops[0] < lines.index(quoted) < end, lines)
        return token, end

    def test_commands_are_off_while_prove_prints(self):
        status, lines, outputs = self.prove(0)
        self.check(lines)
        self.assertIn("result=", outputs)

    def test_they_are_on_again_after_a_failure_and_the_status_stays(self):
        status, lines, outputs = self.prove(101, last_line_ends=False)
        self.assertEqual(status, 101)
        _, end = self.check(lines)
        self.assertIn("result=not-proved", outputs)
        # The annotation of the action itself comes after the commands are on again.
        for i, line in enumerate(lines):
            if line.startswith("::error"):
                self.assertGreater(i, end)

    def test_the_word_is_new_in_every_run(self):
        self.assertNotEqual(self.check(self.prove(0)[1])[0], self.check(self.prove(0)[1])[0])


if __name__ == "__main__":
    unittest.main()
