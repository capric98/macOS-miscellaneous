"""Installer checks use temporary homes; package/network/system writes are mocked."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
MACSHOT_DOMAIN = "com.sw33tlie.macshot.macshot"
MACSHOT_PREFERENCES = Path("Library/Preferences") / (MACSHOT_DOMAIN + ".plist")


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="macos-setup-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.env = os.environ.copy()
        for key in ("BASH_ENV", "ENV", "XDG_CONFIG_HOME", "BLE_VERSION", "ZDOTDIR"):
            self.env.pop(key, None)
        self.env.update(HOME=str(self.home), SETUP_SCRIPT=str(ROOT / "setup.sh"))

    def shell(self, code, *, success=True, answer=None):
        master = slave = None
        try:
            if answer is not None:
                master, slave = os.openpty()
                os.write(master, answer.encode())
            result = subprocess.run(
                ["/bin/bash", "--noprofile", "--norc", "-c",
                 'source "$SETUP_SCRIPT"\n' + code],
                env=self.env, cwd=self.base,
                stdin=slave if slave is not None else subprocess.DEVNULL,
                text=True, capture_output=True, timeout=30,
            )
        finally:
            if master is not None:
                os.close(master)
                os.close(slave)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_dry_run_has_no_writes_or_external_actions(self):
        result = self.shell("""
download() { exit 91; }
setup_homebrew() { exit 92; }
sudo() { exit 93; }
sudo_touch_id_status() { exit 94; }
main --dry-run
""")
        self.assertIn("brew bundle install --no-upgrade", result.stdout)
        self.assertIn("检查 sudo 的 Touch ID 配置", result.stdout)
        skipped = self.shell("main --dry-run --no-sudo-touch-id")
        self.assertNotIn("检查 sudo 的 Touch ID 配置", skipped.stdout)
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertEqual(list(self.base.iterdir()), [self.home])

    def test_review_displays_the_complete_manifest_only(self):
        result = self.shell("main --review-packages")
        self.assertEqual(result.stdout, (ROOT / "Brewfile").read_text())
        self.assertEqual(list(self.home.iterdir()), [])

    def test_unknown_option_is_rejected(self):
        self.shell("main --unknown", success=False)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_optional_dry_run_has_no_external_actions(self):
        result = self.shell("""
preflight() { exit 91; }
setup_optional() { exit 92; }
setup_sudo_touch_id() { exit 93; }
main --optional-only --dry-run
""")
        self.assertIn((ROOT / "Brewfile.optional").read_text(), result.stdout)
        self.assertNotIn('brew "bash"', result.stdout)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_optional_selection_cannot_be_implied_by_yes(self):
        result = self.shell("""
preflight() { :; }
find_brew() { exit 91; }
main --optional-only --yes
""")
        self.assertIn("非交互运行：跳过可选软件组", result.stdout)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_optional_default_and_decline_make_no_changes(self):
        for answer in ("\n", "n\n"):
            with self.subTest(answer=answer):
                result = self.shell("""
preflight() { :; }
find_brew() { exit 91; }
main --optional-only --yes
""", answer=answer)
                self.assertIn("已跳过可选软件组", result.stdout)
                self.assertEqual(list(self.home.iterdir()), [])

    def test_skip_optional_never_prompts_or_installs(self):
        self.shell("""
SKIP_OPTIONAL=1
confirm_optional() { exit 91; }
setup_optional
""")
        self.shell("main --optional-only --skip-optional", success=False)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_unreviewed_noninteractive_install_is_rejected(self):
        result = self.shell("confirm_packages", success=False)
        self.assertIn("--yes", result.stderr)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_rosetta_is_rejected(self):
        result = self.shell("""
uname() { printf 'Darwin\n'; }
sysctl() { printf '1\n'; }
preflight
""", success=False)
        self.assertIn("原生 Apple Silicon", result.stderr)

    def test_intel_is_rejected(self):
        result = self.shell("""
