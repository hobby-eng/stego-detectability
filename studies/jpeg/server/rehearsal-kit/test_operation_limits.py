"""Regressions for the operation scripts after AUD-023: the setup time of the Python environment. Synthetic inputs
and stub commands: no network, no GPU, no photographs."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule  # noqa: E402,F401
import test_operations as operations  # noqa: E402  (its helpers; as a module, so that its tests are not run again)

SERVER = operations.SERVER


def shell(script, directory, *args, timeout=60, **settings):
    """The end of a bash script with watch.sh's functions and a plain `say`; $1 is the folder."""
    return subprocess.run(["bash", "-c", f'source "{SERVER}/watch.sh"\nsay() {{ echo "$*"; }}\n{script}', "_",
                           str(directory), *map(str, args)], env=operations.stage_env(directory, **settings),
                          capture_output=True, text=True, timeout=timeout)


def stub(folder, name, body):
    """An executable shell script `name` in folder/bin."""
    path = Path(folder, "bin", name)
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"#!/bin/bash\n{body}\n")
    path.chmod(0o755)


class WatchdogTests(unittest.TestCase):
    def test_the_python_environment_is_made_within_the_setup_time(self):
        """AUD-023-BLD001: an installer that hangs is stopped when the setup time is spent; its log is named."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("wheels", "tmp", "work"):
                (root / name).mkdir()
            (root / "wheels/requirements.lock").write_text("")
            stub(root, "python3", 'case "$*" in *ensurepip*) exit 0 ;; esac\necho the installer began\nexec sleep 300')
            began = time.monotonic()
            done = shell('SETUP_LEFT=3\nlocked_python\necho "status $?, left $SETUP_LEFT"', directory, WATCH_GRACE="1",
                         SETUP_POLL="1", PATH=f"{root / 'bin'}:{operations.PATH}", PYTHON_WHEELHOUSE=str(root / "wheels"),
                         TMPDIR=str(root / "tmp"), WORK=str(root / "work"))
            self.assertLess(time.monotonic() - began, 30)
            self.assertIn("status 2, left 0\n", done.stdout, done.stdout + done.stderr)
            self.assertIn(f"see {root / 'work/python-env.log'}", done.stderr)
            self.assertIn("the installer began", (root / "work/python-env.log").read_text())
            self.assertEqual(list((root / "tmp").glob("stego-python.*")), [])


if __name__ == "__main__":
    from suite import main
    main()
