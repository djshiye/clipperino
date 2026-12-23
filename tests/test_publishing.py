"""Clipperino's signed publishing: the signer (packaging/clipperino-sign) run against fake gh, gpg,
rpm and curl, the apt and pacman indexes it builds, the package trees, and the workflows around it.

    python3 -I -m unittest discover -s tests -v

The signer must sign only what the Release workflow built from a commit on main, carry older
releases over only when they are already signed by Dino's key, publish a draft only after every
check passed, keep the old Fedora addresses working, and in auto mode keep publishing until the
site has it. No workflow may hold or use a signing key.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import importlib.util
import io
import json
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"
SIGN = PKG / "clipperino-sign"
FPR = "D49A308168257FDBF9D5AE14BD1AC1C6F56A7252"
# What release.yml uploads and clipperino-sign signs.
ASSETS = ("clipperino.noarch.rpm", "clipperino.deb", "clipperino.pkg.tar.xz")
SHA = "a" * 40
PY = sys.executable
# Every path a signed bundle may hold (the signer, repo.yml and rpm-install-test.sh check the same).
BUNDLE_RULE = ("rpm/?|rpm/repodata/?|rpm/[A-Za-z0-9._+~^-]+\\.rpm|rpm/repodata/[A-Za-z0-9._-]+|apt/?|"
               "apt/[A-Za-z0-9._+~-]+|arch/?|arch/[A-Za-z0-9._+~-]+|fedora/?|fedora/[0-9]+/?|"
               "fedora/[0-9]+/x86_64/?|fedora/[0-9]+/x86_64/repodata/?|fedora/[0-9]+/x86_64/repodata/[A-Za-z0-9._-]+")


def _load_repo_index():
    spec = importlib.util.spec_from_file_location("repo_index", PKG / "repo_index.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tar(files: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, data in files.items():
            i = tarfile.TarInfo(name)
            i.size = len(data)
            t.addfile(i, io.BytesIO(data))
    return buf.getvalue()


def _fake_deb(path: Path, version: str, name: str = "clipperino", arch: str = "all"):
    control = (f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\n"
               f"Depends: gnome-shell (>= 51~), libglib2.0-bin\nDescription: x\n").encode()
    members = [("debian-binary", b"2.0\n"), ("control.tar.xz", lzma.compress(_tar({"./control": control}))),
               ("data.tar.xz", lzma.compress(_tar({})))]
    out = b"!<arch>\n"
    for n, data in members:
        out += f"{n:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode() + data
        if len(data) & 1:
            out += b"\n"
    path.write_bytes(out)


def _fake_pkg(path: Path, version: str, arch: str = "any"):
    info = (f"pkgname = clipperino\npkgbase = clipperino\npkgver = {version}\npkgdesc = x\n"
            f"arch = {arch}\nsize = 10\ndepend = gnome-shell\ndepend = glib2\n").encode()
    path.write_bytes(lzma.compress(_tar({".PKGINFO": info})))
    (path.parent / (path.name + ".sig")).write_bytes(b"sig-" + version.encode())


# ---- the repository indexes ----------------------------------------------------------------

class RepoIndex(unittest.TestCase):
    def setUp(self):
        self.ri = _load_repo_index()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_signer_carries_the_same_repo_index(self):
        sign = SIGN.read_text()
        m = re.search(r"REPO_INDEX_PY=\$\(cat <<'REPO_INDEX_EOF'\n(.*?)REPO_INDEX_EOF\n\)", sign, re.S)
        self.assertTrue(m)
        self.assertEqual(m.group(1), (PKG / "repo_index.py").read_text())

    def test_apt_index(self):
        _fake_deb(self.tmp / "clipperino_2.0.0-1_all.deb", "2.0.0-1")
        _fake_deb(self.tmp / "clipperino_2.1.0-1_all.deb", "2.1.0-1")
        self.assertEqual(self.ri.deb_info(str(self.tmp / "clipperino_2.1.0-1_all.deb")), ("clipperino", "2.1.0-1"))
        self.ri.apt_index(str(self.tmp))
        packages = (self.tmp / "Packages").read_bytes()
        self.assertEqual(gzip.decompress((self.tmp / "Packages.gz").read_bytes()), packages)
        self.assertEqual(packages.count(b"Package: clipperino"), 2)
        self.assertIn(b"Filename: ./clipperino_2.1.0-1_all.deb", packages)
        release = (self.tmp / "Release").read_text()
        self.assertIn(f" {hashlib.sha256(packages).hexdigest()} {len(packages)} Packages\n", release)
        # The apt pin names the repository by this Origin, so it never touches the other
        # repositories on the same website (djshiye.github.io).
        self.assertIn("Origin: Clipperino\n", release)
        self.assertIn("Architectures: all\n", release)
        pref = (PKG / "deb/clipperino.pref").read_text()
        self.assertIn("Package: *\nPin: release o=Clipperino\nPin-Priority: -1\n", pref)
        self.assertIn("Package: clipperino\nPin: release o=Clipperino\nPin-Priority: 500\n", pref)
        self.assertNotIn("origin", pref)

    def test_arch_db_has_only_the_newest_with_its_signature(self):
        for v in ("2.0.0-1", "2.9.0-1", "2.10.0-1"):
            _fake_pkg(self.tmp / f"clipperino-{v}-any.pkg.tar.xz", v)
        self.ri.arch_db(str(self.tmp), "clipperino")
        with tarfile.open(self.tmp / "clipperino.db") as t:
            names = t.getnames()
            desc = t.extractfile("clipperino-2.10.0-1/desc").read().decode()
        self.assertEqual(names, ["clipperino-2.10.0-1", "clipperino-2.10.0-1/desc"])
        self.assertIn("%FILENAME%\nclipperino-2.10.0-1-any.pkg.tar.xz\n", desc)
        self.assertIn(f"%PGPSIG%\n{base64.b64encode(b'sig-2.10.0-1').decode()}\n", desc)
        self.assertIn("%DEPENDS%\ngnome-shell\nglib2\n", desc)

    def test_bad_names_are_refused(self):
        _fake_deb(self.tmp / "x.deb", "1.0; rm -rf /")
        with self.assertRaises(SystemExit):
            self.ri.deb_info(str(self.tmp / "x.deb"))


# ---- the signer, against fake tools -------------------------------------------------------

FAKES = {
    "gh": r'''
import fnmatch, os, shutil, sys
F = os.environ["FAKE"]; a = sys.argv[1:]
open(f"{F}/gh.log", "a").write(" ".join(a) + "\n")
def rd(name, default=""):
    p = f"{F}/{name}"
    return open(p).read() if os.path.exists(p) else default
def opt(name):
    return a[a.index(name) + 1] if name in a else None
rel = f"{F}/releases"
if a[:2] == ["auth", "status"]: sys.exit(0)
if a[:2] == ["attestation", "verify"]:
    if "--help" in a: sys.exit(0)
    ref, ident = opt("--source-ref"), opt("--cert-identity")
    ok = (os.path.basename(a[2]) in rd("attested").split()
          and opt("--repo") == "djshiye/clipperino" and opt("--source-digest") == rd("tagsha").strip()
          and ident == f"https://github.com/djshiye/clipperino/.github/workflows/release.yml@{ref}"
          and ref == rd("attest_ref", ref) and "--deny-self-hosted-runners" in a)
    sys.exit(0 if ok else 1)
if a[0] == "api":
    path = [x for x in a[1:] if x.startswith("repos/")][0]
    if "/contents/packaging/" in path: print("PUBLIC KEY"); sys.exit(0)
    if "/git/ref/tags/" in path: print("commit " + rd("tagsha").strip()); sys.exit(0)
    if "/compare/main..." in path:
        assert path.endswith("..." + rd("tagsha").strip()), path
        print(rd("compare", "behind").strip()); sys.exit(0)
    # The repository itself: what the signer asks to tell "GitHub does not answer" from "no provenance".
    if path == "repos/djshiye/clipperino": sys.exit(0)
    sys.exit(1)
def key(t): return [int(x) for x in t[1:].split(".")]
def newest_first():
    return sorted(os.listdir(rel), key=key, reverse=True)
def drafts():
    return rd("drafts").split()
if a[:2] == ["release", "view"]:
    tags = sorted(os.listdir(rel), key=key)
    if "isDraft" in a:
        print("true" if a[2] in drafts() else "false"); sys.exit(0)
    if "assets" in a:
        print("\n".join(sorted(os.listdir(f"{rel}/{a[2]}")))); sys.exit(0)
    print(tags[-1]); sys.exit(0)
if a[:2] == ["release", "list"]:
    # What `--json tagName,isDraft -q '.[] | "\\(.tagName) \\(.isDraft)"'` prints, newest first;
    # a plain `gh release view` and `--exclude-drafts` never show a draft.
    assert "--json" in a and "--exclude-drafts" not in a
    rows = [f"{t} {'true' if t in drafts() else 'false'}" for t in newest_first()]
    print("\n".join(rows[:int(opt("--limit"))])); sys.exit(0)
if a[:2] == ["release", "edit"]:
    assert a[2] in drafts() and "--draft=false" in a, a
    open(f"{F}/drafts", "w").write(" ".join(t for t in drafts() if t != a[2])); sys.exit(0)
if a[:2] == ["release", "download"]:
    found = [n for n in sorted(os.listdir(f"{rel}/{a[2]}")) if fnmatch.fnmatchcase(n, opt("-p"))]
    if not found: sys.exit(1)
    for n in found: shutil.copy(f"{rel}/{a[2]}/{n}", opt("-D"))
    sys.exit(0)
if a[:2] == ["release", "upload"]:
    os.makedirs(f"{F}/uploaded", exist_ok=True); shutil.copy(a[3], f"{F}/uploaded/"); sys.exit(0)
if a[:2] == ["workflow", "run"]:
    open(f"{F}/workflow_runs", "a").write(" ".join(a) + "\n"); sys.exit(0)
if a[:2] == ["run", "list"]:
    print(rd("runs").strip()); sys.exit(0)
sys.exit(f"fake gh: unexpected {a}")
''',
    "gpg": r'''
import os, sys
F = os.environ["FAKE"]; a = sys.argv[1:]; FPR = "{FPR}"
if "--list-secret-keys" in a:
    print(f"sec:u:4096:1:BD1AC1C6F56A7252:1::::::scESC:\nfpr:::::::::{FPR}:"); sys.exit(0)
if "show-only" in a:
    print(f"pub:-:4096:1:BD1AC1C6F56A7252:1::::::scESC:\nfpr:::::::::{FPR}:"); sys.exit(0)
if "--dearmor" in a:
    sys.stdout.write(sys.stdin.read()); sys.exit(0)
if "--detach-sign" in a or "--clearsign" in a:
    out = a[a.index("-o") + 1] if "-o" in a else a[-1] + ".asc"
    open(f"{F}/signed.log", "a").write(os.path.basename(a[-1]) + "\n")
    open(out, "w").write("SIG\n"); sys.exit(0)
sys.exit(f"fake gpg: unexpected {a}")
'''.replace("{FPR}", FPR),
    "gpgv": r'''
import sys
files = [x for x in sys.argv[1:] if not x.startswith("--") and "main.gpg" not in x]
sys.exit(1 if "BAD" in open(files[0]).read() else 0)
''',
    "rpmsign": r'''
import os, sys
F = os.environ["FAKE"]
for p in sys.argv[1:]:
    if p.endswith(".rpm"):
        open(f"{F}/rpmsign.log", "a").write(os.path.basename(p) + "\n")
        open(p, "a").write("SIGNED\n")
''',
    "rpmkeys": r'''
import sys
a = sys.argv[1:]
if "--import" in a: sys.exit(0)
sys.exit(0 if "SIGNED" in open(a[-1]).read() else 1)
''',
    "rpm": r'''
import sys
a = sys.argv[1:]
name, ver, rel, arch = open(a[-1]).read().split("\n")[0].split()
fmt = a[a.index("--qf") + 1].replace("\\n", "\n")
sys.stdout.write(fmt.replace("%{name}", name).replace("%{version}", ver).replace("%{release}", rel)
                 .replace("%{arch}", arch))
''',
    "createrepo_c": r'''
import os, sys
F = os.environ["FAKE"]; a = sys.argv[1:]
open(f"{F}/createrepo.log", "a").write(" ".join(a) + "\n")
pool = a[-1]
out = a[a.index("--outputdir") + 1] if "--outputdir" in a else pool
os.makedirs(f"{out}/repodata", exist_ok=True)
base = a[a.index("--baseurl") + 1] if "--baseurl" in a else ""
open(f"{out}/repodata/repomd.xml", "w").write(
    " ".join(sorted(n for n in os.listdir(pool) if n.endswith(".rpm"))) + " " + base)
''',
    "curl": r'''
import os, sys
F = os.environ["FAKE"]
p = f"{F}/site_version"
if not os.path.exists(p): sys.exit(22)
sys.stdout.write(open(p).read())
''',
    "notify-send": r'''
import os, sys
open(os.environ["FAKE"] + "/notify.log", "a").write(sys.argv[-2] + " | " + sys.argv[-1] + "\n")
''',
}


def _rpm(path: Path, ver: str, signed=False, name="clipperino", dist="fc45"):
    path.write_text(f"{name} {ver} 1.{dist} noarch\n" + ("SIGNED\n" if signed else ""))


def _add_release(fake: Path, tag: str, files: dict):
    d = fake / "releases" / tag
    d.mkdir(parents=True)
    sums = []
    for name, src in files.items():
        data = src.read_bytes() if isinstance(src, Path) else src
        (d / name).write_bytes(data)
        if name in ASSETS:
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}")
    (d / "SHA256SUMS").write_text("\n".join(sums) + "\n")


def _new_release(tmp: Path, fake: Path, ver: str):
    """A release as release.yml makes it: the three packages under fixed names, plus SHA256SUMS."""
    src = tmp / f"src-{ver}"
    src.mkdir()
    _rpm(src / "c.rpm", ver)
    _fake_deb(src / "c.deb", f"{ver}-1")
    _fake_pkg(src / "c.pkg.tar.xz", f"{ver}-1")
    _add_release(fake, f"v{ver}", {"clipperino.noarch.rpm": src / "c.rpm", "clipperino.deb": src / "c.deb",
                                   "clipperino.pkg.tar.xz": src / "c.pkg.tar.xz"})


def _old_release(tmp: Path, fake: Path, ver: str, signed: bool):
    """A release from before packages were signed on the owner's PC: the RPM signed in CI (or not),
    named as rpmbuild named it, and no signed repository."""
    d = fake / "releases" / f"v{ver}"
    d.mkdir(parents=True)
    _rpm(d / f"clipperino-{ver}-1.fc44.noarch.rpm", ver, signed=signed, dist="fc44")


def _old_bundle(tmp: Path) -> bytes:
    """The signed repository published with 2.1.0: 2.1.0 and 2.0.3, with parts tampered with
    after signing (those must not be carried over)."""
    site = tmp / "oldsite"
    for d in ("rpm/repodata", "fedora/45/x86_64/repodata", "apt", "arch"):
        (site / d).mkdir(parents=True)
    _rpm(site / "rpm/clipperino-2.1.0-1.fc45.noarch.rpm", "2.1.0", signed=True)
    _rpm(site / "rpm/clipperino-2.0.3-1.fc44.noarch.rpm", "2.0.3", signed=True, dist="fc44")
    _rpm(site / "rpm/clipperino-2.0.0-1.fc44.noarch.rpm", "2.0.0", signed=True, dist="fc44")   # out of the window
    _rpm(site / "rpm/evil-2.0.3-1.fc44.noarch.rpm", "2.0.3", signed=True, name="evil")
    (site / "rpm/repodata/repomd.xml").write_text("old")
    (site / "fedora/45/x86_64/repodata/repomd.xml").write_text("old")
    _fake_deb(site / "apt/clipperino_2.1.0-1_all.deb", "2.1.0-1")
    _fake_deb(site / "apt/clipperino_2.0.3-1_all.deb", "2.0.3-1")
    _load_repo_index().apt_index(str(site / "apt"))
    (site / "apt/Release.gpg").write_text("SIG\n")
    _fake_deb(site / "apt/clipperino_2.0.3-1_all.deb", "2.0.3-1+evil")                 # changed after signing
    _fake_pkg(site / "arch/clipperino-2.1.0-1-any.pkg.tar.xz", "2.1.0-1")
    _fake_pkg(site / "arch/clipperino-2.0.3-1-any.pkg.tar.xz", "2.0.3-1")
    (site / "arch/clipperino-2.0.3-1-any.pkg.tar.xz.sig").write_text("BAD\n")           # bad signature
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for d in ("rpm", "fedora", "apt", "arch"):
            t.add(site / d, arcname=d)
    return buf.getvalue()


def _read(p: Path) -> str:
    return p.read_text() if p.exists() else ""


@unittest.skipUnless(all(map(shutil.which, ("bash", "tar", "sha256sum", "seq"))), "needs bash, tar, sha256sum, seq")
class Signer(unittest.TestCase):
    def make(self, with_bundle: bool):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        fake, bin_, conf = tmp / "fake", tmp / "bin", tmp / "config"
        fake.mkdir()
        bin_.mkdir()
        (conf / "clipperino-signing").mkdir(parents=True)
        (conf / "clipperino-signing/key-fingerprint").write_text(FPR + "\n")
        for name, body in FAKES.items():
            p = bin_ / name
            p.write_text(f"#!{PY}\n{body}")
            p.chmod(0o755)
        (fake / "tagsha").write_text(SHA + "\n")
        (fake / "attested").write_text(" ".join(ASSETS))
        if with_bundle:
            # 2.1.0 was signed on the owner's PC (it has a signed repository); 2.2.0 is new.
            _new_release(tmp, fake, "2.0.3")
            _new_release(tmp, fake, "2.1.0")
            (fake / "releases/v2.1.0/dnf-repo.tar.gz").write_bytes(_old_bundle(tmp))
            _new_release(tmp, fake, "2.2.0")
            self.new = "v2.2.0"
        else:
            # The releases made by the old workflow: loose RPMs signed in CI, no signed repository.
            _old_release(tmp, fake, "2.0.1", signed=True)
            _old_release(tmp, fake, "2.0.2", signed=False)
            _old_release(tmp, fake, "2.0.3", signed=True)
            _new_release(tmp, fake, "2.1.0")
            self.new = "v2.1.0"
        self.env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", FAKE=str(fake),
                        XDG_CONFIG_HOME=str(conf), XDG_RUNTIME_DIR=str(tmp), HOME=str(tmp))
        self.fake, self.conf = fake, conf / "clipperino-signing"

    def setUp(self):
        self.make(with_bundle=True)

    def run_sign(self, *args):
        return subprocess.run(["bash", str(SIGN), *args], env=self.env, capture_output=True, text=True,
                              timeout=60, check=False)

    def calls(self):
        return _read(self.fake / "gh.log").splitlines()

    def bundle_names(self):
        with tarfile.open(self.fake / "uploaded/dnf-repo.tar.gz") as t:
            return set(t.getnames())

    def test_signs_only_the_attested_release_and_carries_over_only_signed_packages(self):
        r = self.run_sign("v2.2.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        # Only the new release's package was signed; the older ones were not signed again.
        self.assertEqual(_read(self.fake / "rpmsign.log").split(), ["clipperino-2.2.0-1.fc45.noarch.rpm"])
        names = self.bundle_names()
        for n in ("rpm/clipperino-2.2.0-1.fc45.noarch.rpm", "rpm/clipperino-2.1.0-1.fc45.noarch.rpm",
                  "rpm/clipperino-2.0.3-1.fc44.noarch.rpm", "rpm/repodata/repomd.xml", "rpm/repodata/repomd.xml.asc",
                  "apt/clipperino_2.2.0-1_all.deb", "apt/clipperino_2.1.0-1_all.deb", "apt/InRelease",
                  "apt/Release.gpg", "arch/clipperino-2.2.0-1-any.pkg.tar.xz", "arch/clipperino-2.1.0-1-any.pkg.tar.xz",
                  "arch/clipperino.db", "arch/clipperino.db.sig"):
            self.assertIn(n, names)
        # Another package, outside the window, changed after signing, or a bad signature: left out.
        for n in ("rpm/evil-2.0.3-1.fc44.noarch.rpm", "rpm/clipperino-2.0.0-1.fc44.noarch.rpm",
                  "apt/clipperino_2.0.3-1_all.deb", "arch/clipperino-2.0.3-1-any.pkg.tar.xz"):
            self.assertNotIn(n, names)
        log = "\n".join(self.calls())
        self.assertGreaterEqual(log.count("attestation verify"), 3)
        self.assertIn(f"--source-digest {SHA}", log)
        self.assertIn("workflow run repo.yml --repo djshiye/clipperino --ref main -f tag=v2.2.0",
                      _read(self.fake / "workflow_runs"))

    def test_the_old_fedora_addresses_keep_working(self):
        """Existing users' repository files point at rpm/ (kept) or fedora/<N>/x86_64/ (metadata
        that points at the same files); every one is signed and nothing is stored twice."""
        self.assertEqual(self.run_sign("v2.2.0").returncode, 0)
        names = self.bundle_names()
        for n in range(44, 51):
            self.assertIn(f"fedora/{n}/x86_64/repodata/repomd.xml", names)
            self.assertIn(f"fedora/{n}/x86_64/repodata/repomd.xml.asc", names)
        self.assertEqual({n for n in names if n.endswith(".rpm")} & {n for n in names if n.startswith("fedora/")}, set())
        log = _read(self.fake / "createrepo.log")
        self.assertEqual(log.count("--baseurl https://djshiye.github.io/clipperino/rpm/ --outputdir"), 7)
        with tarfile.open(self.fake / "uploaded/dnf-repo.tar.gz") as t:
            legacy = t.extractfile("fedora/45/x86_64/repodata/repomd.xml").read().decode()
        self.assertIn("clipperino-2.2.0-1.fc45.noarch.rpm", legacy)
        self.assertTrue(legacy.endswith("https://djshiye.github.io/clipperino/rpm/"))

    def test_the_first_signed_release_keeps_the_earlier_ci_signed_rpms(self):
        """Nothing was ever signed on the owner's PC before: the RPMs the old workflow signed with
        the same key are carried over if that signature verifies, and only then."""
        self.make(with_bundle=False)
        r = self.run_sign("v2.1.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        names = self.bundle_names()
        self.assertIn("rpm/clipperino-2.1.0-1.fc45.noarch.rpm", names)
        self.assertIn("rpm/clipperino-2.0.3-1.fc44.noarch.rpm", names)   # signed in CI: kept
        self.assertNotIn("rpm/clipperino-2.0.2-1.fc44.noarch.rpm", names)  # not signed: left out
        self.assertNotIn("rpm/clipperino-2.0.1-1.fc44.noarch.rpm", names)  # outside the window
        self.assertEqual(_read(self.fake / "rpmsign.log").split(), ["clipperino-2.1.0-1.fc45.noarch.rpm"])

    def test_a_draft_is_published_only_after_it_is_signed_and_uploaded(self):
        (self.fake / "drafts").write_text("v2.2.0")
        r = self.run_sign("v2.2.0")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        calls = self.calls()
        pos = {k: next(i for i, c in enumerate(calls) if c.startswith(k)) for k in
               ("attestation verify", "release upload", "release edit", "workflow run repo.yml")}
        self.assertLess(pos["attestation verify"], pos["release upload"])
        self.assertLess(pos["release upload"], pos["release edit"])
        self.assertLess(pos["release edit"], pos["workflow run repo.yml"])
        self.assertIn("release edit v2.2.0 --repo djshiye/clipperino --draft=false", calls)

    def test_the_newest_release_is_the_default_even_as_a_draft(self):
        (self.fake / "drafts").write_text("v2.2.0")
        self.assertEqual(self.run_sign().returncode, 0)
        self.assertIn("release edit v2.2.0", "\n".join(self.calls()))

    def test_nothing_is_signed_without_build_provenance(self):
        for missing in ASSETS:
            with self.subTest(missing=missing):
                for f in ("rpmsign.log", "signed.log", "gh.log"):
                    (self.fake / f).unlink(missing_ok=True)
                (self.fake / "drafts").write_text("v2.2.0")
                kept = [n for n in ASSETS if n != missing]
                (self.fake / "attested").write_text(" ".join(kept))
                r = self.run_sign("v2.2.0")
                self.assertEqual(r.returncode, 3, r.stderr)
                self.assertIn("NOT signed", r.stderr)
                self.assertIn(missing, r.stderr)
                self.assertFalse((self.fake / "rpmsign.log").exists())
                self.assertFalse((self.fake / "signed.log").exists())
                self.assertFalse((self.fake / "uploaded").exists())
                self.assertFalse((self.fake / "workflow_runs").exists())
                self.assertFalse(any(c.startswith("release edit") for c in self.calls()))

    def test_nothing_is_signed_when_the_tag_is_not_on_main(self):
        for status in ("ahead", "diverged", ""):
            with self.subTest(status=status):
                (self.fake / "gh.log").unlink(missing_ok=True)
                (self.fake / "compare").write_text(status + "\n")
                r = self.run_sign("v2.2.0")
                self.assertEqual(r.returncode, 3)
                self.assertIn("is not on main", r.stderr)
                self.assertNotIn("release download", _read(self.fake / "gh.log"))
                self.assertFalse((self.fake / "rpmsign.log").exists())

    def test_a_package_missing_from_the_release_stops_it(self):
        sums = self.fake / "releases/v2.2.0/SHA256SUMS"
        sums.write_text("".join(line + "\n" for line in sums.read_text().splitlines() if "clipperino.deb" not in line))
        r = self.run_sign("v2.2.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("clipperino.deb", r.stderr)
        self.assertFalse((self.fake / "uploaded").exists())

    def test_a_package_of_another_version_stops_it(self):
        rel = self.fake / "releases/v2.2.0"
        _rpm(rel / "clipperino.noarch.rpm", "2.1.0")
        (rel / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((rel / n).read_bytes()).hexdigest()}  {n}\n"
                                                for n in ASSETS))
        r = self.run_sign("v2.2.0")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("is not clipperino v2.2.0", r.stderr)
        self.assertFalse((self.fake / "uploaded").exists())

    def test_auto_signs_then_says_published_once(self):
        (self.fake / "drafts").write_text("v2.2.0")
        (self.fake / "site_version").write_text("2.1.0-1.fc45\n")
        self.assertEqual(self.run_sign("auto").returncode, 0)
        last = _read(self.fake / "notify.log").splitlines()[-1]
        self.assertTrue(last.startswith("Clipperino 2.2.0 is signed, publishing it now"))
        (self.fake / "releases/v2.2.0/dnf-repo.tar.gz").write_bytes(b"x")
        (self.fake / "runs").write_text("completed\n")
        (self.fake / "site_version").write_text("2.2.0-1.fc45\n")
        self.assertEqual(self.run_sign("auto").returncode, 0)
        self.assertTrue(_read(self.fake / "notify.log").splitlines()[-1].startswith("Clipperino 2.2.0 is published"))
        self.assertEqual(self.run_sign("auto").returncode, 0)
        self.assertEqual(len(_read(self.fake / "notify.log").splitlines()), 2)

    def test_auto_says_not_signed_and_why(self):
        (self.fake / "attested").write_text("")
        self.assertEqual(self.run_sign("auto").returncode, 1)
        note = _read(self.fake / "notify.log")
        self.assertIn("Clipperino 2.2.0 was NOT signed", note)
        self.assertIn("build provenance", note)
        self.assertTrue((self.conf / "auto-failed-v2.2.0").exists())

    def test_auto_retries_a_failed_publish_a_few_times_then_stops(self):
        (self.fake / "releases/v2.2.0/dnf-repo.tar.gz").write_bytes(b"x")
        (self.fake / "site_version").write_text("2.1.0-1.fc45\n")
        (self.fake / "runs").write_text("completed\n")
        marker = self.conf / "publishing-v2.2.0"
        for n in (1, 2, 3):
            self.assertEqual(self.run_sign("auto").returncode, 0)
            self.assertEqual(len(_read(self.fake / "workflow_runs").splitlines()), n)
            old = time.time() - 1300
            os.utime(marker, (old, old))
        self.assertEqual(self.run_sign("auto").returncode, 1)
        self.assertIn("signed but NOT published", _read(self.fake / "notify.log").splitlines()[-1])


# ---- the bundle rule ------------------------------------------------------------------------

class BundleRule(unittest.TestCase):
    """The signer, repo.yml and rpm-install-test.sh must accept exactly the same bundle paths."""

    def test_every_check_carries_the_same_rule(self):
        for f in (SIGN, PKG / "rpm-install-test.sh", ROOT / ".github/workflows/repo.yml"):
            self.assertIn(f"'{BUNDLE_RULE}'", f.read_text(), f.name)

    def run_bundle_ok(self, files: dict, links: dict | None = None) -> int:
        src = SIGN.read_text()
        start = src.index("bundle_ok() {")
        func = src[start:src.index("\n}\n", start) + 3]
        with tempfile.TemporaryDirectory() as tmp:
            tgz = Path(tmp, "b.tar.gz")
            with tarfile.open(tgz, "w:gz") as t:
                for name, data in files.items():
                    if name.endswith("/"):
                        i = tarfile.TarInfo(name.rstrip("/"))
                        i.type = tarfile.DIRTYPE
                        t.addfile(i)
                    else:
                        i = tarfile.TarInfo(name)
                        i.size = len(data)
                        t.addfile(i, io.BytesIO(data))
                for name, target in (links or {}).items():
                    i = tarfile.TarInfo(name)
                    i.type, i.linkname = tarfile.SYMTYPE, target
                    t.addfile(i)
            work = Path(tmp, "work")
            work.mkdir()
            return subprocess.run(["bash", "-c", func + f'\nwork={work}\nbundle_ok {tgz}'],
                                  capture_output=True, timeout=30, check=False).returncode

    def test_what_a_bundle_may_hold(self):
        ok = {"rpm/": b"", "rpm/repodata/": b"", "rpm/clipperino-2.1.0-1.fc45.noarch.rpm": b"x",
              "rpm/repodata/repomd.xml.asc": b"x", "fedora/": b"", "fedora/45/": b"", "fedora/45/x86_64/": b"",
              "fedora/45/x86_64/repodata/": b"", "fedora/45/x86_64/repodata/repomd.xml": b"x",
              "apt/": b"", "apt/InRelease": b"x", "arch/": b"", "arch/clipperino.db.sig": b"x"}
        self.assertEqual(self.run_bundle_ok(ok), 0)
        for bad in ("etc/passwd", "rpm/evil.sh", "rpm/sub/x.rpm", "fedora/45/aarch64/x", "fedora/45/x86_64/x.rpm",
                    "fedora/abc/x86_64/repodata/x", "apt/sub/x", "../x", "rpm/../x"):
            with self.subTest(bad=bad):
                self.assertNotEqual(self.run_bundle_ok({**ok, bad: b"x"}), 0)
        self.assertNotEqual(self.run_bundle_ok(ok, links={"rpm/link.rpm": "/etc/passwd"}), 0)


# ---- the package trees ---------------------------------------------------------------------

UUID = "clipperino@djshiye.github.io"
SCHEMA = "org.gnome.shell.extensions.clipperino.gschema.xml"
ICON = "io.github.djshiye.Clipperino.svg"


class PackageTree(unittest.TestCase):
    """What the deb and the Arch package install is what the RPM installs, and what Elite installs
    for its own copy of Clipperino."""

    def tree(self, root: Path) -> set:
        return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}

    def test_install_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["sh", str(PKG / "install-tree.sh"), str(ROOT), tmp], check=True, cwd=ROOT)
            files = self.tree(Path(tmp))
            ext = f"usr/share/gnome-shell/extensions/{UUID}"
            for f in ("extension.js", "prefs.js", "metadata.json", "stylesheet.css", "lib/store.js",
                      "lib/indicator.js", "icons/clipperino-symbolic.svg"):
                self.assertIn(f"{ext}/{f}", files)
            # The schema is in the system folder, never inside the extension.
            self.assertIn(f"usr/share/glib-2.0/schemas/{SCHEMA}", files)
            self.assertFalse([f for f in files if f.startswith(f"{ext}/schemas") or f.endswith("gschemas.compiled")])
            self.assertIn(f"usr/share/icons/hicolor/scalable/apps/{ICON}", files)
            self.assertEqual({f for f in files if not f.startswith(ext)},
                             {f"usr/share/glib-2.0/schemas/{SCHEMA}", f"usr/share/icons/hicolor/scalable/apps/{ICON}"})
            for p in Path(tmp).rglob("*"):
                self.assertEqual(p.stat().st_mode & 0o777, 0o755 if p.is_dir() else 0o644, p)
            if shutil.which("glib-compile-schemas"):
                subprocess.run(["glib-compile-schemas", "--strict", "--dry-run", f"{tmp}/usr/share/glib-2.0/schemas"],
                               check=True)

    @unittest.skipUnless(shutil.which("dpkg-deb"), "needs dpkg-deb")
    def test_deb(self):
        ver = subprocess.run(["sh", str(PKG / "version.sh")], check=True, capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run(["sh", str(PKG / "deb/build-deb.sh"), ver, tmp], check=True, cwd=ROOT,
                                 capture_output=True, text=True).stdout.strip()
            self.assertEqual(Path(out).name, f"clipperino_{ver}-1_all.deb")
            field = lambda f: subprocess.run(["dpkg-deb", "-f", out, f], check=True, capture_output=True,
                                             text=True).stdout.strip()
            self.assertEqual(field("Package"), "clipperino")
            self.assertEqual(field("Architecture"), "all")
            # Old Elite carried these files: installing this package must take them over.
            self.assertEqual(field("Replaces"), "elite (<< 0.2.0~)")
            self.assertEqual(field("Breaks"), "elite (<< 0.2.0~)")
            self.assertIn("gnome-shell (>= 51~)", field("Depends"))
            listing = subprocess.run(["dpkg-deb", "-c", out], check=True, capture_output=True, text=True).stdout
            for p in (f"./usr/share/gnome-shell/extensions/{UUID}/extension.js", f"./usr/share/glib-2.0/schemas/{SCHEMA}",
                      f"./usr/share/icons/hicolor/scalable/apps/{ICON}", "./usr/share/keyrings/clipperino.asc",
                      "./usr/share/clipperino/apt/clipperino.sources", "./usr/share/clipperino/apt/clipperino.pref"):
                self.assertIn(p, listing)
            self.assertNotIn(f"{UUID}/schemas", listing)
            # xz members, so the signer can read the control file with Python alone.
            info = subprocess.run([PY, "-I", str(PKG / "repo_index.py"), "deb-info", out], check=True,
                                  capture_output=True, text=True).stdout.strip()
            self.assertEqual(info, f"clipperino {ver}-1")

    @unittest.skipUnless(shutil.which("rpmspec"), "needs rpmspec")
    def test_spec(self):
        def spec(query):
            return subprocess.run(["rpmspec", "-q", "--qf", query, "--srpm", str(PKG / "clipperino.spec")],
                                  check=True, cwd=ROOT, capture_output=True, text=True).stdout
        meta = json.loads((ROOT / "extension/metadata.json").read_text())
        self.assertEqual(spec("%{version}"), meta["version-name"])
        self.assertEqual(spec("%{name}"), "clipperino")
        text = (PKG / "clipperino.spec").read_text()
        self.assertEqual(re.search(r"%global min_shell (\d+)", text).group(1), min(meta["shell-version"]))
        self.assertEqual(meta["shell-version"], ["51"])
        self.assertIn("Conflicts:      elite < 0.2.0\n", text)
        self.assertIn("Obsoletes:      clipped < 1.1.0\n", text)
        self.assertIn("Provides:       clipped = %{version}-%{release}\n", text)
        # The schema is installed system-wide, never inside the extension; one install script for all packages.
        self.assertIn('sh packaging/install-tree.sh "$PWD" %{buildroot}', text)
        self.assertIn("test ! -e schemas", text)

    def test_the_other_packages_depend_on_gnome_51(self):
        self.assertIn("depends=('gnome-shell>=51' 'glib2' 'hicolor-icon-theme')", (PKG / "arch/PKGBUILD").read_text())
        self.assertIn("Depends: gnome-shell (>= 51~)", (PKG / "deb/control.in").read_text())

    def test_arch_packages_are_xz_for_the_signer(self):
        self.assertIn("PKGEXT=.pkg.tar.xz", (PKG / "arch/build-pkg.sh").read_text())
        wf = ROOT / ".github/workflows"
        for f in (PKG / "arch/build-pkg.sh", wf / "release.yml"):
            self.assertNotIn(".pkg.tar.zst", f.read_text(), f.name)


# ---- the files and workflows around it ----------------------------------------------------

class PublishingFiles(unittest.TestCase):
    def test_the_key_is_dinos(self):
        if not shutil.which("gpg"):
            self.skipTest("needs gpg")
        with tempfile.TemporaryDirectory() as home:
            out = subprocess.run(["gpg", "--batch", "--with-colons", "--import-options", "show-only", "--import",
                                  str(PKG / "RPM-GPG-KEY-clipperino")], env=dict(os.environ, GNUPGHOME=home),
                                 capture_output=True, text=True, check=True).stdout
        pubs = [ln for ln in out.splitlines() if ln.startswith("pub:")]
        self.assertEqual(len(pubs), 1)
        self.assertIn(f"fpr:::::::::{FPR}:", out)
        self.assertNotIn("PRIVATE KEY", (PKG / "RPM-GPG-KEY-clipperino").read_text())

    def test_the_fingerprint_is_the_same_everywhere(self):
        spaced = " ".join(FPR[i:i + 4] for i in range(0, 40, 4))
        self.assertEqual((ROOT / "docs/INSTALL.md").read_text().count(f"= {FPR} ]"), 3)
        self.assertIn(spaced, (ROOT / "docs/SIGNING.md").read_text())
        self.assertIn(spaced, (ROOT / "pages/index.html").read_text())
        self.assertEqual((ROOT / "pages/index.html").read_text().count(f"= {FPR} ]"), 3)

    def test_packages_carry_the_repository_and_key(self):
        repo = (PKG / "clipperino.repo").read_text()
        for line in ("baseurl=https://djshiye.github.io/clipperino/rpm/", "includepkgs=clipperino", "gpgcheck=1",
                     "repo_gpgcheck=1", "gpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-djshiye-clipperino"):
            self.assertIn(line + "\n", repo)
        spec = (PKG / "clipperino.spec").read_text()
        self.assertIn("packaging/%{name}.repo %{buildroot}%{_sysconfdir}/yum.repos.d/%{name}.repo", spec)
        # The key keeps the file name earlier versions of this package gave it.
        self.assertIn("packaging/RPM-GPG-KEY-%{name} %{buildroot}%{_sysconfdir}/pki/rpm-gpg/RPM-GPG-KEY-djshiye-%{name}", spec)
        # Plain %config: an old hand-added file is replaced (and saved), not left behind as .rpmnew.
        self.assertIn("%config %{_sysconfdir}/yum.repos.d/%{name}.repo\n", spec)
        sources = (PKG / "deb/clipperino.sources").read_text()
        self.assertIn("URIs: https://djshiye.github.io/clipperino/apt/\n", sources)
        self.assertIn("Signed-By: /usr/share/keyrings/clipperino.asc\n", sources)
        deb = (PKG / "deb/build-deb.sh").read_text()
        self.assertIn('packaging/RPM-GPG-KEY-clipperino "$root/usr/share/keyrings/clipperino.asc"', deb)
        self.assertIn("-Zxz", deb)  # the signer reads the control file with Python alone

    def test_the_addresses_existing_installs_use_keep_working(self):
        """The repository file the old package installed (and the README told people to add) has
        baseurl .../rpm/ and its key at .../RPM-GPG-KEY-djshiye: the site keeps serving both."""
        boot = (PKG / "clipperino-bootstrap.repo").read_text()
        self.assertIn("baseurl=https://djshiye.github.io/clipperino/rpm/\n", boot)
        self.assertIn("gpgkey=https://djshiye.github.io/clipperino/RPM-GPG-KEY-djshiye\n", boot)
        wf = (ROOT / ".github/workflows/repo.yml").read_text()
        self.assertIn("cp packaging/clipperino-bootstrap.repo site/clipperino.repo", wf)
        self.assertIn("cp packaging/RPM-GPG-KEY-clipperino site/RPM-GPG-KEY-djshiye", wf)
        self.assertIn("test -f site/fedora/45/x86_64/repodata/repomd.xml", wf)
        verify = (PKG / "verify-install.sh").read_text()
        for setup in ("new)", "existing)", "legacy)"):
            self.assertIn(setup, verify)
        self.assertIn("matrix:\n        setup: [new, existing, legacy]", wf)

    def test_workflows_pin_every_action_and_image(self):
        for f in (ROOT / ".github/workflows").glob("*.yml"):
            for line in f.read_text().splitlines():
                m = re.match(r"\s*(?:-\s*)?uses:\s*(\S+)", line)
                if m and not m.group(1).startswith("./"):
                    self.assertRegex(m.group(1), r"^[\w.-]+/[\w./-]+@(?:[0-9a-f]{40}|[0-9a-f]{64})$", f"{f.name}: {line}")
                m = re.match(r"\s*container:\s*(\S+)", line)
                if m:
                    self.assertRegex(m.group(1), r"^[\w./-]+(:[\w.-]+)?@sha256:[0-9a-f]{64}$", f"{f.name}: {line}")

    def test_the_targets_are_fedora_45_ubuntu_26_10_and_arch(self):
        rel = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertIn("container: fedora:45@", rel)
        self.assertIn("container: ubuntu:26.10@", rel)
        self.assertIn("container: archlinux@", rel)
        self.assertNotIn("fedora:44", rel + (ROOT / ".github/workflows/repo.yml").read_text())

    def test_no_workflow_holds_or_uses_a_signing_key(self):
        """The private key is never on GitHub: nothing in the repository reads a secret."""
        for f in (ROOT / ".github/workflows").glob("*.yml"):
            text = f.read_text()
            for bad in ("secrets.", "secrets: inherit", "RPM_SIGNING_KEY", "gpg --import", "--addsign", "rpmsign",
                        "--detach-sign", "--clearsign"):
                self.assertNotIn(bad, text, f"{f.name}: {bad}")

    def test_release_is_a_draft_with_provenance_and_the_names_the_signer_wants(self):
        rel = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertRegex(rel, r"on:\n  push:\n    tags: \[\"v\*\"\]\n  workflow_dispatch:")
        job = rel[rel.index("\n  release:\n"):]
        self.assertIn("needs: [gate, checks, rpm, deb, arch, all-ten]", job)
        self.assertIn("      id-token: write", job)
        self.assertIn("      attestations: write", job)
        self.assertNotIn("id-token", rel[:rel.index("\n  release:\n")])
        self.assertLess(job.index("- name: Fixed names and checksums"), job.index("- name: Build provenance"))
        self.assertLess(job.index("- name: Build provenance"), job.index("- name: Draft release"))
        self.assertIn("--draft", job)
        self.assertIn("--verify-tag", job)
        self.assertIn('git merge-base --is-ancestor "$GITHUB_SHA" origin/main', rel)
        sign = SIGN.read_text()
        for name in ASSETS:
            self.assertIn(f" {name}\n", job)       # the fixed name it is copied to
            self.assertIn(name, sign)
        for glob in ("out/*.rpm", "out/*.deb", "out/*.pkg.tar.xz"):
            self.assertIn(glob, job[job.index("- name: Build provenance"):job.index("- name: Draft release")])
        # SHA256SUMS goes up last: the signer starts when it sees it.
        self.assertGreater(job.index('gh release upload "$TAG" out/SHA256SUMS'), job.index('gh release create "$TAG"'))

    def test_signer_checks_provenance_before_signing(self):
        sign = SIGN.read_text()
        body = sign[sign.index("cmd_publish() {"):sign.index("\nnotify() {")]
        order = [body.index('check_on_main "$tag"'), body.index("gh release download"),
                 body.index('attested "$f"'), body.index("rpmsign --define")]
        self.assertEqual(order, sorted(order))
        self.assertIn('--cert-identity "https://github.com/$REPO/.github/workflows/release.yml@$ref"', sign)
        self.assertIn('--source-digest "$sha"', sign)
        self.assertIn("--deny-self-hosted-runners", sign)
        self.assertIn("REPO=djshiye/clipperino\n", sign)
        self.assertIn("SITE=https://djshiye.github.io/clipperino\n", sign)

    def test_repo_workflow_checks_before_it_publishes(self):
        wf = (ROOT / ".github/workflows/repo.yml").read_text()
        self.assertIn("workflow_dispatch:", wf)
        self.assertNotIn("\n  push:", wf)
        self.assertNotIn("workflow_call", wf)  # nothing hands it a secret
        self.assertIn("permissions: {}", wf)
        pub = wf[wf.index("\n  publish:\n"):wf.index("\n  verify:\n")]
        self.assertIn("needs: [apt, pacman]", pub)
        for check in ("refusing: links or devices", "refusing: unexpected paths", "rpmkeys --root",
                      "gpgv --keyring ./key.gpg site/apt/InRelease", "refusing: $EVR is older"):
            self.assertIn(check, pub)
        self.assertLess(pub.index("Never go back"), pub.index("upload-pages-artifact"))
        for job in ("apt", "pacman", "publish", "verify"):
            part = wf[wf.index(f"\n  {job}:\n"):]
            self.assertIn("if: github.repository == 'djshiye/clipperino' && github.ref == 'refs/heads/main'",
                          part[:part.index("steps:")])
        # Only the publish job may write to Pages.
        self.assertEqual(wf.count("pages: write"), 1)
        self.assertGreater(wf.index("pages: write"), wf.index("\n  publish:\n"))

    def test_ci_runs_these_tests_and_calls_no_secret(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertIn("workflow_call:", ci)
        self.assertIn("python3 -I -m unittest discover -s tests", ci)
        self.assertIn("node --test tests/*.test.mjs", ci)

    def test_version_is_one_number(self):
        ver = json.loads((ROOT / "extension/metadata.json").read_text())["version-name"]
        self.assertEqual(subprocess.run(["sh", str(PKG / "version.sh")], capture_output=True, text=True,
                                        check=True).stdout.strip(), ver)
        self.assertIn(f"## {ver} ", (ROOT / "CHANGELOG.md").read_text())
        self.assertIn(f"- {ver}-1\n", (PKG / "clipperino.spec").read_text())


class TagCommit(unittest.TestCase):
    """clipperino-sign finds the commit of a release tag, in SHA-1 and SHA-256 repositories."""

    def run_tag_commit(self, answers: dict[str, str]) -> subprocess.CompletedProcess:
        src = SIGN.read_text()
        start = src.index("tag_commit() {")
        func = src[start:src.index("\n}\n", start) + 3]
        with tempfile.TemporaryDirectory() as tmp:
            gh = Path(tmp, "gh")
            cases = "".join(f'    *"{k}"*) echo "{v}" ;;\n' for k, v in answers.items())
            gh.write_text('#!/bin/bash\ncase "$*" in\n' + cases + '    *) exit 1 ;;\nesac\n')
            gh.chmod(0o755)
            env = {"PATH": f"{tmp}:/usr/bin:/bin", "REPO": "djshiye/clipperino"}
            return subprocess.run(["bash", "-c", func + '\ntag_commit "$1"', "x", "v2.1.0"],
                                  env=env, capture_output=True, text=True, timeout=30, check=False)

    def test_sha256_commit(self):
        sha = "f240b651d07a82e833baa164c7c4b886e82def9f5c8a047be1f00a14a5798e4d"
        r = self.run_tag_commit({"git/ref/tags/v2.1.0": f"commit {sha}"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, sha))

    def test_annotated_tag(self):
        tag, sha = "a" * 64, "b" * 64
        r = self.run_tag_commit({"git/ref/tags/v2.1.0": f"tag {tag}", f"git/tags/{tag}": f"commit {sha}"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, sha))

    def test_sha1_commit(self):
        sha = "c" * 40
        r = self.run_tag_commit({"git/ref/tags/v2.1.0": f"commit {sha}"})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, sha))

    def test_bad_id_refused(self):
        r = self.run_tag_commit({"git/ref/tags/v2.1.0": "commit " + "d" * 50})
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