uname() { if [[ $1 == -s ]]; then echo Darwin; else echo x86_64; fi; }
sysctl() { return 1; }
preflight
""", success=False)
        self.assertIn("只支持 Apple Silicon", result.stderr)

    def prepare_fake_pam(self):
        pam_dir = self.base / "pam.d"
        pam_dir.mkdir()
        (pam_dir / "sudo").write_text(
            "# sudo: auth account password session\n"
            "auth\tinclude\tsudo_local # local configuration\n"
            "auth sufficient pam_smartcard.so\n"
            "auth required pam_opendirectory.so\n"
            "account required pam_permit.so\n"
        )
        self.env["FAKE_PAM_DIR"] = str(pam_dir)
        return pam_dir

    def test_sudo_touch_id_creates_local_policy_and_is_idempotent(self):
        pam_dir = self.prepare_fake_pam()
        sudo_rules = (pam_dir / "sudo").read_bytes()
        target = pam_dir / "sudo_local"
        self.shell('install_sudo_touch_id "$FAKE_PAM_DIR"')
        modified = target.stat().st_mtime_ns
        self.assertEqual(target.stat().st_mode & 0o777, 0o644)
        self.assertIn("auth       sufficient     pam_tid.so\n", target.read_text())
        self.shell('install_sudo_touch_id "$FAKE_PAM_DIR"')
        self.assertEqual(target.stat().st_mtime_ns, modified)
        self.assertEqual(set(pam_dir.iterdir()), {target, pam_dir / "sudo"})
        self.assertEqual((pam_dir / "sudo").read_bytes(), sudo_rules)

    def test_sudo_touch_id_keeps_existing_rule_order_and_backs_up_local_policy(self):
        pam_dir = self.prepare_fake_pam()
        target = pam_dir / "sudo_local"
        original = "  # auth sufficient pam_tid.so\nauth optional pam_reattach.so"
        target.write_text(original)
        target.chmod(0o640)
        self.shell('install_sudo_touch_id "$FAKE_PAM_DIR"')
        self.assertEqual(target.read_text(), original + "\nauth       sufficient     pam_tid.so\n")
        self.assertEqual(target.stat().st_mode & 0o777, 0o640)
        backup, = pam_dir.glob(".sudo_local.backup.*/sudo_local")
        self.assertEqual(backup.read_text(), original)
        self.assertEqual(backup.parent.stat().st_mode & 0o777, 0o700)

    def test_sudo_touch_id_checks_effective_rules_and_custom_stacks(self):
        pam_dir = self.prepare_fake_pam()
        policy, target = pam_dir / "sudo", pam_dir / "sudo_local"
        stock_rules = policy.read_text()
        active_rule = " auth\t sufficient /usr/lib/pam/pam_tid.so.2 # existing\n"
        for rules, local_rules, expected in (
            (stock_rules, active_rule, "configured"),
            (active_rule + "auth required pam_opendirectory.so\n", "", "configured"),
            ("auth required pam_opendirectory.so\n", active_rule, "unsupported"),
            (stock_rules + "auth requisite /opt/vendor/pam_mfa.so\n", "", "custom"),
            (stock_rules, "# auth sufficient pam_tid.so\n", "missing"),
        ):
            with self.subTest(expected=expected):
                policy.write_text(rules)
                target.write_text(local_rules)
                result = self.shell('sudo_touch_id_status "$FAKE_PAM_DIR"')
                self.assertEqual(result.stdout.strip(), expected)

    def test_sudo_touch_id_failed_write_leaves_policy_intact(self):
        pam_dir = self.prepare_fake_pam()
        target = pam_dir / "sudo_local"
        target.write_text("# existing\n")
        target.chmod(0o664)
        self.shell('install_sudo_touch_id "$FAKE_PAM_DIR"', success=False)
        self.assertEqual(target.read_text(), "# existing\n")
        self.assertEqual(set(pam_dir.iterdir()), {target, pam_dir / "sudo"})

    def test_sudo_touch_id_does_not_probe_biometrics_without_terminal(self):
        result = self.shell('''
sudo_touch_id_status() { printf 'missing\\n'; }
touch_id_available() { exit 91; }
setup_sudo_touch_id
''')
        self.assertIn("非本机交互会话", result.stdout)

    def test_sudo_watch_id_dry_run_is_read_only(self):
        result = self.shell('/bin/bash "$ROOT_DIR/tools/sudo-watch-id.sh" --dry-run')
        self.assertIn("pam_watchid.so.2", result.stdout)
        self.assertIn("密码回退", result.stdout)
        self.assertEqual(list(self.base.iterdir()), [self.home])

    def test_sudo_watch_id_keeps_password_fallback_and_existing_local_rules(self):
        pam_dir = self.prepare_fake_pam()
        target = pam_dir / "sudo_local"
        original = "auth sufficient pam_tid.so\n# existing settings\n"
        target.write_text(original)
        stock = (pam_dir / "sudo").read_bytes()
        module = "/usr/local/lib/pam/macos-setup/pam_watchid.so.2"
        install = f'''install_sudo_pam_rule "$FAKE_PAM_DIR" "{module}" 'pam_watchid\\.so(\\.[0-9]+)?' '''
        self.shell(install)
        self.shell(install)
        self.assertEqual(target.read_text(), original + f"\nauth       sufficient     {module}\n")
        self.assertEqual((pam_dir / "sudo").read_bytes(), stock)
        backup, = pam_dir.glob(".sudo_local.backup.*/sudo_local")
        self.assertEqual(backup.read_text(), original)

    def test_backup_keeps_original_and_rerun_is_unchanged(self):
        target = self.home / ".bashrc"
        target.write_text("original settings\n")
        self.shell('install_file "$ROOT_DIR/config/bash/bashrc" "$HOME/.bashrc"')
        backups = list(self.home.glob(".local/state/macos-setup/backups/*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / ".bashrc").read_text(), "original settings\n")
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o700)
        modified = target.stat().st_mtime_ns
        self.shell('install_file "$ROOT_DIR/config/bash/bashrc" "$HOME/.bashrc"')
        self.assertEqual(target.stat().st_mtime_ns, modified)
        self.assertEqual(list(self.home.glob(".local/state/macos-setup/backups/*")), backups)

    def test_replacing_symlink_preserves_link_and_its_source(self):
        original = self.base / "original-bashrc"
        original.write_text("private settings\n")
        target = self.home / ".bashrc"
        target.symlink_to(original)
        self.shell('install_file "$ROOT_DIR/config/bash/bashrc" "$HOME/.bashrc"')
        self.assertFalse(target.is_symlink())
        self.assertEqual(original.read_text(), "private settings\n")
        backup = next(self.home.glob(".local/state/macos-setup/backups/*/.bashrc"))
        self.assertTrue(backup.is_symlink())
        self.assertEqual(backup.readlink(), original)

    def test_directory_target_is_rejected_without_changes(self):
        (self.home / ".bashrc").mkdir()
        self.shell('install_file "$ROOT_DIR/config/bash/bashrc" "$HOME/.bashrc"', success=False)
        self.assertTrue((self.home / ".bashrc").is_dir())
        self.assertFalse((self.home / ".local").exists())

    def test_configuration_preserves_private_and_active_karabiner_files(self):
        private = self.home / ".bashrc.local"
        private.write_text("private override\n")
        karabiner = self.home / ".config/karabiner"
        karabiner.mkdir(parents=True)
        active = karabiner / "karabiner.json"
        active.write_text('{"profiles": []}\n')
        self.shell("""
