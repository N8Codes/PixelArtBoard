# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Promises the README makes about the code, held by tests: the shortcut tables are the in-app Help (F1), and the
app opens no network connection."""
import ast
import os
import re
import unittest

from pixelartboard.ui import keys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NETWORK = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "poplib", "imaplib", "xmlrpc", "asyncio",
           "webbrowser", "subprocess", "telnetlib", "socketserver"}


def readme_shortcuts() -> list[tuple[str, str, str]]:
    """(group, keys, action) for every table row under '## Shortcuts', in order."""
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
        section = fh.read().split("\n## Shortcuts\n", 1)[1].split("\n## ", 1)[0]
    rows, group = [], None
    for line in section.splitlines():
        head = re.fullmatch(r"\*\*(.+)\*\*", line.strip())
        if head:
            group = head.group(1)
        elif line.startswith("| ") and not line.startswith(("| Keys |", "|---")):
            k, action = (c.strip() for c in line.strip().strip("|").split(" | ", 1))
            rows.append((group, k, action))
    return rows


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s)


class ReadmeShortcutsAreTheHelpWindow(unittest.TestCase):
    def test_same_rows_in_the_same_order_on_every_platform(self):
        """The keymap is built per platform at import, so it is checked as macOS and as Linux build it (CI runs on
        both; a row labelled differently on Linux failed only there)."""
        import importlib
        import sys
        real = sys.platform
        try:
            for platform in ("darwin", "linux"):
                sys.platform = platform
                km = importlib.reload(keys)
                app = [(group, squash(k), text) for _a, _s, k, text, group in km.KEYMAP if k]
                app += [("Mouse", k, t) for k, t in km.MOUSE_HELP]
                self.assertEqual([(g, squash(k), t) for g, k, t in readme_shortcuts()], app, platform)
        finally:
            sys.platform = real
            importlib.reload(keys)


class NoNetwork(unittest.TestCase):
    def test_the_package_imports_no_network_module(self):
        found = []
        for d, _dirs, files in os.walk(os.path.join(ROOT, "pixelartboard")):
            for n in files:
                if n.endswith(".py"):
                    with open(os.path.join(d, n), encoding="utf-8") as fh:
                        tree = ast.parse(fh.read())
                    for node in ast.walk(tree):
                        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                            [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
                        found += [(n, m) for m in names if m.split(".")[0] in NETWORK]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
