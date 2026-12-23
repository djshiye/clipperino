#!/usr/bin/env python3
"""How the signer in this folder keeps itself up to date, run against stand-ins for gh, gpg,
rpm and the desktop: no network, no key, nothing outside a temporary folder.

    python3 -I packaging/sign-update-test.py

The signer takes a new copy of itself only from the commit of a release it has checked (tag on
main, every file in SHA256SUMS matches and has build provenance for that commit, the RPM is of
the tag's version), only when that release is newer than the one its own copy came with, and
only when the new copy shows that it starts and can do the same update itself. Each test below
takes one of these away, or gets one wrong, and looks at what reaches the PC.

The same file is in each of Dino's module repositories and reads the names it needs from the
signer next to it. Standard library only. Exit status 0 when every check passes.
"""
import fcntl
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SIGN = next(Path(__file__).resolve().parent.glob("*-sign"))
TEXT = SIGN.read_text()
TOOL = SIGN.name
REPO = re.search(r"(?m)^REPO=(\S+)$", TEXT).group(1)
CONF = re.search(r'(?m)^CONF="\$\{XDG_CONFIG_HOME:-\$HOME/\.config\}/(\S+)"$', TEXT).group(1)
NAME = re.search(r'notify "(.+?): the signer updated itself"', TEXT).group(1)
BUNDLE = re.search(r'grep -qx (\S+-repo\.tar\.gz) <<<"\$assets"', TEXT).group(1)
NEEDS = re.search(r'(?m)^AUTO_NEEDS="(.+)"$', TEXT).group(1).split()
PKG = TOOL[:-len("-sign")]
FILES = (f"{PKG}.noarch.rpm", f"{PKG}.deb", f"{PKG}.pkg.tar.xz")
FPR = "D49A308168257FDBF9D5AE14BD1AC1C6F56A7252"
SHA = "a" * 40

# What every system has, whatever else is installed: the shell and its base tools.
BASE_TOOLS = ("bash sh cat chmod cp cut date dirname basename head install ln ls mkdir mktemp mv readlink rm sleep "
              "sort stat tail touch tr uniq wc env grep sed awk id true false").split()

FAKES = {
    "gh": r'''
import os, shutil, sys
F = os.environ["FAKE"]; a = sys.argv[1:]
open(f"{F}/gh.log", "a").write(" ".join(a) + "\n")
def rd(name, default=""):
    p = f"{F}/{name}"
    return open(p).read() if os.path.exists(p) else default
def opt(name):
    return a[a.index(name) + 1] if name in a else None
rel = f"{F}/releases"
if rd("gh-hangs") and rd("gh-hangs") in " ".join(a):
    import time
    time.sleep(600)
if a[:2] == ["auth", "status"]: sys.exit(0)
if a[:2] == ["attestation", "verify"]:
    if "--help" in a: sys.exit(0)
    ref, ident = opt("--source-ref"), opt("--cert-identity")
    ok = (os.path.basename(a[2]) in rd("attested").split() and opt("--repo") == "@REPO@"
          and opt("--source-digest") == rd("tagsha").strip()
          and ident == f"https://github.com/@REPO@/.github/workflows/release.yml@{ref}"
          and ref == rd("attest_ref", ref) and "--deny-self-hosted-runners" in a)
    sys.exit(0 if ok else 1)
if a[0] == "api":
    path = [x for x in a[1:] if x.startswith("repos/")][0]
    if "/contents/packaging/@TOOL@" in path:
        # The signer as it is in one commit: tests put it in signer-at-<commit>.
        src = "signer-at-" + path.split("?ref=")[1]
        if not os.path.exists(f"{F}/{src}"): sys.exit(1)
        sys.stdout.write(rd(src)); sys.exit(0)
    if "/git/ref/tags/" in path: print("commit " + rd("tagsha").strip()); sys.exit(0)
    if "/compare/main..." in path:
        assert path.endswith("..." + rd("tagsha").strip()), path
        print(rd("compare", "behind").strip()); sys.exit(0)
    # The repository itself: what the signer asks to tell "GitHub does not answer" from "no provenance".
    if path == "repos/@REPO@": sys.exit(1 if os.path.exists(f"{F}/github-down") else 0)
    sys.exit(1)
if a[:2] == ["release", "list"]:
    tags = sorted(os.listdir(rel), key=lambda t: [int(x) for x in t[1:].split(".")], reverse=True)
    rows = [f"{t} {'true' if t in rd('drafts').split() else 'false'}" for t in tags]
    print("\n".join(rows[:int(opt("--limit"))])); sys.exit(0)
if a[:2] == ["release", "view"]:
    print("\n".join(sorted(os.listdir(f"{rel}/{a[2]}")))); sys.exit(0)
if a[:2] == ["release", "download"]:
    src = f"{rel}/{a[2]}/{opt('-p')}"
    if not os.path.exists(src): sys.exit(1)
    shutil.copy(src, opt("-D")); sys.exit(0)
if a[:2] == ["run", "list"]: print("completed"); sys.exit(0)
sys.exit(f"stand-in gh: unexpected {a}")
''',
    "gpg": r'''
import sys
if "--list-secret-keys" in sys.argv:
    print("sec:u:4096:1:BD1AC1C6F56A7252:1::::::scESC:\nfpr:::::::::@FPR@:")
''',
    "rpm": r'''
import sys
a = sys.argv[1:]
if "--qf" in a and "%{version}" in a[a.index("--qf") + 1]:
    sys.stdout.write(open([x for x in a if x.endswith(".rpm")][0]).read().split()[1])
''',
    "curl": r'''
import os, sys
p = os.environ["FAKE"] + "/site_version"
if not os.path.exists(p): sys.exit(22)
sys.stdout.write(open(p).read())
''',
    "notify-send": r'''
import os, sys
open(os.environ["FAKE"] + "/notify.log", "a").write(sys.argv[-2] + " | " + sys.argv[-1] + "\n")
''',
}