WORK_DIR=$(mktemp -d "$HOME/work.XXXXXX")
: > "$WORK_DIR/homebrew-paths"
BASH_BIN=/opt/homebrew/bin/bash
install_configs
rm -rf "$WORK_DIR"
""")
        self.assertEqual(private.read_text(), "private override\n")
        self.assertEqual(active.read_text(), '{"profiles": []}\n')
        rules = list((karabiner / "assets/complex_modifications").glob("*.json"))
        self.assertEqual(len(rules), 2)
        for rule in rules:
            self.assertTrue(json.loads(rule.read_text())["rules"])
        profile = self.home / "Library/Application Support/iTerm2/DynamicProfiles/macos-setup.plist"
        data = plistlib.loads(profile.read_bytes())["Profiles"][0]
        self.assertEqual(data["Command"], "/opt/homebrew/bin/bash -l")
        self.assertIn("Ansi 15 Color", data)
        self.assertEqual((self.home / ".blerc").read_bytes(), (ROOT / "config/bash/blerc").read_bytes())

    def test_noninteractive_bashrc_is_quiet(self):
        result = self.shell('source "$ROOT_DIR/config/bash/bashrc"\nprintf ready')
        self.assertEqual(result.stdout, "ready")
        self.assertEqual(result.stderr, "")

    def prepare_shell_paths(self):
        prefix = self.base / "brew prefix [test]"
        config = self.home / ".config/macos-setup"
        config.mkdir(parents=True)
        shutil.copyfile(ROOT / "config/shell/homebrew.sh", config / "homebrew.sh")
        paths = [prefix / "opt/ffmpeg-full/bin", prefix / "opt/other@2/bin",
                 prefix / "opt/other@2/sbin", prefix / "bin", prefix / "sbin"]
        for directory in paths:
            directory.mkdir(parents=True)
        for directory, name in ((paths[0], "ffmpeg"), (paths[1], "other-tool"),
                                (paths[2], "other-admin")):
            executable = directory / name
            executable.write_text("#!/bin/sh\nprintf '%s' " + name)
            executable.chmod(0o755)
        (config / "homebrew-paths").write_text(
            "\n".join(map(str, paths[:3] + paths[:1] + [prefix / "missing/bin"])) + "\n"
        )
        self.env.update(HOMEBREW_PREFIX=str(prefix), PATH="/usr/bin:/bin:/usr/sbin:/sbin")
        return paths

    def test_shared_path_order_and_deduplication_in_bash_and_zsh(self):
        paths = self.prepare_shell_paths()
        original = ":/usr/bin:" + str(paths[0]) + ":/bin:" + str(paths[0]) + ":"
        self.env["PATH"] = original
        for shell, options in (("/bin/bash", ["--noprofile", "--norc"]), ("/bin/zsh", ["-f"])):
            with self.subTest(shell=shell):
                result = subprocess.run(
                    [shell, *options, "-c", '''
source "$HOME/.config/macos-setup/homebrew.sh"
source "$HOME/.config/macos-setup/homebrew.sh"
command -v ffmpeg; command -v other-tool; command -v other-admin
printf '%s\\n' "$PATH"
'''], env=self.env, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                self.assertEqual(lines[:3], [str(paths[0] / "ffmpeg"), str(paths[1] / "other-tool"),
                                             str(paths[2] / "other-admin")])
                self.assertEqual(lines[3].split(":"), list(map(str, paths)) + ["", "/usr/bin", "/bin", ""])

    def test_startup_files_load_shared_paths_and_preserve_zsh_settings(self):
        paths = self.prepare_shell_paths()
        for name in (".zprofile", ".zshrc"):
            (self.home / name).write_text("# existing settings\nexport KEPT_ZSH_SETTING=yes\n")
        self.shell('''
WORK_DIR=$(mktemp -d "$HOME/work.XXXXXX")
install_shell_path_hook "$HOME/.zprofile"
install_shell_path_hook "$HOME/.zshrc"
install_shell_path_hook "$HOME/.zprofile"
install_shell_path_hook "$HOME/.zshrc"
rm -rf "$WORK_DIR"
''')
        for name in ("bash_profile", "bashrc"):
            shutil.copyfile(ROOT / "config/bash" / name, self.home / ("." + name))
        for name in (".zprofile", ".zshrc"):
            content = (self.home / name).read_text()
            self.assertTrue(content.startswith("# existing settings\n"))
            self.assertEqual(content.count("|| source"), 1)
        backups = list(self.home.glob(".local/state/macos-setup/backups/*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / ".zshrc").read_text(),
                         "# existing settings\nexport KEPT_ZSH_SETTING=yes\n")
        for shell in ("/bin/bash", "/bin/zsh"):
            for mode in ("-ic", "-lic", "-lc"):
                with self.subTest(shell=shell, mode=mode):
                    result = subprocess.run(
                        [shell, mode, 'command -v ffmpeg; ffmpeg; printf "\\n%s\\n" "$PATH"'],
                        env=self.env, cwd=self.base, stdin=subprocess.DEVNULL,
                        text=True, capture_output=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    lines = result.stdout.splitlines()
                    self.assertEqual(lines[:2], [str(paths[0] / "ffmpeg"), "ffmpeg"])
                    for directory in paths:
                        self.assertEqual(lines[2].split(":").count(str(directory)), 1)

    def test_path_inventory_uses_only_declared_installed_keg_only_formulae(self):
        prefix = self.base / "brew prefix"
        formulae = []
        for name, keg_only, installed, directories in (
                ("ffmpeg-full", True, True, ["bin"]),
                ("other@2", True, True, ["bin", "sbin"]),
                ("normal", False, True, ["bin"]),
                ("dependency", True, True, ["bin"]),
                ("uninstalled", True, False, ["bin"]),
                ("library", True, True, ["lib"]),
                ("tapped", True, True, ["sbin"])):
            for directory in directories:
                (prefix / "opt" / name / directory).mkdir(parents=True)
            formulae.append(dict(name=name, full_name="vendor/tools/tapped" if name == "tapped" else name,
                                 tap="vendor/tools" if name == "tapped" else "homebrew/core",
                                 keg_only=keg_only, installed=[{}] if installed else [],
                                 aliases=["other-alias"] if name == "other@2" else [], oldnames=[]))
        (self.base / "formulae.json").write_text(json.dumps({"formulae": formulae}))
        (self.base / "formulae.txt").write_text(
            "ffmpeg-full\nother-alias\nhomebrew/core/other@2\nnormal\nuninstalled\nlibrary\n"
            "vendor/tools/tapped\nmissing\nwrong/tap/ffmpeg-full\n"
        )
        # Mock only brew's runtime dispatch; exercise the real JSON selector.
        self.env["PATH_TEST_PREFIX"] = str(prefix)
        self.shell('''
WORK_DIR=$(mktemp -d "$HOME/work.XXXXXX")
BREW_PREFIX=$PATH_TEST_PREFIX
BREW_BIN=mock_brew
mock_brew() {
    case $1 in
        bundle) cat "$HOME/../formulae.txt" ;;
        info) cat "$HOME/../formulae.json" ;;
        ruby) [[ $HOMEBREW_DEVELOPER == 1 ]]; shift; /usr/bin/ruby "$@" ;;
        *) return 96 ;;
    esac
}
generate_homebrew_paths
cp "$WORK_DIR/homebrew-paths" "$HOME/generated-paths"
rm -rf "$WORK_DIR"
''')
        self.assertEqual((self.home / "generated-paths").read_text().splitlines(),
                         [str(prefix / "opt" / name / directory) for name, directory in
                          (("ffmpeg-full", "bin"), ("other@2", "bin"), ("other@2", "sbin"), ("tapped", "sbin"))])

    def test_bad_checksum_stops_before_configuration_writes(self):
        result = self.shell("""
