#!/usr/bin/env python3
"""Turn the output of `cargo-rattle prove` into a job summary and annotations.

Usage: summary.py LOGFILE EXIT_STATUS SECONDS

LOGFILE holds what `cargo-rattle prove` printed on both streams. The summary goes to the file that
$GITHUB_STEP_SUMMARY names, or to standard output if that is not set. Annotations (`::error ...`)
go to standard output, where the runner reads them. The exit status is 0 for a proof and 1 for
anything else, so that a log that says nothing can never be read as a proof.

The text that `prove` prints is read as it is printed by the releases that this action knows.
Nothing here is needed for a proof: if a line is not found, the summary shows the log itself.
"""
import os
import re
import sys

# From 0.1.0 on the line names the target after the time: ` for x86_64-linux`.
PROVED = re.compile(r"^\s*Proved (.+?) \((\d+) steps?, ([0-9.]+)s\)(?: for [a-z0-9_-]+)?\s*$", re.M)
ERROR_HEAD = re.compile(r"^error(?:\[[^\]\n]*\])?: (.*)$")
PLACE = re.compile(r"^\s*--> (.+?):(\d+):(\d+)\s*$")
GOALS_HEAD = re.compile(r"^`(.+)` has goals that (proofs/ doesn't answer|its tactic doesn't prove)$")
GOAL = re.compile(r"^\s*goal (\S+?)(?:, line (\d+))? : (.*)$")
FAILS = re.compile(r"^\s*-- The hypotheses hold, and the goal fails")
CONT = re.compile(r"^\s*-- (=.*)$")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
MAX_LOG = 24000


def blocks(text):
    """The `error` blocks of the log, each a list of lines that ends at an empty line."""
    out, block = [], None
    for line in text.splitlines():
        if block is not None:
            if line.strip() == "":
                out.append(block)
                block = None
            else:
                block.append(line)
        elif ERROR_HEAD.match(line):
            block = [line]
    if block is not None:
        out.append(block)
    return out


def counterexample(lines):
    """The values after `The hypotheses hold, and the goal fails`, as `a = 1, b = 2`, or None."""
    for i, line in enumerate(lines):
        if not FAILS.match(line):
            continue
        text = line
        for more in lines[i + 1:]:
            m = CONT.match(more)
            if not m:
                break
            text += " " + m.group(1)
        found = re.search(r"\bat (`.+)$", text)
        if not found:
            return None
        values = found.group(1)
        values = re.sub(r"`?known\.args\.", "`", values)
        values = values.replace("`", "")
        values = re.sub(r"\s+", " ", values).strip()
        return values or None
    return None


def refusal(block):
    """What one error block says: function, place, goals and the counterexample."""
    head = ERROR_HEAD.match(block[0]).group(1)
    info = {"head": head, "function": None, "how": None, "file": None, "line": None, "goals": [],
            "counterexample": counterexample(block), "lines": block}
    goals_head = GOALS_HEAD.match(head)
    if goals_head:
        info["function"], info["how"] = goals_head.group(1), goals_head.group(2)
    for line in block[1:4]:
        m = PLACE.match(line)
        if m:
            info["file"], info["line"] = m.group(1), int(m.group(2))
            break
    for line in block:
        m = GOAL.match(line)
        if m:
            info["goals"].append({"name": m.group(1), "line": int(m.group(2)) if m.group(2) else None,
                                  "text": m.group(3)})
    return info


def escape(text, prop=False):
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if prop:
        text = text.replace(":", "%3A").replace(",", "%2C")
    return text


def annotate(info):
    """One `::error` line for a refused block, on the line of its first goal if it has one."""
    first = info["goals"][0] if info["goals"] else None
    if first:
        what = "goal %s of `%s`: %s" % (first["name"], info["function"], first["text"])
        if info["counterexample"]:
            what += " (counterexample: %s)" % info["counterexample"]
    else:
        what = info["head"]
    place = ""
    if info["file"]:
        line = (first["line"] if first and first["line"] else info["line"]) or 1
        place = ",file=%s,line=%d" % (escape(info["file"], True), line)
    print("::error title=Rattle refused%s::%s" % (place, escape(what)))


