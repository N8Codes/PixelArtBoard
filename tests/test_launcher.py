# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The ./pab launcher and the python3 -m pixelartboard entry point.

The launcher tests run the real pab script from a scratch copy of the checkout whose package is a stand-in that
prints where it was imported from. So they show which folder pab put on the import path, even where the real
package is also installed (an editable install in a venv or in CI)."""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from pixelartboard import NOTICE
from pixelartboard import __main__ as entry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAND_IN = ("import os, sys\ndef main():\n"
            "    print('STAND-IN ' + os.path.dirname(os.path.abspath(__file__)))\n    return 0\n")


@unittest.skipUnless(os.name == "posix" and os.path.exists("/bin/sh"), "pab is a POSIX shell script")
class Launcher(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.checkout = os.path.join(self.tmp, "checkout")
        os.makedirs(os.path.join(self.checkout, "pixelartboard"))
        shutil.copy2(os.path.join(ROOT, "pab"), self.checkout)
        with open(os.path.join(self.checkout, "pixelartboard", "__init__.py"), "w") as fh:
            fh.write("")
        with open(os.path.join(self.checkout, "pixelartboard", "__main__.py"), "w") as fh:
            fh.write(STAND_IN)
        self.bin = os.path.join(self.tmp, "bin")
        os.mkdir(self.bin)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_pab(self, pab, cwd, python=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        if python:
            env["PYTHON"] = sys.executable
        else:  # let pab search: put this interpreter first on PATH under the name pab looks for
            name = f"python3.{sys.version_info.minor}"
            os.symlink(sys.executable, os.path.join(self.bin, name))
            env["PATH"] = self.bin + os.pathsep + "/usr/bin:/bin"
        return subprocess.run(["/bin/sh", pab], cwd=cwd, env=env,
                              capture_output=True, text=True, timeout=120)

    def test_the_checkout_is_found_through_a_chain_of_symlinks(self):
        os.symlink(os.path.join(self.checkout, "pab"), os.path.join(self.bin, "pab2"))
        os.symlink("pab2", os.path.join(self.bin, "pab"))  # relative, and itself a link to a link
        r = self.run_pab(os.path.join(self.bin, "pab"), cwd="/")
        self.assertEqual(r.stdout.strip(), "STAND-IN " + os.path.join(self.checkout, "pixelartboard"), r.stderr)

    def test_files_in_the_starting_folder_are_never_imported(self):
        untrusted = os.path.join(self.tmp, "untrusted")
        os.mkdir(untrusted)
        marker = os.path.join(self.tmp, "MARKER")
        for mod in ("tkinter", "os", "json", "pixelartboard"):  # pixelartboard: a folder-local package
            body = f"open({marker!r}, 'a').write({mod!r} + '\\n')\n"
            if mod == "pixelartboard":
                os.mkdir(os.path.join(untrusted, mod))
                path = os.path.join(untrusted, mod, "__init__.py")
            else:
                path = os.path.join(untrusted, mod + ".py")
            with open(path, "w") as fh:
                fh.write(body)
        r = self.run_pab(os.path.join(self.checkout, "pab"), cwd=untrusted, python=False)  # the probe loop runs
        self.assertIn("STAND-IN", r.stdout, r.stderr)
        if os.path.exists(marker):
            with open(marker) as fh:
                self.fail("imported from the starting folder: " + fh.read())


class EntryPoint(unittest.TestCase):
    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = entry.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_version_and_help_need_no_window(self):
        self.assertEqual(self.call("--version"), (0, NOTICE + "\n", ""))
        code, out, _ = self.call("-h")
        self.assertEqual(code, 0)
        self.assertIn("usage:", out)

    def test_only_missing_paths_is_exit_2_and_names_them(self):
        code, _, err = self.call("/nope/a.png", "/nope/b.png")
        self.assertEqual(code, 2)
        self.assertIn("/nope/a.png, /nope/b.png", err)


if __name__ == "__main__":
    unittest.main()