WORK_DIR=$(mktemp -d "$HOME/work.XXXXXX")
BASH_BIN=/bin/bash
download() { printf corrupted > "$2"; }
install_blesh
""", success=False)
        self.assertIn("FAILED", result.stdout + result.stderr)
        self.assertFalse((self.home / ".local/share/blesh").exists())
        self.assertFalse((self.home / ".bashrc").exists())

    def test_shell_registration_and_change_are_idempotent(self):
        self.env.update(FAKE_SHELLS=str(self.base / "shells"), FAKE_LOGIN=str(self.base / "login"))
        (self.base / "shells").write_text("/bin/zsh\n")
        (self.base / "login").write_text("UserShell: /bin/zsh\n")
        self.shell("""
BASH_BIN=/opt/homebrew/bin/bash
grep() { command grep -Fxq "$BASH_BIN" "$FAKE_SHELLS"; }
sudo() { [[ $* == 'tee -a /etc/shells' ]]; cat >> "$FAKE_SHELLS"; }
dscl() { cat "$FAKE_LOGIN"; }
chsh() { [[ $1 == -s ]]; printf 'UserShell: %s\n' "$2" > "$FAKE_LOGIN"; }
setup_login_shell
setup_login_shell
""")
        self.assertEqual((self.base / "shells").read_text().splitlines(), ["/bin/zsh", "/opt/homebrew/bin/bash"])
        self.assertEqual((self.base / "login").read_text(), "UserShell: /opt/homebrew/bin/bash\n")

    def prepare_fake_install(self):
        modern_bash = next((path for path in ("/opt/homebrew/bin/bash", shutil.which("bash"))
                            if path and subprocess.run([path, "-c", "(( BASH_VERSINFO[0] >= 4 ))"],
                                                       capture_output=True).returncode == 0), None)
        if not modern_bash:
            self.skipTest("Mocked full installation requires Bash >= 4")
        prefix = self.base / "brew"
        binary = prefix / "bin"
        binary.mkdir(parents=True)
        (binary / "bash").symlink_to(modern_bash)
        completion = prefix / "etc/profile.d/bash_completion.sh"
        completion.parent.mkdir(parents=True)
        completion.write_text(":\n")
        scripts = {
            "brew": """printf '%s\n' "$*" >> "$CALL_LOG"
