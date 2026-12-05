"""Installer checks using temporary repositories and stubbed external tools.

Run with Bash 4+ (the installer uses associative arrays):
    BASH_BIN=/opt/homebrew/bin/bash python3 -m unittest discover -s tests -v
"""

import errno
import os
import pty
import select
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
BASH = os.environ.get("BASH_BIN", "bash")
BEGIN = "# >>> ai-agent-profile-template >>>"
END = "# <<< ai-agent-profile-template <<<"


class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        version = subprocess.check_output(
            [BASH, "-c", 'echo "${BASH_VERSINFO[0]}"'], text=True
        )
        if int(version) < 4:
            raise RuntimeError("Set BASH_BIN to Bash 4+; the installer requires associative arrays")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.repo = self.base / "repo with spaces"
        self.repo.mkdir()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        # Avoid downloads, real direnv authorization, and interactive authentication.
        for tool in ("gum", "direnv"):
            stub = self.bin / tool
            stub.write_text("#!/bin/sh\nexit 0\n")
            stub.chmod(0o755)
        # Keep real user-installed CLIs out of all test runs.
        self.env = dict(os.environ, PATH=f"{self.bin}:/usr/bin:/bin")
        self.login_log = self.base / "freehand-login.log"
        self.env["FREEHAND_TEST_LOG"] = str(self.login_log)
        freehand = self.bin / "freehand"
        freehand.write_text(
            '#!/bin/sh\n'
            'printf "%s\\n" "$FREEHAND_HOME" "$@" >> "$FREEHAND_TEST_LOG"\n'
            'exit "${FREEHAND_TEST_EXIT:-0}"\n'
        )
        freehand.chmod(0o755)
        # Avoid the optional Brewfile prompt.
        (self.repo / "Brewfile").write_text("# Existing project tooling\n")

    def install(self, answers):
        result = subprocess.run(
            [BASH, str(ROOT / "install.sh"), str(self.repo)],
            input=answers, text=True, capture_output=True, env=self.env, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def install_interactively(self, confirm=True):
        # Exercise the real has_tty branch without starting a real login/browser.
        (self.bin / "gum").write_text(
            '#!/bin/sh\n'
            'case "$1" in\n'
            '  choose) printf "Freehand\\n" ;;\n'
            f'  confirm) exit {0 if confirm else 1} ;;\n'
            'esac\n'
        )
        master, slave = pty.openpty()
        output = bytearray()
        try:
            process = subprocess.Popen(
                [BASH, str(ROOT / "install.sh"), str(self.repo)],
                stdin=slave, stdout=slave, stderr=slave, env=self.env,
            )
            os.close(slave)
            slave = None
            deadline = time.monotonic() + 15
            try:
                while True:
                    if time.monotonic() > deadline:
                        self.fail("Interactive installer timed out")
                    if select.select([master], [], [], 0.1)[0]:
                        try:
                            chunk = os.read(master, 65536)
                        except OSError as exc:
                            if exc.errno != errno.EIO:
                                raise
                            break
                        if not chunk:
                            break
                        output.extend(chunk)
                process.wait(timeout=5)
                self.assertEqual(process.returncode, 0, output.decode())
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        finally:
            os.close(master)
            if slave is not None:
                os.close(slave)
        return output.decode()

    def profile_path(self, envrc, variable="FREEHAND_HOME"):
        subdir = self.repo / "nested"
        subdir.mkdir(exist_ok=True)
        return subprocess.check_output(
            [BASH, "-c", 'source "$DIRENV_FILE"; printf "%s" "${!1}"',
             "profile-path", variable],
            cwd=subdir, env=dict(self.env, DIRENV_FILE=str(envrc)), text=True,
        )

    def test_fresh_freehand_profile_and_rerun(self):
        # Decline the seven other tools, select Freehand.
        output = self.install("nnnnnnny")
        envrc = self.repo / ".envrc"
        initial = envrc.read_text()
        self.assertIn("Freehand", output)
        self.assertIn("Installer was not running interactively.", output)
        self.assertIn('FREEHAND_HOME="$PWD/.agent-profile/freehand" freehand login', output)
        self.assertFalse(self.login_log.exists())
        self.assertIn('export FREEHAND_HOME="${PROFILE_DIR}/freehand"', initial)
        self.assertNotIn("export CODEX_HOME=", initial)
        profile = self.repo / ".agent-profile" / "freehand"
        self.assertTrue(profile.is_dir())
        self.assertEqual(list(profile.iterdir()), [])
        self.assertEqual(self.profile_path(envrc), str(profile))
        self.assertIn(".agent-profile/", (self.repo / ".gitignore").read_text())
        # Auth state must remain untouched when the installer is rerun.
        sentinel = profile / "auth.json"
        sentinel.write_text('{"test": "preserve"}\n')
        output = self.install("nnnnnnn")
        self.assertIn("Keeping Freehand", output)
        self.assertNotIn("Additional Freehand step:", output)
        self.assertFalse(self.login_log.exists())
        self.assertEqual(envrc.read_text(), initial)
        self.assertEqual(sentinel.read_text(), '{"test": "preserve"}\n')

    def test_fresh_atlassian_profile_and_rerun(self):
        # Decline the first six tools, select Atlassian, decline Freehand.
        self.env["ACLI_CONFIG_DIR"] = str(self.base / "global-config")
        output = self.install("nnnnnnyn")
        envrc = self.repo / ".envrc"
        initial = envrc.read_text()
        profile = self.repo / ".agent-profile" / "acli"
        self.assertIn("Atlassian CLI", output)
        self.assertEqual(initial.count("export ACLI_CONFIG_DIR="), 1)
        self.assertIn('export ACLI_CONFIG_DIR="${PROFILE_DIR}"', initial)
        self.assertNotIn("export FREEHAND_HOME=", initial)
        self.assertTrue(profile.is_dir())
        self.assertEqual(list(profile.iterdir()), [])
        # ACLI appends the `acli/` child directory itself; the export must be the base.
        self.assertEqual(
            self.profile_path(envrc, "ACLI_CONFIG_DIR"), str(profile.parent)
        )
        self.assertFalse((self.base / "global-config").exists())
        self.assertIn(".agent-profile/", (self.repo / ".gitignore").read_text())
        sentinel = profile / "config.yml"
        sentinel.write_text("test: preserve\n")
        output = self.install("nnnnnnn")
        self.assertIn("Keeping Atlassian CLI", output)
        self.assertEqual(envrc.read_text(), initial)
        self.assertEqual(sentinel.read_text(), "test: preserve\n")
        self.assertFalse(self.login_log.exists())

    def test_detect_existing_custom_atlassian_profile(self):
        envrc = self.repo / ".envrc"
        original = 'export ACLI_CONFIG_DIR="/custom/atlassian"\nexport CUSTOM=keep\n'
        envrc.write_text(original)
        output = self.install("nnnnnnn")
        self.assertIn("Keeping Atlassian CLI", output)
        self.assertEqual(envrc.read_text(), original)
        self.assertFalse(self.login_log.exists())

    def test_unselected_atlassian_is_not_configured(self):
        # Select Codex only.
        self.install("nnynnnnn")
        self.assertNotIn("ACLI_CONFIG_DIR", (self.repo / ".envrc").read_text())
        self.assertFalse((self.repo / ".agent-profile" / "acli").exists())

    def test_example_anchors_atlassian_to_repo(self):
        envrc = self.repo / ".envrc"
        shutil.copyfile(ROOT / ".envrc.example", envrc)
        self.assertEqual(
            self.profile_path(envrc, "ACLI_CONFIG_DIR"),
            str(self.repo / ".agent-profile"),
        )

    def test_add_to_existing_managed_block(self):
        envrc = self.repo / ".envrc"
        envrc.write_text(
            f"export CUSTOM_BEFORE=keep\n{BEGIN}\n"
            'export CODEX_HOME="${PROFILE_DIR}/codex"\n'
            'export ACLI_CONFIG_DIR="${PROFILE_DIR}"\n'
            f"{END}\nexport CUSTOM_AFTER=keep\n"
        )
        # Codex and Atlassian are detected; decline five others and add Freehand.
        self.install("nnnnny")
        text = envrc.read_text()
        for variable in ("CODEX_HOME", "ACLI_CONFIG_DIR", "FREEHAND_HOME"):
            self.assertEqual(text.count(f"export {variable}="), 1)
        self.assertEqual(text.count(BEGIN), 1)
        self.assertTrue(text.startswith("export CUSTOM_BEFORE=keep\n"))
        self.assertTrue(text.endswith("export CUSTOM_AFTER=keep\n"))

    def test_detect_existing_custom_freehand_profile(self):
        envrc = self.repo / ".envrc"
        original = 'export FREEHAND_HOME="/custom/freehand"\nexport CUSTOM=keep\n'
        envrc.write_text(original)
        output = self.install("nnnnnnn")
        self.assertIn("Keeping Freehand", output)
        self.assertNotIn("Additional Freehand step:", output)
        self.assertFalse(self.login_log.exists())
        self.assertEqual(envrc.read_text(), original)

    def test_append_to_custom_envrc(self):
        envrc = self.repo / ".envrc"
        original = "# Project configuration\nexport CUSTOM=keep\n"
        envrc.write_text(original)
        self.install("nnnnnnny")
        self.assertTrue(envrc.read_text().startswith(original))
        self.assertEqual(envrc.read_text().count("export FREEHAND_HOME="), 1)

    def test_unselected_freehand_is_not_configured(self):
        # Select Codex only; no GitHub auth or Claude setup side effects.
        self.install("nnynnnnn")
        self.assertNotIn("FREEHAND_HOME", (self.repo / ".envrc").read_text())
        self.assertFalse((self.repo / ".agent-profile" / "freehand").exists())

    def test_confirmed_login_uses_repo_profile(self):
        # An inherited global setting must not determine the login destination.
        self.env["FREEHAND_HOME"] = str(self.base / "global-profile")
        output = self.install_interactively()
        self.assertEqual(
            self.login_log.read_text().splitlines(),
            [str(self.repo / ".agent-profile" / "freehand"), "login"],
        )
        self.assertIn("Repo-local Freehand login was completed during install.", output)
        self.assertNotIn("Additional Freehand step:", output)
        self.assertFalse((self.base / "global-profile").exists())
        self.install_interactively()
        self.assertEqual(len(self.login_log.read_text().splitlines()), 2)

    def test_declined_login_prints_manual_step(self):
        output = self.install_interactively(confirm=False)
        self.assertFalse(self.login_log.exists())
        self.assertIn("Freehand login was skipped during install.", output)
        self.assertIn('FREEHAND_HOME="$PWD/.agent-profile/freehand" freehand login', output)

    def test_failed_login_does_not_fail_install(self):
        self.env["FREEHAND_TEST_EXIT"] = "1"
        output = self.install_interactively()
        self.assertTrue(self.login_log.exists())
        self.assertIn("Freehand login did not complete during install.", output)
        self.assertIn("Installation complete!", output)
        self.assertIn('FREEHAND_HOME="$PWD/.agent-profile/freehand" freehand login', output)

    def test_missing_cli_prints_install_and_login_instructions(self):
        (self.bin / "freehand").unlink()
        output = self.install_interactively()
        self.assertIn("Freehand CLI ('freehand') was not found.", output)
        self.assertIn('FREEHAND_HOME="$PWD/.agent-profile/freehand" freehand login', output)
        self.assertFalse(self.login_log.exists())

    def test_example_anchors_freehand_to_repo(self):
        envrc = self.repo / ".envrc"
        shutil.copyfile(ROOT / ".envrc.example", envrc)
        self.assertEqual(
            self.profile_path(envrc), str(self.repo / ".agent-profile" / "freehand")
        )


if __name__ == "__main__":
    unittest.main()