# What the signers on PCs from 2026-12-21 to 23 do before each timer run, word for word.
BEFORE = r"""#!/bin/bash
set -euo pipefail
REPO=@REPO@
notify() { notify-send -a "@NAME@" "$1" "${2:-}"; }
SELF_PATH=packaging/@TOOL@
self_update() {
    [ -z "${SIGN_SELF_UPDATED:-}" ] || return 0
    local self new
    self="$(readlink -f "$0")"
    [ -w "$self" ] && [ -w "$(dirname "$self")" ] || return 0
    new="$(mktemp "$self.new.XXXXXX")" || return 0
    if ! @FETCH@ > "$new" 2>/dev/null \
       || cmp -s "$new" "$self" \
       || [ "$(head -n1 "$new")" != '#!/bin/bash' ] \
       || ! grep -q "^REPO=$REPO\b" "$new" \
       || ! grep -q '^cmd_auto()' "$new" \
       || ! bash -n "$new" 2>/dev/null; then
        rm -f "$new"
        return 0
    fi
    chmod 755 "$new" && mv -f "$new" "$self" || { rm -f "$new"; return 0; }
    notify "@NAME@: the signer updated itself" "It now runs the newest version from main."
    SIGN_SELF_UPDATED=1 exec "$self" auto
}
self_update
echo "the old signer went on" >> "$FAKE/old-ran"
"""


FETCH = ("gh api -H 'Accept: application/vnd.github.raw' "
         '"repos/$REPO/contents/$SELF_PATH?ref=main"')


def named(text):
    return (text.replace("@REPO@", REPO).replace("@TOOL@", TOOL).replace("@NAME@", NAME).replace("@FPR@", FPR)
            .replace("@FETCH@", FETCH))


def read(p: Path) -> str:
    return p.read_text() if p.exists() else ""