case $1 in
  shellenv) printf 'export HOMEBREW_PREFIX=%q\nexport PATH=%q:$PATH\n' "$FAKE_PREFIX" "$FAKE_PREFIX/bin" ;;
  --prefix) printf '%s\n' "$FAKE_PREFIX" ;;
  bundle) if [[ ${2-} == list ]]; then printf 'ffmpeg-full\\n';
          else [[ ${FAIL_BUNDLE:-0} != 1 ]] || exit 37; fi ;;
  info) printf '{"formulae":[{"name":"ffmpeg-full","full_name":"ffmpeg-full","tap":"homebrew/core","keg_only":true,"installed":[{}]}]}\\n' ;;
  ruby) shift; exec /usr/bin/ruby "$@" ;;
  tap|trust|help) : ;;
  *) exit 96 ;;
esac
""",
            "vim": """printf 'vim %s\n' "$*" >> "$CALL_LOG"
[[ ${FAIL_VIM:-0} != 1 ]] || exit 38
mkdir -p "$HOME/.vim/plugged/vim-colors-solarized/colors" "$HOME/.vim/plugged/vim-autoformat/plugin"
touch "$HOME/.vim/plugged/vim-colors-solarized/colors/solarized.vim" "$HOME/.vim/plugged/vim-autoformat/plugin/autoformat.vim"
""",
        }
        for name in ("gls", "gdircolors", "gawk", "zoxide"):
            scripts[name] = "exit 0\n"
        for name, content in scripts.items():
            executable = binary / name
            executable.write_text("#!/bin/bash\nset -e\n" + content)
            executable.chmod(0o755)
        (prefix / "opt/ffmpeg-full/bin").mkdir(parents=True)
        ble_script = b'''#!/bin/bash
case ${1-} in
  --version) echo 'ble.sh (Bash Line Editor), version 0.4.0-nightly+d81fd54' ;;
  --install) mkdir -p "$2/blesh"; cp "$0" "$2/blesh/ble.sh" ;;
esac
'''
        archive = self.base / "fixture.tar.xz"
        with tarfile.open(archive, "w:xz") as output:
            member = tarfile.TarInfo("ble-nightly/ble.sh")
            member.size = len(ble_script)
            output.addfile(member, io.BytesIO(ble_script))
        plug = self.base / "plug.vim"
        plug.write_text('" test fixture\n')
        self.env.update(
            FAKE_PREFIX=str(prefix), CALL_LOG=str(self.base / "calls"),
            BLE_FIXTURE=str(archive), PLUG_FIXTURE=str(plug),
            BLE_FIXTURE_SHA=hashlib.sha256(archive.read_bytes()).hexdigest(),
            PLUG_FIXTURE_SHA=hashlib.sha256(plug.read_bytes()).hexdigest(),
        )
        return """
