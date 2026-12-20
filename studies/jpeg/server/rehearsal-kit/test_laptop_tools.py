"""Regressions of the laptop tools (bounded and escaped replies of the pod and the provider), the provider's
addresses and the external control's source archives. Synthetic inputs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule  # noqa: F401

ESCAPES = "\x1b]0;TITLE\x07\x1b]52;c;ZWNobw==\x07\x1b[2J"


class LaptopToolTests(unittest.TestCase):
    """The laptop's tools read what a pod sends: bounded, and shown as visible text only."""

    @staticmethod
    def stub(folder, name, body):
        """An executable `name` on a private PATH that runs the Python `body`."""
        path = Path(folder) / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!{sys.executable} -I\n{body}")
        path.chmod(0o755)
        return path

    def environment(self, folder, **extra):
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "ALERT_CMD")}
        env.update(PATH=f"{Path(folder) / 'bin'}:{os.environ['PATH']}", **extra)
        return env

    def test_watch_pods_shows_remote_text_without_escapes_and_polls_every_pod(self):
        """AUD-020-SEC008 and FUN019: escape sequences and newlines arrive as visible text, and an alert
        command that reads its standard input reads nothing of the pods list."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            status = dict(stage="gpu", state="failed", reason=f"{ESCAPES}boom\nALERT|forged", updated=1, attempt=1, tries=3)
            # The first pod cannot be reached (an alert raised in the poll itself); the second reports a failure.
            self.stub(folder, "ssh", f"""import json, sys
