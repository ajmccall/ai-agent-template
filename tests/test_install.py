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
        self.gcloud_log = self.base / "gcloud.log"
        self.env["GCLOUD_TEST_LOG"] = str(self.gcloud_log)
        gcloud = self.bin / "gcloud"
        gcloud.write_text(
            '#!/bin/sh\n'
            'printf "%s|%s|%s\\n" "$CLOUDSDK_CONFIG" "${CLOUDSDK_CORE_PROJECT-unset}" "$*" >> "$GCLOUD_TEST_LOG"\n'
            'exit "${GCLOUD_TEST_EXIT:-0}"\n'
        )
        gcloud.chmod(0o755)
        # Avoid the optional Brewfile prompt.
        (self.repo / "Brewfile").write_text("# Existing project tooling\n")

    def install(self, answers):
        result = subprocess.run(
            [BASH, str(ROOT / "install.sh"), str(self.repo)],
            input=answers, text=True, capture_output=True, env=self.env, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def install_interactively(self, confirm=True, choose="Freehand", text_input=""):
        # Exercise the real has_tty branch without starting a real login/browser.
        (self.bin / "gum").write_text(
            '#!/bin/sh\n'
            'case "$1" in\n'
            f'  choose) printf "{choose}\\n" ;;\n'
            f'  confirm) exit {0 if confirm else 1} ;;\n'
            f'  input) printf "{text_input}\\n" ;;\n'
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
        # Decline the seven earlier tools, select Freehand, decline Google Cloud CLI.
        output = self.install("nnnnnnnyn")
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
        output = self.install("nnnnnnnn")
        self.assertIn("Keeping Freehand", output)
        self.assertNotIn("Additional Freehand step:", output)
        self.assertFalse(self.login_log.exists())
        self.assertEqual(envrc.read_text(), initial)
        self.assertEqual(sentinel.read_text(), '{"test": "preserve"}\n')

    def test_fresh_atlassian_profile_and_rerun(self):
        # Decline the first six tools, select Atlassian, decline Freehand and Google Cloud CLI.
        self.env["ACLI_CONFIG_DIR"] = str(self.base / "global-config")
        output = self.install("nnnnnnynn")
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
        output = self.install("nnnnnnnn")
        self.assertIn("Keeping Atlassian CLI", output)
        self.assertEqual(envrc.read_text(), initial)
        self.assertEqual(sentinel.read_text(), "test: preserve\n")
        self.assertFalse(self.login_log.exists())

    def test_detect_existing_custom_atlassian_profile(self):
        envrc = self.repo / ".envrc"
        original = 'export ACLI_CONFIG_DIR="/custom/atlassian"\nexport CUSTOM=keep\n'
        envrc.write_text(original)
        output = self.install("nnnnnnnn")
        self.assertIn("Keeping Atlassian CLI", output)
        self.assertEqual(envrc.read_text(), original)
        self.assertFalse(self.login_log.exists())

    def test_unselected_atlassian_is_not_configured(self):
        # Select Codex only.
        self.install("nnynnnnnn")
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
        # Codex and Atlassian are detected; decline five others, add Freehand, decline Google Cloud CLI.
        self.install("nnnnnyn")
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
        output = self.install("nnnnnnnn")
        self.assertIn("Keeping Freehand", output)
        self.assertNotIn("Additional Freehand step:", output)
        self.assertFalse(self.login_log.exists())
        self.assertEqual(envrc.read_text(), original)

    def test_append_to_custom_envrc(self):
        envrc = self.repo / ".envrc"
        original = "# Project configuration\nexport CUSTOM=keep\n"
        envrc.write_text(original)
        self.install("nnnnnnnyn")
        self.assertTrue(envrc.read_text().startswith(original))
        self.assertEqual(envrc.read_text().count("export FREEHAND_HOME="), 1)

    def test_unselected_freehand_is_not_configured(self):
        # Select Codex only; no GitHub auth or Claude setup side effects.
        self.install("nnynnnnnn")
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

    def gcloud_calls(self):
        if not self.gcloud_log.exists():
            return []
        return [line.split("|") for line in self.gcloud_log.read_text().splitlines()]

    def test_fresh_gcloud_profile_and_rerun(self):
        # Decline the eight other tools, select Google Cloud CLI.
        output = self.install("nnnnnnnny")
        envrc = self.repo / ".envrc"
        initial = envrc.read_text()
        profile = self.repo / ".agent-profile" / "gcloud"
        self.assertIn("Google Cloud CLI", output)
        self.assertIn('export CLOUDSDK_CONFIG="${PROFILE_DIR}/gcloud"', initial)
        self.assertNotIn("export FREEHAND_HOME=", initial)
        self.assertTrue(profile.is_dir())
        self.assertEqual(list(profile.iterdir()), [])
        self.assertEqual(self.profile_path(envrc, "CLOUDSDK_CONFIG"), str(profile))
        self.assertIn("Installer was not running interactively.", output)
        self.assertIn('CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud auth login', output)
        self.assertIn("gcloud config set project YOUR_PROJECT_ID", output)
        self.assertEqual(self.gcloud_calls(), [])
        # Existing gcloud state must survive a rerun without repeating setup.
        sentinel = profile / "credentials.db"
        sentinel.write_text("preserve")
        output = self.install("nnnnnnnn")
        self.assertIn("Keeping Google Cloud CLI", output)
        self.assertNotIn("Additional Google Cloud CLI steps:", output)
        self.assertEqual(envrc.read_text(), initial)
        self.assertEqual(sentinel.read_text(), "preserve")
        self.assertEqual(self.gcloud_calls(), [])

    def test_gcloud_envrc_clears_inherited_overrides(self):
        envrc = self.repo / ".envrc"
        shutil.copyfile(ROOT / ".envrc.example", envrc)
        overrides = (
            "CLOUDSDK_ACTIVE_CONFIG_NAME", "CLOUDSDK_CORE_ACCOUNT", "CLOUDSDK_CORE_PROJECT",
            "CLOUDSDK_AUTH_ACCESS_TOKEN_FILE", "CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE",
            "CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT", "GOOGLE_APPLICATION_CREDENTIALS",
        )
        env = dict(self.env, DIRENV_FILE=str(envrc), CLOUDSDK_CONFIG="/global/gcloud")
        env.update({name: "global" for name in overrides})
        script = 'source "$DIRENV_FILE"; printf "%s\\n" "$CLOUDSDK_CONFIG"; '
        script += "".join(f'printf "%s\\n" "${{{name}-unset}}"; ' for name in overrides)
        lines = subprocess.check_output([BASH, "-c", script], cwd=self.repo, env=env, text=True).splitlines()
        self.assertEqual(lines[0], str(self.repo / ".agent-profile" / "gcloud"))
        self.assertEqual(lines[1:], ["unset"] * len(overrides))

    def test_detect_existing_custom_gcloud_profile(self):
        envrc = self.repo / ".envrc"
        original = 'export CLOUDSDK_CONFIG="/custom/gcloud"\nexport CUSTOM=keep\n'
        envrc.write_text(original)
        output = self.install("nnnnnnnn")
        self.assertIn("Keeping Google Cloud CLI", output)
        self.assertEqual(envrc.read_text(), original)
        self.assertEqual(self.gcloud_calls(), [])

    def test_gcloud_interactive_login_and_project_use_repo_profile(self):
        # Inherited global settings must not redirect login or the project write.
        self.env["CLOUDSDK_CONFIG"] = str(self.base / "global-gcloud")
        self.env["CLOUDSDK_CORE_PROJECT"] = "global-project"
        output = self.install_interactively(choose="Google Cloud CLI", text_input="  client-project  ")
        profile = str(self.repo / ".agent-profile" / "gcloud")
        self.assertEqual(self.gcloud_calls(), [
            [profile, "unset", "auth login"],
            [profile, "unset", "config set project client-project"],
        ])
        self.assertIn("Repo-local gcloud auth was completed during install.", output)
        self.assertIn("Repo-local gcloud project: client-project", output)
        self.assertNotIn("Additional Google Cloud CLI steps:", output)
        self.assertFalse((self.base / "global-gcloud").exists())
        # Rerunning must not repeat login.
        self.install_interactively(choose="", text_input="other-project")
        self.assertEqual(len(self.gcloud_calls()), 2)

    def test_gcloud_declined_login_and_blank_project_print_manual_steps(self):
        output = self.install_interactively(confirm=False, choose="Google Cloud CLI")
        self.assertEqual(self.gcloud_calls(), [])
        self.assertIn("gcloud auth login was skipped during install.", output)
        self.assertIn('CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud auth login', output)
        self.assertIn("gcloud config set project YOUR_PROJECT_ID", output)

    def test_gcloud_failed_login_does_not_fail_install(self):
        self.env["GCLOUD_TEST_EXIT"] = "1"
        output = self.install_interactively(choose="Google Cloud CLI", text_input="client-project")
        self.assertIn("gcloud auth login did not complete during install.", output)
        self.assertIn("Could not set gcloud project to client-project", output)
        self.assertIn("Installation complete!", output)

    def test_gcloud_missing_cli_prints_manual_steps(self):
        (self.bin / "gcloud").unlink()
        output = self.install_interactively(choose="Google Cloud CLI")
        self.assertIn("Google Cloud CLI ('gcloud') was not found.", output)
        self.assertIn('CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud auth login', output)


if __name__ == "__main__":
    unittest.main()