preflight() { :; }
sudo_touch_id_status() { printf 'configured\\n'; }
find_brew() { BREW_BIN="$FAKE_PREFIX/bin/brew"; }
download() {
    if [[ $1 == "$BLE_URL" ]]; then cp "$BLE_FIXTURE" "$2";
    elif [[ $1 == "$PLUG_URL" ]]; then cp "$PLUG_FIXTURE" "$2";
    else exit 97; fi
}
BLE_SHA256=$BLE_FIXTURE_SHA
PLUG_SHA256=$PLUG_FIXTURE_SHA
main --yes --no-change-shell
"""

    def test_full_mocked_install_and_rerun(self):
        script = self.prepare_fake_install()
        (self.home / ".bashrc").write_text("original\n")
        self.assertIn("已存在 sudo Touch ID 规则", self.shell(script).stdout)
        modified = (self.home / ".bashrc").stat().st_mtime_ns
        self.shell(script)
        self.assertEqual((self.home / ".bashrc").stat().st_mtime_ns, modified)
        self.assertEqual(len(list(self.home.glob(".local/state/macos-setup/backups/*"))), 1)
        self.assertFalse(list(self.base.glob("macos-setup.*")))
        calls = (self.base / "calls").read_text()
        self.assertIn("bundle install --no-upgrade --file", calls)
        self.assertIn("PlugInstall --sync", calls)
        self.assertTrue((self.home / ".local/share/blesh/ble.sh").exists())
        self.assertEqual((self.home / ".config/macos-setup/homebrew-paths").read_text(),
                         str(self.base / "brew/opt/ffmpeg-full/bin") + "\n")
        self.assertFalse((self.home / ".config/mpv").exists())
        self.assertFalse((self.home / MACSHOT_PREFERENCES).exists())

    def optional_install_script(self):
        script = self.prepare_fake_install().replace(
            "main --yes --no-change-shell", "main --optional-only"
        )
        return 'pgrep() { return 1; }\n' + script

    def test_optional_group_installs_both_and_preserves_other_configs(self):
        script = self.optional_install_script()
        mpv = self.home / ".config/mpv"
        (mpv / "scripts").mkdir(parents=True)
        (mpv / "input.conf").write_text("old bindings\n")
        private = mpv / "scripts/private.lua"
        private.write_text("-- user script\n")
        self.shell(script, answer="y\n")
        for source in (ROOT / "config/mpv").rglob("*"):
            if source.is_file():
                self.assertEqual((mpv / source.relative_to(ROOT / "config/mpv")).read_bytes(),
                                 source.read_bytes())
        self.assertEqual(private.read_text(), "-- user script\n")
        macshot = self.home / MACSHOT_PREFERENCES
        settings = json.loads((ROOT / "config/macshot/settings.json").read_text())["settings"]
        expected = {
            key: base64.b64decode(value["__macshotData__"], validate=True)
            if isinstance(value, dict) and "__macshotData__" in value else value
            for key, value in settings.items()
        }
        installed = plistlib.loads(macshot.read_bytes())
        self.assertEqual(installed, expected)
        # Keep Chrome's Cmd+Shift+T free by binding MacShot OCR to Ctrl+Cmd+T.
        self.assertEqual(installed["hotkeyOCRKeyCode"], 0x11)  # kVK_ANSI_T
        self.assertEqual(installed["hotkeyOCRModifiers"], (1 << 12) | (1 << 8))
        self.assertFalse(installed.get("hotkeyDisabled_6", False))
        self.assertNotIn("screenRecordingGrantedBefore", expected)
        self.assertFalse((self.home / "Library/Containers" / MACSHOT_DOMAIN).exists())
        backups = list(self.home.glob(".local/state/macos-setup/backups/*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / ".config/mpv/input.conf").read_text(), "old bindings\n")
        macshot.write_bytes(plistlib.dumps({"imageFormat": "png"}))
        modified = macshot.stat().st_mtime_ns
        self.shell(script, answer="yes\n")
        self.assertEqual(macshot.stat().st_mtime_ns, modified)
        self.assertEqual(plistlib.loads(macshot.read_bytes()), {"imageFormat": "png"})
        self.assertEqual(list(self.home.glob(".local/state/macos-setup/backups/*")), backups)
        calls = (self.base / "calls").read_text()
        self.assertIn("tap capric98/mpv-app", calls)
        self.assertIn("trust --cask capric98/mpv-app/mpv-app", calls.splitlines())
        self.assertIn("bundle install --no-upgrade --file " + str(ROOT / "Brewfile.optional"), calls)
        self.assertFalse((self.home / ".bashrc").exists())

    def test_optional_package_failure_does_not_import_configs(self):
        script = self.optional_install_script()
        self.env["FAIL_BUNDLE"] = "1"
        self.shell(script, answer="y\n", success=False)
        self.assertFalse((self.home / ".config").exists())
        self.assertFalse((self.home / MACSHOT_PREFERENCES).exists())

    def test_optional_running_app_stops_before_install(self):
        self.shell("""