sys.stdin.read()
with open({str(folder / 'ssh.log')!r}, "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
if "root@10.0.0.1" in sys.argv:
    sys.exit(255)
print(1000)
print("STATUS " + json.dumps({status!r}))
""")
            self.stub(folder, "alert", f"""import sys
with open({str(folder / 'alert.log')!r}, "a") as log:
    log.write(repr(sys.stdin.read()) + "\\n")
""")
            pods = folder / "pods"
            pods.write_text("first 10.0.0.1 22\nsecond 10.0.0.2 22\n")
            done = subprocess.run(["bash", str(server / "watch_pods.sh"), str(pods)], capture_output=True, timeout=120,
                                  env=self.environment(folder, ONCE="1", ALERT_CMD=str(folder / "bin/alert"),
                                                       ALERT_LOG=str(folder / "alerts.log"), KEY=str(folder / "key"),
                                                       UNREACHABLE_MINUTES="0"))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(len((folder / "ssh.log").read_text().splitlines()), 2, "every pod is polled")
            alerts = (folder / "alert.log").read_text().splitlines()
            self.assertGreaterEqual(len(alerts), 2)
            self.assertEqual(set(alerts), {"''"}, "the alert command read nothing on its standard input")
            for shown in (done.stdout, (folder / "alerts.log").read_bytes()):
                self.assertNotIn(b"\x1b", shown)
                self.assertNotIn(b"\x07\x1b", shown)
                self.assertNotIn(b"\nALERT|forged", shown)
            self.assertIn(b"\\x1b", (folder / "alerts.log").read_bytes())

    def test_watch_pods_refuses_an_oversized_snapshot(self):
        """AUD-021-SEC003: a snapshot past the limit is refused with an alert, not held whole."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.stub(folder, "ssh", """import sys
sys.stdin.read()
sys.stdout.write("1000\\n" + "#" * (3 << 20))
""")
            pods = folder / "pods"
            pods.write_text("first 10.0.0.1 22\n")
            done = subprocess.run(["bash", str(server / "watch_pods.sh"), str(pods)], capture_output=True, timeout=120,
                                  env=self.environment(folder, ONCE="1", ALERT_LOG=str(folder / "alerts.log"),
                                                       KEY=str(folder / "key")))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(b"larger than 1048576 bytes", (folder / "alerts.log").read_bytes())

    def test_fetch_loop_shows_only_known_stage_states(self):
        """AUD-021-SEC002 and SEC003: an unknown or oversized state from the pod is not printed."""
        server = Path(__file__).resolve().parent.parent
        for reply, word in ((json.dumps(dict(state=ESCAPES + "\nexit")) + "\n\n\n\n\n", "unknown"),
                            ("x" * (300 << 10), "oversized")):
            with self.subTest(word), TemporaryDirectory() as directory:
                folder = Path(directory)
                self.stub(folder, "ssh", f"import sys\nsys.stdout.write({reply!r})\n")
                done = subprocess.run(["timeout", "-k", "1", "4", "bash", str(server / "fetch_loop.sh"), "gpu", "full",
                                       "10.0.0.1", "22"], capture_output=True,
                                      env=self.environment(folder, RETRY_MINUTES="0", KEY=str(folder / "key")))
                self.assertIn(f"stage state: {word}".encode(), done.stdout)
                self.assertNotIn(b"\x1b", done.stdout + done.stderr)

    def test_fetch_results_refuses_a_long_pod_reply(self):
        """AUD-021-SEC003: the archive receipt read from the pod is at most 256 bytes."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.stub(folder, "ssh", "import sys\nsys.stdout.write('a' * 4096)\n")
            done = subprocess.run(["bash", str(server / "fetch_results.sh"), "10.0.0.1", "22", "confirm-diagnostics"],
                                  capture_output=True, text=True, timeout=60,
                                  env=self.environment(folder, RESULTS=str(folder / "results"), KEY=str(folder / "key")))
            self.assertEqual(done.returncode, 1)
            self.assertIn("longer than 256 bytes", done.stderr)

    def test_fetch_results_shows_the_pods_errors_as_printable_text(self):
        """AUD-021-SEC002: what the pod writes to standard error reaches the terminal without escape sequences."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.stub(folder, "ssh", "import sys\nsys.stderr.write('cat: \\x1b]0;PWNED\\x07\\x1b[2Jgone\\n')\nsys.exit(1)\n")
            done = subprocess.run(["bash", str(server / "fetch_results.sh"), "10.0.0.1", "22", "confirm-diagnostics"],
                                  capture_output=True, timeout=60,
                                  env=self.environment(folder, RESULTS=str(folder / "results"), KEY=str(folder / "key")))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(b"cat: ]0;PWNED[2Jgone", done.stderr)
        self.assertNotIn(b"\x1b", done.stderr + done.stdout)
        self.assertNotIn(b"\x07", done.stderr + done.stdout)


class ProviderTests(unittest.TestCase):
    def test_the_vast_stop_sends_its_key_on_standard_input_and_installs_nothing(self):
        """AUD-021-BLD002: the stop is one curl request; the instance key reaches curl on its standard input,
        never on a command line nor in a file; nothing is installed; only "success": true counts."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bin_dir, log = root / "bin", root / "calls.log"
            bin_dir.mkdir()
            for tool in ("pip", "pip3", "pipx", "vastai", "uv"):
                (bin_dir / tool).write_text(f"#!/bin/sh\necho {tool} >> '{log}'\nexit 1\n")
                (bin_dir / tool).chmod(0o755)
            # The stand-in curl records its arguments and the headers it reads from its standard input,
            # and answers as the provider would.
            (bin_dir / "curl").write_text(
                "#!/bin/sh\n"
                f"printf 'argv %s\\n' \"$*\" >> '{log}'\n"
                f"case \" $* \" in *' @- '*) sed 's/^/stdin /' >> '{log}';; esac\n"
                "printf '%s' \"$ANSWER\"\n")
            (bin_dir / "curl").chmod(0o755)
            stop = 'source ./provider.sh && stop_machine; echo "status $?"'
            base = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", PROVIDER="vast", CONTAINER_ID="4242",
                        CONTAINER_API_KEY="secret-instance-key", TMPDIR=str(root / "tmp"))
            (root / "tmp").mkdir()
            accepted = subprocess.run(["bash", "-c", stop], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
                                      env=dict(base, ANSWER='{"success": true}'), timeout=60)
            refused = subprocess.run(["bash", "-c", stop], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
                                     env=dict(base, ANSWER='{"success": false, "msg": "no"}'), timeout=60)
            calls = log.read_text().splitlines()
            left = list((root / "tmp").iterdir())
        self.assertIn("status 0", accepted.stdout)
        self.assertIn("status 1", refused.stdout)
        self.assertFalse({"pip", "pip3", "pipx", "vastai", "uv"} & set(calls))
        arguments = [line for line in calls if line.startswith("argv ")]
        self.assertEqual(len(arguments), 2)
        self.assertTrue(all("secret-instance-key" not in line and "/api/v0/instances/4242/" in line for line in arguments))
        self.assertEqual(calls.count("stdin Authorization: Bearer secret-instance-key"), 2)
        self.assertEqual(left, [])