def fence(text):
    """A code fence that the text cannot close."""
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return "%s\n%s\n%s" % (ticks, text.rstrip("\n"), ticks)


def tail(text):
    if len(text) <= MAX_LOG:
        return text
    return "... (the first %d characters are left out)\n%s" % (len(text) - MAX_LOG, text[-MAX_LOG:])


def summary(log, status, seconds, compiler):
    text = ANSI.sub("", log)
    lines = []
    proved = PROVED.search(text)
    if status == 0 and proved:
        what, steps, took = proved.groups()
        lines.append("## Rattle: proved")
        lines.append("")
        lines.append("| | |")
        lines.append("|---|---|")
        lines.append("| Proved | %s |" % what)
        lines.append("| Steps | %s |" % steps)
        lines.append("| Time | %s s for the proof, %s s for the step |" % (took, seconds))
        if compiler:
            lines.append("| Compiler | %s |" % compiler)
        lines.append("")
        lines.append("A proof says that the code meets its contracts, if the checker is right. "
                     "It says nothing about whether the contracts say enough: read them.")
        return "\n".join(lines) + "\n", True

    found = [refusal(b) for b in blocks(text)]
    goals = [g for f in found for g in f["goals"]]
    lines.append("## Rattle: refused" if found else "## Rattle: not proved")
    lines.append("")
    for f in found:
        if f["counterexample"]:
            lines.append("**Counterexample:** %s" % f["counterexample"])
            lines.append("")
            break
    for f in found:
        if f["function"]:
            where = "`%s`" % f["function"]
            if f["file"]:
                where += " (%s:%d)" % (f["file"], f["line"])
            lines.append("Function %s: %s" % (where, f["how"].replace("proofs/ doesn't answer",
                         "goals that nothing in proofs/ answers").replace("its tactic doesn't prove",
                         "goals that its tactic does not prove")))
            lines.append("")
            for g in f["goals"]:
                lines.append("- goal `%s`%s: `%s`" % (g["name"], " (line %d)" % g["line"] if g["line"] else "", g["text"]))
            lines.append("")
            if not f["counterexample"]:
                lines.append("No counterexample was found. The goal may be true and the tactic too weak.")
                lines.append("")
    if not found:
        lines.append("`cargo-rattle prove` ended with exit status %d and did not say `Proved`." % status
                     if status == 0 else "`cargo-rattle prove` ended with exit status %d." % status)
        lines.append("")
        said = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith(" ")]
        if said:
            lines.append("What it said last: `%s`" % said[-1][:300].replace("`", "'"))
            lines.append("")
    elif not goals:
        for f in found[:3]:
            lines.append("Error: %s" % f["head"])
        lines.append("")
    meta = []
    if compiler:
        meta.append("Compiler: %s." % compiler)
    meta.append("Exit status %d after %s s." % (status, seconds))
    lines.append(" ".join(meta))
    lines.append("")
    lines.append("<details><summary>What <code>cargo-rattle prove</code> printed</summary>")
    lines.append("")
    lines.append(fence(tail(text)))
    lines.append("")
    lines.append("</details>")
    marked = [f for f in found if f["goals"] or f["file"]] or found[-1:]
    for f in marked:
        annotate(f)
    return "\n".join(lines) + "\n", False


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) != 4:
        print("usage: summary.py LOGFILE EXIT_STATUS SECONDS", file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8", errors="replace") as f:
            log = f.read()
    except OSError:
        log = ""
    try:
        status = int(argv[2])
    except ValueError:
        status = 1
    seconds = re.sub(r"[^0-9]", "", argv[3]) or "0"
    compiler = os.environ.get("RATTLE_SUMMARY_COMPILER", "")
    compiler = re.sub(r"[^A-Za-z0-9 .+_-]", "", compiler)[:80]
    text, ok = summary(log, status, seconds, compiler)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8", newline="\n") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