class SelfUpdate(unittest.TestCase):
    AFTER_UPDATE = '    self_update "$tag" "$assets" || settled=$?\n'

    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        fake, bin_, conf, own = tmp / "fake", tmp / "bin", tmp / "config", tmp / "own"
        for d in (fake / "releases", bin_, conf / CONF, own):
            d.mkdir(parents=True)
        (conf / CONF / "key-fingerprint").write_text(FPR + "\n")
        for name, body in FAKES.items():
            (bin_ / name).write_text(f"#!{sys.executable}\n{named(body)}")
        # The other tools a timer run asks for: the real one if this machine has it, else an empty stand-in.
        for name in NEEDS:
            if name not in FAKES and not shutil.which(name):
                (bin_ / name).write_text("#!/bin/sh\nexit 0\n")
        for p in bin_.iterdir():
            p.chmod(0o755)
        (fake / "tagsha").write_text(SHA + "\n")
        (fake / "attested").write_text(" ".join(FILES))
        self.env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", FAKE=str(fake),
                        XDG_CONFIG_HOME=str(conf), XDG_RUNTIME_DIR=str(tmp), HOME=str(tmp))
        self.env.pop("SIGN_SELF_UPDATED", None)
        self.fake, self.conf, self.tmp = fake, conf / CONF, tmp
        # The signer as it sits on a PC (never the repository's own file).
        self.signer = own / TOOL
        shutil.copy(SIGN, self.signer)
        for ver in ("0.1.0", "0.2.0", "0.3.0"):
            self.release(ver)

    def release(self, ver, files=None):
        """A signed, public release `ver` that the site serves: a run has nothing to sign."""
        d = self.fake / "releases" / f"v{ver}"
        d.mkdir()
        files = files or {FILES[0]: f"{PKG} {ver} 1.fc45 noarch\n", FILES[1]: f"deb {ver}\n", FILES[2]: f"pkg {ver}\n"}
        for name, data in files.items():
            (d / name).write_text(data)
        (d / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256(data.encode()).hexdigest()}  {name}\n" for name, data in files.items()))
        (d / BUNDLE).write_bytes(b"x")
        (self.fake / "site_version").write_text(f"{ver}-1\n")
        return d

    def came_with(self, tag):
        (self.conf / "signer-release").write_text(tag + "\n")

    def a_draft(self, ver="0.3.0"):
        (self.fake / f"releases/v{ver}" / BUNDLE).unlink()
        (self.fake / "drafts").write_text(f"v{ver}")

    def auto(self, **env):
        return subprocess.run(["bash", str(self.signer), "auto"], env={**self.env, **env}, capture_output=True,
                              text=True, timeout=120, check=False)

    def newer_signer(self, mark="ran"):
        """The signer with a change in it, as the newest release's commit has it."""
        newer = TEXT.replace(self.AFTER_UPDATE, self.AFTER_UPDATE + f'    echo {mark} >> "$FAKE/newer-ran"\n', 1)
        self.assertNotEqual(newer, TEXT)
        (self.fake / f"signer-at-{SHA}").write_text(newer)
        return newer

    def calls(self, what=""):
        return [c for c in read(self.fake / "gh.log").splitlines() if what in c]

    def signer_calls(self):
        return self.calls(f"/contents/packaging/{TOOL}")

    def notes(self):
        return read(self.fake / "notify.log").splitlines()

    def unchanged(self, came_with):
        self.assertEqual(self.signer.read_text(), TEXT)
        self.assertEqual(read(self.conf / "signer-release").strip(), came_with)
        self.assertFalse((self.fake / "newer-ran").exists())
        self.assertEqual([p.name for p in self.signer.parent.iterdir()], [TOOL])       # no temporary file left
        self.assertEqual(list(self.tmp.glob(f"{TOOL}.*")), [])                           # nor a work folder

    def test_the_signer_comes_with_a_checked_release_and_never_from_main(self):
        self.came_with("v0.2.0")
        newer = self.newer_signer()
        was = self.signer.stat().st_ino
        self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.signer.read_text(), newer)
        self.assertTrue(os.access(self.signer, os.X_OK))
        self.assertNotEqual(self.signer.stat().st_ino, was)      # a new file took its name: nothing written over
        self.assertEqual(read(self.fake / "newer-ran"), "ran\n")                 # it took over, once
        self.assertEqual(read(self.conf / "signer-release"), "v0.3.0\n")
        self.assertEqual(read(self.conf / "signer-before"), TEXT)                # the way back
        self.assertEqual((self.conf / "signer-before").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.notes(), [
            f"{NAME}: the signer updated itself | It now runs the one that came with {NAME} 0.3.0. What changed: "
            f"https://github.com/{REPO}/commits/v0.3.0/packaging/{TOOL}"])
        self.assertEqual([p.name for p in self.signer.parent.iterdir()], [TOOL])
        self.assertEqual(list(self.tmp.glob(f"{TOOL}.*")), [])
        # Only the signer of the release's own commit (asked for twice: the new copy shows it can).
        self.assertEqual([c.split("?ref=")[1] for c in self.signer_calls()], [SHA, SHA])
        before = self.calls()[:self.calls().index(self.signer_calls()[0])]
        self.assertTrue(any(f"compare/main...{SHA}" in c for c in before))
        for name in FILES:
            self.assertTrue(any(c.startswith("attestation verify") and f"/{name} " in c for c in before), name)
        (self.fake / "gh.log").unlink()
        self.assertEqual(self.auto().returncode, 0)                              # nothing more to ask
        self.assertEqual(self.signer_calls(), [])

    def test_the_new_copy_updates_itself_again_with_the_next_release(self):
        self.came_with("v0.2.0")
        self.newer_signer("second")
        self.assertEqual(self.auto().returncode, 0)
        self.release("0.10.0")                                                   # and ten is newer than nine
        third = self.newer_signer("third")
        self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.signer.read_text(), third)
        self.assertEqual(read(self.conf / "signer-release"), "v0.10.0\n")
        self.assertEqual(read(self.fake / "newer-ran"), "second\nthird\n")

    def test_a_change_that_is_only_on_main_does_not_reach_the_pc(self):
        self.came_with("v0.3.0")
        (self.fake / "signer-at-main").write_text(self.newer_signer())
        self.assertEqual(self.auto().returncode, 0)
        self.unchanged("v0.3.0")
        self.assertEqual(self.signer_calls(), [])

    def test_the_first_run_notes_the_newest_release_once_it_is_checked_and_takes_nothing(self):
        self.newer_signer()
        self.assertEqual(self.auto().returncode, 0)
        self.unchanged("v0.3.0")
        self.assertEqual(self.signer_calls(), [])
        self.assertTrue(self.calls("attestation verify"))
        self.assertEqual(self.notes(), [])

    def test_nothing_unchecked_is_ever_noted(self):
        # A release nobody built, with a high number: an empty one, and one made of the real files
        # of an older release. Noted, either would keep every real release from counting as newer.
        for came_with in ("", "v0.2.0"):
            for old_files in (False, True):
                with self.subTest(came_with=came_with, old_files=old_files):
                    self.setUp()
                    if came_with:
                        self.came_with(came_with)
                    self.newer_signer()
                    if old_files:
                        shutil.copytree(self.fake / "releases/v0.1.0", self.fake / "releases/v9.0.0")
                    else:
                        (self.fake / "releases/v9.0.0").mkdir()
                    self.auto()
                    self.unchanged(came_with)
                    self.assertEqual(self.signer_calls(), [])
                    if old_files:
                        self.assertIn(f"{FILES[0]} of v9.0.0 is version 0.1.0, not 9.0.0", self.notes()[0])

    def test_no_going_back_to_the_signer_of_an_older_release(self):
        self.came_with("v0.4.0")
        self.newer_signer()
        self.assertEqual(self.auto().returncode, 0)
        self.unchanged("v0.4.0")
        self.assertEqual(self.signer_calls(), [])

    def test_the_same_signer_in_a_newer_release_is_noted_without_a_swap(self):
        self.came_with("v0.2.0")
        (self.fake / f"signer-at-{SHA}").write_text(TEXT)
        self.assertEqual(self.auto().returncode, 0)
        self.unchanged("v0.3.0")
        self.assertFalse((self.conf / "signer-before").exists())
        self.assertEqual(self.notes(), [])

    def test_the_copy_that_just_took_over_does_not_look_again_in_the_same_run(self):
        self.came_with("v0.2.0")
        self.newer_signer()
        self.assertEqual(self.auto(SIGN_SELF_UPDATED="1").returncode, 0)
        self.unchanged("v0.2.0")

    def test_no_signer_from_a_release_that_fails_the_checks(self):
        rel = "releases/v0.3.0"

        def not_on_main():
            (self.fake / "compare").write_text("ahead")

        def one_file_without_provenance():
            (self.fake / "attested").write_text(" ".join(FILES[:-1]))

        def built_from_another_branch():
            (self.fake / "attest_ref").write_text("refs/heads/other")

        def a_file_changed_after_the_build():
            with (self.fake / rel / FILES[1]).open("a") as f:
                f.write("more")

        def a_path_in_the_checksum_list():
            with (self.fake / rel / "SHA256SUMS").open("a") as f:
                f.write("0" * 64 + "  ../x\n")

        def a_file_in_the_list_that_nobody_built():
            (self.fake / rel / "notes.txt").write_text("hello")
            with (self.fake / rel / "SHA256SUMS").open("a") as f:
                f.write(f"{hashlib.sha256(b'hello').hexdigest()}  notes.txt\n")

        def no_rpm_to_say_which_version():
            sums = self.fake / rel / "SHA256SUMS"
            sums.write_text("".join(ln + "\n" for ln in sums.read_text().splitlines() if not ln.endswith(".rpm")))

        def a_second_rpm_of_another_version():
            extra, data = f"{PKG}-extra.noarch.rpm", f"{PKG}-extra 0.2.0 1.fc45 noarch\n"
            (self.fake / rel / extra).write_text(data)
            with (self.fake / rel / "SHA256SUMS").open("a") as f:
                f.write(f"{hashlib.sha256(data.encode()).hexdigest()}  {extra}\n")
            (self.fake / "attested").write_text(" ".join((*FILES, extra)))

        def a_list_too_long_to_be_one():
            names = [f"part{i}.txt" for i in range(18)]
            with (self.fake / rel / "SHA256SUMS").open("a") as f:
                for n in names:
                    (self.fake / rel / n).write_text(n)
                    f.write(f"{hashlib.sha256(n.encode()).hexdigest()}  {n}\n")
            (self.fake / "attested").write_text(" ".join((*FILES, *names)))

        def a_name_that_reads_like_an_option():
            # The file is there, matches and was built: only its name is wrong.
            (self.fake / rel / "-x.txt").write_text("x")
            with (self.fake / rel / "SHA256SUMS").open("a") as f:
                f.write(f"{hashlib.sha256(b'x').hexdigest()}  -x.txt\n")
            (self.fake / "attested").write_text(" ".join((*FILES, "-x.txt")))

        def a_pattern_in_the_checksum_list():
            with (self.fake / rel / "SHA256SUMS").open("a") as f:
                f.write("0" * 64 + "  *.rpm\n")

        def a_last_line_without_its_end_that_nobody_built():
            sums = self.fake / rel / "SHA256SUMS"
            sums.write_text(sums.read_text().rstrip("\n"))
            (self.fake / "attested").write_text(" ".join(FILES[:-1]))

        def a_tag_on_a_branch_that_left_main():
            (self.fake / "compare").write_text("diverged")

        def no_checksum_list_yet():
            (self.fake / rel / "SHA256SUMS").unlink()

        def no_signer_in_that_commit():
            (self.fake / f"signer-at-{SHA}").unlink()

        for wrong in (not_on_main, one_file_without_provenance, built_from_another_branch,
                      a_file_changed_after_the_build, a_path_in_the_checksum_list, a_file_in_the_list_that_nobody_built,
                      no_rpm_to_say_which_version, a_second_rpm_of_another_version, a_list_too_long_to_be_one,
                      a_name_that_reads_like_an_option, a_pattern_in_the_checksum_list,
                      a_last_line_without_its_end_that_nobody_built,
                      a_tag_on_a_branch_that_left_main, no_checksum_list_yet, no_signer_in_that_commit):
            with self.subTest(wrong.__name__):
                self.setUp()
                self.came_with("v0.2.0")
                self.newer_signer()
                wrong()
                self.assertEqual(self.auto().returncode, 0)                      # the run goes on as usual
                self.unchanged("v0.2.0")
                if wrong is no_checksum_list_yet:                                # still being put together: it waits
                    self.assertEqual(self.notes(), [])
                    continue
                self.assertIn("v0.3.0: ", read(self.conf / "self-update.log"))
                self.assertEqual(len(self.notes()), 1)                           # told once, with the reason
                self.assertTrue(self.notes()[0].startswith(f"{NAME}: the signer could not update itself | "))
                # Not again for an hour, then again.
                (self.fake / "gh.log").unlink()
                self.assertEqual(self.auto().returncode, 0)
                self.assertEqual(self.calls("compare/main"), [])
                old = time.time() - 3700
                os.utime(self.conf / "signer-tried", (old, old))
                self.assertEqual(self.auto().returncode, 0)
                self.assertNotEqual(self.calls("compare/main"), [])
                self.unchanged("v0.2.0")
                self.assertEqual(len(self.notes()), 1)

    def test_no_signer_that_is_not_whole_or_does_not_work_here(self):
        self.came_with("v0.2.0")
        cases = {
            "not a signer": "echo hi\n",
            "another repository's": TEXT.replace(f"REPO={REPO}", "REPO=someone/else"),
            "broken": TEXT.replace("cmd_auto() {", "cmd_auto() {{", 1),
            "needs a tool this PC lacks": TEXT.replace('AUTO_NEEDS="gpg ', 'AUTO_NEEDS="no-such-tool gpg ', 1),
            "stops as it starts": TEXT.replace("set -euo pipefail\n", "set -euo pipefail\nexit 7\n", 1),
            "from before the self-check": TEXT.replace('    self-check) shift; cmd_self_check "$@" ;;\n', "", 1),
            # A copy that could not do this update itself would never get the next one either.
            "can not check a release": TEXT.replace('        if ! attested "$d/$n" "$tag"; then\n',
                                                    '        if ! false; then\n', 1),
            "can not find its own file": TEXT.replace(f"SELF_PATH=packaging/{TOOL}", "SELF_PATH=packaging/moved", 1),
        }
        self.none_is_taken(cases)

    def none_is_taken(self, cases):
        for what, text in cases.items():
            with self.subTest(what):
                self.assertNotEqual(text, TEXT)
                for f in ("signer-tried", "signer-refused", "self-update.log"):
                    (self.conf / f).unlink(missing_ok=True)
                (self.fake / "notify.log").unlink(missing_ok=True)
                (self.fake / f"signer-at-{SHA}").write_text(text)
                self.assertEqual(self.auto().returncode, 0)
                self.unchanged("v0.2.0")
                self.assertIn("v0.3.0: ", read(self.conf / "self-update.log"))
                self.assertEqual(len(self.notes()), 1)
                self.assertTrue(self.notes()[0].startswith(f"{NAME}: the signer could not update itself | the signer "
                                                           "that came with v0.3.0 does not work on this PC: ")
                                or what in ("not a signer", "another repository's", "broken"), self.notes())

    def test_no_signer_that_could_not_take_the_next_one(self):
        """Each of these starts, finds the key and can check a release, yet would never take another signer: once
        on a PC it would be there for good. The trial run finds them out."""
        self.came_with("v0.2.0")
        swap = '&& mv -f "$new" "$self" && keep "$at" "$tag"; }; then\n'
        cases = {
            "takes older for newer": TEXT.replace('sort -V | tail -n1)" = "$1" ]; }',
                                                  'sort -V | head -n1)" = "$1" ]; }', 1),
            "a timer run that ends early": TEXT.replace("cmd_auto() {\n", "cmd_auto() {\n    exit 0\n", 1),
            "can not find the newest release": TEXT.replace('    gh release list --repo "$REPO" --exclude-pre-',
                                                            '    gh release lst --repo "$REPO" --exclude-pre-', 1),
            "does not look for a newer signer": TEXT.replace(self.AFTER_UPDATE, "", 1),
            "puts the new signer elsewhere": TEXT.replace(swap, swap.replace('"$self" &&', '"$self.x" &&'), 1),
            "notes another release": TEXT.replace(swap, swap.replace('keep "$at" "$tag"', 'keep "$at" v9'), 1),
            "never notes the release": TEXT.replace(swap, swap.replace(' && keep "$at" "$tag"', ''), 1),
        }
        self.none_is_taken(cases)

    def test_a_draft_waits_while_its_signer_is_not_settled(self):
        # Never signed by an older signer than its own: while the new one can't be had, the release
        # waits and says why. (`gh attestation verify --help` is the first thing signing asks.)
        self.came_with("v0.2.0")
        self.a_draft()
        self.assertEqual(self.auto().returncode, 1)              # GitHub does not hand out the signer of that commit
        self.assertEqual(self.calls("attestation verify --help"), [])
        self.assertEqual(self.notes(), [f"{NAME} 0.3.0 could not be signed yet | could not download "
                                        f"packaging/{TOOL} of v0.3.0. Trying again in an hour."])
        self.assertEqual(self.auto().returncode, 0)              # quiet within the hour
        self.assertEqual(len(self.notes()), 1)
        self.unchanged("v0.2.0")
        # A release with a file nobody built is not signed at all.
        (self.fake / "notify.log").unlink()
        for f in ("signer-tried", "auto-failed-v0.3.0"):
            (self.conf / f).unlink()
        (self.fake / "attested").write_text(" ".join(FILES[:-1]))
        self.assertEqual(self.auto().returncode, 1)
        self.assertEqual(self.calls("attestation verify --help"), [])
        self.assertTrue(self.notes()[0].startswith(f"{NAME} 0.3.0 was NOT signed | {FILES[-1]} of v0.3.0 has no build "
                                                   "provenance"), self.notes())

    def test_signers_already_on_a_pc_take_this_one_from_main_one_last_time(self):
        self.signer.write_text(named(BEFORE))
        (self.fake / "signer-at-main").write_text(TEXT)
        (self.fake / f"signer-at-{SHA}").write_text(named(BEFORE))       # the newest release holds the old one
        for _ in range(3):
            self.assertEqual(self.auto().returncode, 0)
            self.assertEqual(self.signer.read_text(), TEXT)
            # Noted in the very run that took over: a release that comes next is then a newer one.
            self.assertEqual(read(self.conf / "signer-release"), "v0.3.0\n")
        self.assertFalse((self.fake / "old-ran").exists())
        # It asked main once, as the old signer, and never again; the old signer in the release stays there.
        self.assertEqual([c.split("?ref=")[1] for c in self.signer_calls()], ["main"])
        self.assertEqual(self.notes(),
                         [f"{NAME}: the signer updated itself | It now runs the newest version from main."])
        self.assertNotIn("$SELF_PATH?ref=main", TEXT)

    def test_a_release_right_after_the_hand_over_brings_its_signer(self):
        self.signer.write_text(named(BEFORE))
        (self.fake / "signer-at-main").write_text(TEXT)
        (self.fake / f"signer-at-{SHA}").write_text(named(BEFORE))
        self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.signer.read_text(), TEXT)
        self.release("0.4.0")
        newer = self.newer_signer()
        self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.signer.read_text(), newer)
        self.assertEqual(read(self.conf / "signer-release"), "v0.4.0\n")

    def test_a_draft_waits_out_the_hour_after_a_try_that_failed(self):
        """Nothing is looked at again within the hour, and the signer that is here still does not sign it."""
        self.came_with("v0.2.0")
        self.newer_signer()
        self.a_draft()
        (self.conf / "signer-tried").write_text("v0.3.0\n")
        self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.calls("attestation verify"), [])
        self.assertEqual(self.calls("release upload"), [])
        self.unchanged("v0.2.0")
        self.assertEqual(self.notes(), [])

    def test_github_not_answering_is_not_taken_for_a_release_nobody_built(self):
        self.came_with("v0.2.0")
        self.newer_signer()
        self.a_draft()
        (self.fake / "attested").write_text("")
        (self.fake / "github-down").write_text("")
        self.assertEqual(self.auto().returncode, 1)
        self.assertTrue(self.notes()[0].startswith(f"{NAME} 0.3.0 could not be signed yet | could not ask GitHub for "
                                                   "the build provenance of "), self.notes())
        self.unchanged("v0.2.0")

    def test_a_note_from_the_future_holds_nothing_up(self):
        """The clock was wrong when a failed try was noted: the hour to wait must not become a year."""
        self.came_with("v0.2.0")
        newer = self.newer_signer()
        (self.conf / "signer-tried").write_text("v0.3.0\n")
        later = time.time() + 400 * 86400
        os.utime(self.conf / "signer-tried", (later, later))
        self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.signer.read_text(), newer)

    def test_a_note_that_is_not_whole_counts_as_none(self):
        for junk in ("garbage\n", "zzz\n", "v0.2.0 and more\n", "\n"):
            with self.subTest(junk):
                self.setUp()
                (self.conf / "signer-release").write_text(junk)
                self.newer_signer()
                self.assertEqual(self.auto().returncode, 0)
                self.unchanged("v0.3.0")                     # noted like on a first run, and nothing taken

    def stand_in(self, name, body):
        tool = Path(self.env["PATH"].split(":")[0]) / name
        tool.write_text(body)
        tool.chmod(0o755)

    def test_the_new_file_and_the_note_are_on_the_disk_before_they_take_their_names(self):
        self.stand_in("sync", '#!/bin/sh\necho "$1" >> "$FAKE/sync.log"\n')
        self.came_with("v0.2.0")
        self.newer_signer()
        self.assertEqual(self.auto().returncode, 0)
        synced = read(self.fake / "sync.log").splitlines()
        self.assertTrue(any(line.startswith(f"{self.signer}.new.") for line in synced), synced)
        self.assertIn(f"{self.conf}/signer-release.new", synced)

    def test_the_release_is_noted_only_once_the_new_signer_is_in_place(self):
        """Noted first, a swap that then fails would leave the old signer here for good: nothing would look again."""
        real = shutil.which("mv", path="/usr/bin:/bin")
        self.stand_in("mv", f'#!/bin/sh\nfor a; do last="$a"; done\n'
                            f'if [ "$last" = "{self.signer}" ] && [ -e "$FAKE/mv-fails" ]; then exit 1; fi\n'
                            f'exec {real} "$@"\n')
        self.came_with("v0.2.0")
        newer = self.newer_signer()
        (self.fake / "mv-fails").write_text("")
        self.assertEqual(self.auto().returncode, 0)
        self.unchanged("v0.2.0")
        (self.fake / "mv-fails").unlink()
        (self.conf / "signer-tried").unlink()
        self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.signer.read_text(), newer)

    def test_of_two_runs_at_once_the_second_does_nothing(self):
        self.came_with("v0.2.0")
        self.newer_signer()
        with open(self.conf / "auto.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.auto().returncode, 0)
        self.assertEqual(self.calls(), [])
        self.unchanged("v0.2.0")

    def short_waits(self, seconds):
        """`timeout [-k N] SECONDS COMMAND...` waits at most `seconds`, so a test need not sit out the real limit."""
        real = shutil.which("timeout", path="/usr/bin:/bin")
        self.stand_in("timeout", f'#!/bin/sh\n[ "$1" = -k ] && shift 2\nshift\nexec {real} -k 1 {seconds} "$@"\n')

    def test_a_new_signer_that_hangs_is_cut_off(self):
        self.came_with("v0.2.0")
        self.short_waits(8)
        hangs = TEXT.replace("set -euo pipefail\n", "set -euo pipefail\nsleep 300\n", 1)
        self.assertNotEqual(hangs, TEXT)
        (self.fake / f"signer-at-{SHA}").write_text(hangs)
        began = time.time()
        self.assertEqual(self.auto().returncode, 0)
        self.assertLess(time.time() - began, 90)
        self.assertEqual(self.signer.read_text(), TEXT)
        self.assertEqual(read(self.conf / "signer-release"), "v0.2.0\n")
        self.assertEqual(len(self.notes()), 1)

    def test_a_call_to_github_that_hangs_is_cut_off(self):
        """A run that waited for ever would keep the lock, and no later run could start."""
        self.came_with("v0.2.0")
        self.newer_signer()
        self.short_waits(5)
        (self.fake / "gh-hangs").write_text("release view")
        began = time.time()
        self.assertEqual(self.auto().returncode, 0)
        self.assertLess(time.time() - began, 90)
        self.assertEqual(self.signer.read_text(), TEXT)

    def test_a_run_uses_no_tool_it_does_not_ask_for(self):
        """A tool the signer uses without asking for it is one a PC may lack: the new copy would pass its own check
        there and fail at work. So here it finds the shell, the base tools and what it asks for, and nothing else."""
        only = self.tmp / "only"
        only.mkdir()
        ours = self.env["PATH"].split(":")[0]               # the stand-ins of this test, then the system's own
        for name in {*BASE_TOOLS, *NEEDS, *FAKES}:
            real = shutil.which(name, path=f"{ours}:/usr/bin:/bin:/usr/sbin:/sbin") or shutil.which(name)
            if real:
                (only / name).symlink_to(real)
        self.came_with("v0.2.0")
        newer = self.newer_signer()
        r = self.auto(PATH=str(only))
        said = r.stderr + read(self.conf / "self-update.log")
        self.assertEqual((r.returncode, self.signer.read_text() == newer), (0, True), said)
        self.assertNotIn("not found", said)
        self.a_draft()                                       # and the same for a run that has a release to sign
        (self.fake / "attested").write_text("")
        r = self.auto(PATH=str(only))
        self.assertNotIn("not found", r.stderr + read(self.conf / "self-update.log"))

    def test_self_check(self):
        def check(*args):
            return subprocess.run(["bash", str(self.signer), "self-check", *args], env=self.env, capture_output=True,
                                  text=True, timeout=120, check=False)
        r = check()
        self.assertEqual((r.returncode, r.stdout), (0, "signer ready\n"), r.stderr)
        (self.fake / f"signer-at-{SHA}").write_text(TEXT)
        r = check("v0.3.0")
        self.assertEqual((r.returncode, r.stdout), (0, "signer ready\n"), r.stderr)
        (self.fake / f"signer-at-{SHA}").write_text(TEXT + "# another\n")
        r = check("v0.3.0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("the signer of v0.3.0 is not this one", r.stderr)
        (self.conf / "key-fingerprint").write_text("0" * 40 + "\n")
        self.assertNotEqual(check().returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
