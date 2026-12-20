"""AUD-022 decision probe p06 (variant of AUD-021-FUN006): writers of sealed development records other than
admit.py and screen.py.

(a) seal.py write: the test is opened (or the seal recorded) while the seal is being built, as a concurrent
    confirmation or operator would; is dev-seal.json replaced?
(b) seal.py write with RECORDED-dev present from the start.
(c) null_net.py with the test opened and the seal recorded before it starts: is null-net-FAMILY.json replaced?
Run: python -IB run_probe.py SERVER_DIR"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import mock

SERVER = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SERVER))
sys.path.insert(0, str(SERVER / "rehearsal-kit"))
import seal  # noqa: E402


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


with tempfile.TemporaryDirectory() as volume:
    work = Path(volume) / "real-stego"
    work.mkdir()
    sealed = work / "dev-seal.json"
    sealed.write_text(json.dumps(dict(version=3, plan=["cpu|m1ju-full|0.01"], files={}, scores={})) + "\n")
    before = digest(sealed)

    def build_while_opened(path, *args, **kwargs):
        (Path(path) / "test-opened").write_text(hashlib.sha256(sealed.read_bytes()).hexdigest() + "\n")
        return dict(version=3, plan=["cpu|m1ju-full|0.01"], files={"admit-dev.json": "changed"}, scores={})
    with mock.patch.dict(os.environ, VOLUME=volume), mock.patch.object(seal, "build", build_while_opened), \
            mock.patch.object(sys, "argv", ["seal.py", "write", "--work", str(work)]), mock.patch("sys.stdout"):
        try:
            seal.main()
            outcome = "exit 0"
        except SystemExit as error:
            outcome = f"exit {error.code}"
    print(f"(a) opened during the build: seal.py write {outcome}; dev-seal.json {before} -> {digest(sealed)}; "
          f"test-opened names {(work / 'test-opened').read_text()[:12]}")
    (work / "test-opened").unlink()
    (Path(volume) / "RECORDED-dev").write_text(hashlib.sha256(sealed.read_bytes()).hexdigest() + "\n")
    before = digest(sealed)

    def build_other(path, *args, **kwargs):
        return dict(version=3, plan=["cpu|m1ju-full|0.01"], files={"secondary-A.json": "rewritten"}, scores={})
    with mock.patch.dict(os.environ, VOLUME=volume), mock.patch.object(seal, "build", build_other), \
            mock.patch.object(sys, "argv", ["seal.py", "write", "--work", str(work)]), mock.patch("sys.stdout"):
        try:
            seal.main()
            outcome = "exit 0"
        except SystemExit as error:
            outcome = f"exit {error.code}"
    print(f"(b) RECORDED-dev present at the start: seal.py write {outcome}; dev-seal.json {before} -> {digest(sealed)}; "
          f"RECORDED-dev names {(Path(volume) / 'RECORDED-dev').read_text()[:12]}")

from test_decision_rules import null_work  # noqa: E402

FAMILY, TWIN = "m2ju-grow1_binary", "nm2ju-grow1_binary-0.02"
with tempfile.TemporaryDirectory() as volume:
    work = Path(volume) / "real-stego"
    work.mkdir()
    null_work(str(work), FAMILY, TWIN, 20, 0)
    (work / "families.json").write_text(json.dumps([dict(name=FAMILY, mode=2, null_twin=TWIN, profile="grow1,coder=binary")]))
    record = work / f"null-net-{FAMILY}.json"
    record.write_text('{"sealed": true}\n')
    (work / "test-opened").write_text("x\n")
    (Path(volume) / "RECORDED-dev").write_text("x\n")
    env = dict(os.environ, VOLUME=volume)
    done = subprocess.run([sys.executable, "-IB", str(SERVER / "null_net.py"), "--work", str(work), "--family", FAMILY],
                          capture_output=True, text=True, env=env)
    print(f"(c) null_net.py after the opening: exit {done.returncode}; null-net record replaced: "
          f"{record.read_text() != chr(123) + chr(34) + 'sealed' + chr(34) + ': true}' + chr(10)}")