preflight() { :; }
pgrep() { return 0; }
find_brew() { exit 91; }
main --optional-only
""", answer="y\n", success=False)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_optional_skip_packages_only_imports_for_installed_apps(self):
        self.shell("""
preflight() { :; }
pgrep() { return 1; }
mpv_installed() { return 0; }
macshot_installed() { return 1; }
find_brew() { exit 91; }
main --optional-only --skip-packages
""", answer="y\n")
        self.assertTrue((self.home / ".config/mpv/scripts/modernz.lua").exists())
        self.assertFalse((self.home / MACSHOT_PREFERENCES).exists())

    def test_optional_macshot_preserves_existing_container(self):
        container = self.home / "Library/Containers" / MACSHOT_DOMAIN
        container.mkdir(parents=True)
        result = self.shell("""
preflight() { :; }
pgrep() { return 1; }
mpv_installed() { return 1; }
macshot_installed() { return 0; }
main --optional-only --skip-packages
""", answer="y\n")
        self.assertIn("已有 MacShot 容器或偏好文件", result.stdout)
        self.assertEqual(list(container.iterdir()), [])
        self.assertFalse((self.home / MACSHOT_PREFERENCES).exists())

    def test_package_failure_stops_before_config_is_replaced(self):
        script = self.prepare_fake_install()
        self.env["FAIL_BUNDLE"] = "1"
        original = self.home / ".bashrc"
        original.write_text("original\n")
        self.shell(script, success=False)
        self.assertEqual(original.read_text(), "original\n")
        self.assertFalse((self.home / ".vimrc").exists())

    def test_vim_failure_does_not_report_success(self):
        script = self.prepare_fake_install()
        self.env["FAIL_VIM"] = "1"
        result = self.shell(script, success=False)
        self.assertNotIn("配置完成。", result.stdout)
        self.assertIn("失败", result.stderr)
        self.assertIn("38", result.stderr)
        logs = list(self.home.glob(".local/state/macos-setup/logs/vim-*.log"))
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0].stat().st_mode & 0o777, 0o600)
        self.assertIn(str(logs[0]), result.stderr)

    def test_existing_vim_plugin_loads_on_repeated_install(self):
        if not shutil.which("vim"):
            self.skipTest("Requires Vim")
        autoload = self.home / ".vim/autoload"
        autoload.mkdir(parents=True)
        # The manager fixture adds a plugin that uses Vim line continuations,
        # as vim-autoformat does. Ex mode with 'compatible' breaks this syntax.
        manager = autoload / "plug.vim"
        manager.write_text('''function! plug#begin(directory)
execute 'set runtimepath^=' . fnameescape(expand(a:directory) . '/vim-autoformat')
command! -nargs=+ Plug echo ''
command! -nargs=* PlugInstall echo 'Already installed'
endfunction
function! plug#end()
endfunction
''')
        plugin = self.home / ".vim/plugged/vim-autoformat/plugin/autoformat.vim"
        plugin.parent.mkdir(parents=True)
        plugin.write_text("let g:test_formatters = [\n    \\ 'formatter'\n    \\ ]\n")
        color = self.home / ".vim/plugged/vim-colors-solarized/colors/solarized.vim"
        color.parent.mkdir(parents=True)
        color.write_text('" installed fixture\n')
        shutil.copyfile(ROOT / "config/vim/vimrc", self.home / ".vimrc")
        self.env["MANAGER_SHA"] = hashlib.sha256(manager.read_bytes()).hexdigest()
        self.shell('''
WORK_DIR=$(mktemp -d "$HOME/work.XXXXXX")
PLUG_SHA256=$MANAGER_SHA
install_vim_plugins
install_vim_plugins
''')


if __name__ == "__main__":
    unittest.main()
