#!/usr/bin/env python3
"""Add the rows of a release to versions.tsv, from the SHA256SUMS file of that release.

Usage: add-release.py VERSION SHA256SUMS [--default]

Reads the lines `SUM  NAME` (or `SUM *NAME`) for the Rattle packages, and appends one row for
each of Linux and Windows. It refuses a release that is in the table already, a name that is not
a package of Rattle, and a sum that is not 64 hexadecimal digits. If a package lies beside the
SHA256SUMS file, its sha256 is computed and must equal the line; its size is written in the row.
Check the sums against the release notes before you commit. --default also makes the release the
default `version` of the action.
"""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LINUX = ("rattle-x86_64-linux.tar.xz", "rattle-x86_64-linux.tar.gz")
WINDOWS = "rattle-x86_64-windows.zip"


def die(text):
    print("add-release: " + text, file=sys.stderr)
    sys.exit(1)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main(argv):
    args = [a for a in argv[1:] if a != "--default"]
    make_default = "--default" in argv[1:]
    if len(args) != 2:
        die("usage: add-release.py VERSION SHA256SUMS [--default]")
    version, sums = args
    version = version[1:] if version.startswith("v") else version
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?", version):
        die("%r is not a release name like 0.1.0-preview.2" % version)
    table = os.path.join(ROOT, "versions.tsv")
    with open(table, encoding="utf-8") as f:
        old = f.read()
    if any(line.split("\t")[0] == version for line in old.splitlines() if line and not line.startswith("#")):
        die("%s is in versions.tsv already" % version)
    found = {}
    with open(sums, encoding="utf-8") as f:
        for line in f:
            m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(\S+)\s*", line)
            if m and m.group(2) in LINUX + (WINDOWS,):
                found[m.group(2)] = m.group(1).lower()
    linux = [n for n in LINUX if n in found]
    if len(linux) != 1:
        die("SHA256SUMS must list exactly one of %s (it lists %d)" % (" or ".join(LINUX), len(linux)))
    if WINDOWS not in found:
        die("SHA256SUMS does not list %s" % WINDOWS)
    rows = []
    for platform, name in (("linux", linux[0]), ("windows", WINDOWS)):
        size = "-"
        beside = os.path.join(os.path.dirname(os.path.abspath(sums)), name)
        if os.path.exists(beside):
            if sha(beside) != found[name]:
                die("%s beside SHA256SUMS does not have the sum that the file lists" % name)
            size = str(os.path.getsize(beside))
        rows.append("\t".join((version, platform, name, found[name], size)))
    with open(table, "a", encoding="utf-8", newline="\n") as f:
        if not old.endswith("\n"):
            f.write("\n")
        f.write("\n".join(rows) + "\n")
    print("\n".join(rows))
    if make_default:
        action = os.path.join(ROOT, "action.yml")
        with open(action, encoding="utf-8") as f:
            text = f.read()
        new = re.sub(r"(  version:\n    description: .*\n    default: )\S+", r"\g<1>" + version, text, count=1)
        if new == text:
            die("could not find the default version in action.yml")
        with open(action, "w", encoding="utf-8", newline="\n") as f:
            f.write(new)
        print("default version is now " + version)


if __name__ == "__main__":
    main(sys.argv)
