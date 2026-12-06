"""Summarise a server log: registry/parse errors, and every ERROR/WARN line
grouped by message (coordinates stripped) with counts.

Usage: python3 -I tools/summarize_log.py <server.log>
"""
import collections
import re
import sys

lines = open(sys.argv[1], encoding="utf-8", errors="replace").read().splitlines()
parse = [l for l in lines if re.search(r"Failed to parse|Registry loading errors|Errors in (element|registry)|Unbound values", l)]
groups = collections.Counter()
for l in lines:
    if not re.search(r"/(ERROR|WARN)\]|Exception", l):
        continue
    m = re.sub(r"^\[[0-9:]+\] \[[^]]*?(/[A-Z]+)\]", r"[\1]", l)
    m = re.sub(r"\[-?\d+, -?\d+\]", "[x, z]", m)
    m = re.sub(r"(Mutable)?BlockPos\{[^}]*\}", "pos", m)
    m = re.sub(r"Running \d+ms or \d+ ticks", "Running N ms", m)
    g = re.search(r"(unsafe terrain read|setBlock in a far chunk).*placed_feature / ([^\]]+)\]", m)
    if g:
        m = "[/ERROR]: %s -- %s" % (g.group(1), g.group(2))
    groups[m] += 1
print("registry/parse error lines: %d" % len(parse))
for l in parse[:20]:
    print("   ", l[:300])
print("ERROR/WARN groups (count, message):")
for m, n in groups.most_common():
    print("%7d  %s" % (n, m[:260]))