class ControlSourceTests(unittest.TestCase):
    def test_archive_members_are_bounded_before_they_are_read(self):
        """AUD-020-SEC009: a BOSSbase member whose compressed data is larger than its declared size could need is
        refused before it is inflated, and a BOWS2 pax header over 64 KiB before tarfile reads it."""
        import gzip
        import struct
        import zipfile
        import zlib

        import control

        with TemporaryDirectory() as directory:
            raw = Path(directory)
            packed = zlib.compressobj(9, zlib.DEFLATED, -15)
            data = packed.compress(bytes(4 << 20)) + packed.flush()
            name = b"BOSSbase_1.01/1.pgm"
            local = struct.pack("<4sHHHHHIIIHH", b"PK\x03\x04", 20, 0, 8, 0, 0, 0, len(data), 1000, len(name), 0) + name
            central = struct.pack("<4sHHHHHHIIIHHHHHII", b"PK\x01\x02", 20, 20, 0, 8, 0, 0, 0, len(data), 1000,
                                  len(name), 0, 0, 0, 0, 0, 0) + name
            end = struct.pack("<4sHHHHIIH", b"PK\x05\x06", 0, 0, 1, 1, len(central), len(local) + len(data), 0)
            (raw / "boss.zip").write_bytes(local + data + central + end)
            with zipfile.ZipFile(raw / "boss.zip") as z, self.assertRaisesRegex(ValueError, "compressed bytes for 1000"):
                control.zip_member(z, name.decode())

            def header(member, kind, size):
                h = bytearray(512)
                h[:len(member)] = member
                h[100:108], h[124:136], h[136:148] = b"0000644\0", b"%011o\0" % size, b"%011o\0" % 0
                h[156:157], h[257:265], h[148:156] = kind, b"ustar\x0000", b" " * 8
                h[148:156] = b"%06o\0 " % sum(h)
                return bytes(h)
            with gzip.open(raw / "bows.tar.gz", "wb") as stream:
                stream.write(header(b"PaxHeaders/x", b"x", 1 << 17) + bytes(1 << 17))
            with self.assertRaisesRegex(ValueError, "extended header of 131072 bytes"):
                control.checked_tar(str(raw / "bows.tar.gz"))
            # A directory header whose size would hide the headers behind it from the walk, while tarfile reads
            # them, is refused too.
            with gzip.open(raw / "dir.tar.gz", "wb") as stream:
                stream.write(header(b"bows2/", b"5", 1 << 20) + header(b"PaxHeaders/y", b"x", 1 << 17) + bytes(1 << 17))
            with self.assertRaisesRegex(ValueError, "which tarfile does not skip"):
                control.checked_tar(str(raw / "dir.tar.gz"))

    def test_a_first_download_takes_every_byte_from_the_source(self):
        """AUD-020-SEC009: a partial file found before the first download is set aside, not resumed."""
        import control

        with TemporaryDirectory() as directory:
            raw = Path(directory) / "raw"
            raw.mkdir()
            (raw / "bows2.tar").write_bytes(b"plant")
            calls = []

            def curl(command, check):
                calls.append(os.path.exists(command[command.index("-o") + 1]))
                Path(command[command.index("-o") + 1]).write_bytes(b"0123456789")
                return Mock(returncode=0)
            with patch.object(control, "SOURCES", {"bows2.tar": ("https://example.test/bows2.tar", 10)}), \
                    patch("control.subprocess.run", side_effect=curl), patch("workdone.tick"), \
                    self.assertRaises(FileNotFoundError):
                control.fetch(Mock(data=directory))
            self.assertEqual(calls, [False])
            self.assertEqual((raw / "bows2.tar.unverified").read_bytes(), b"plant")
            record = json.loads((Path(directory) / "sources.json").read_text())
            self.assertEqual(record["bows2.tar"]["sha256"], hashlib.sha256(b"0123456789").hexdigest())

    def test_an_oversized_source_image_is_refused_before_it_is_read(self):
        """AUD-020-SEC009: a member declaring more than a 512 x 512 PGM is never read."""
        import zipfile
        import control

        with TemporaryDirectory() as directory:
            raw = Path(directory) / "raw"
            raw.mkdir()
            with zipfile.ZipFile(raw / "BOSSbase_1.01.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("BOSSbase_1.01/1.pgm", b"P5\n512 512\n255\n" + bytes(512 * 512))
                z.writestr("BOSSbase_1.01/2.pgm", bytes(control.PGM_LIMIT + 1))
            images = {"boss": ["BOSSbase_1.01/1.pgm", "BOSSbase_1.01/2.pgm"], "bows": []}
            stream = control.source_images(directory, images, set())
            key, data = next(stream)
            self.assertEqual(len(data), 512 * 512 + 15)
            with self.assertRaisesRegex(ValueError, "more than a 512 x 512 PGM"):
                next(stream)
            stream.close()



    def test_the_control_states_and_applies_its_high_load_criterion(self):
        """AUD-021-DOC002: "both reliably catch the high-load case" is a test P_E of at most 0.20 at quality
        75 and 0.35 at quality 95 for each network (provisional); the report states it and the success line
        follows it."""
        from argparse import Namespace
        import control

        n = 100
        expected = [f"boss:{k}" for k in range(n)]
        index = dict(order=expected, parts=["test"] * n, rehearsal=True, boss_split=[0, 0, n])
        pe_of = {("efficientnet_b4", 75): 0.15, ("srnet-jin", 75): 0.10,
                 ("efficientnet_b4", 95): 0.30, ("srnet-jin", 95): 0.40}

        def scores(path, photos):
            model, qf = next(key for key in pe_of if f"control-{key[0]}-q{key[1]}" in str(path))
            hidden = round(2 * pe_of[(model, qf)] * n)  # stego scored as covers: P_E = hidden / (2 n)
            return np.zeros(n), np.r_[np.zeros(hidden), np.ones(n - hidden)]

        with TemporaryDirectory() as directory:
            # A fresh record per call, as implementation() gives: feature_recipe() deletes its "lock".
            def trainer(*packages):
                return {"lock": "", "source": {}, "packages": {}}
            for (model, qf) in pe_of:
                run = Path(directory) / f"control-{model}-q{qf}"
                run.mkdir()
                record = dict(qf=qf, args=dict(model=model, pretrained=True, color=model == "efficientnet_b4", init=None),
                              start_sha256="start", prepared_identity="prepared", cohort_counts={"test": n},
                              rehearsal=False, trainer=trainer(), history=[dict(val_pe=0.3)], val_pe=0.3,
                              epochs_run=5, stopped="converged")
                (run / "results.json").write_text(json.dumps(record))
            a = Namespace(data=directory, runs=directory)
            with (patch("control.load_index", return_value=index), patch("control.receipt_holds", return_value=True),
                  patch("control.implementation", side_effect=trainer), patch("control.control_start", return_value="start"),
                  patch("control.prepared_identity", return_value="prepared"),
                  patch("control.ordered_control_scores", side_effect=scores)):
                with self.assertRaises(SystemExit):
                    control.evaluate(a)
            result = json.loads((Path(directory) / "control.json").read_text())
            report = (Path(directory) / "control.md").read_text()
        self.assertEqual(result["reliable_pe"], {"75": 0.2, "95": 0.35})
        self.assertTrue(result["qualities"]["75"]["both_reliable"])
        self.assertFalse(result["qualities"]["95"]["both_reliable"])
        self.assertFalse(result["success"])
        self.assertIn("test P_E at most 0.2, provisional", report)
        self.assertIn("Success criterion (both learn, both reliable at the high load, every quality): NOT MET", report)


if __name__ == "__main__":
    from suite import main
    main()
