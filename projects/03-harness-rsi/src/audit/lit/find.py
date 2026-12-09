import re, sys
path, pat = sys.argv[1], sys.argv[2]
k = int(sys.argv[3]) if len(sys.argv) > 3 else 8
w = int(sys.argv[4]) if len(sys.argv) > 4 else 320
lines = open(path, encoding="utf-8").read().split("\n")
rx = re.compile(pat, re.I)
n = 0
for i, line in enumerate(lines):
    if rx.search(line):
        s = line.strip()
        if len(s) > w:
            m = rx.search(s)
            a = max(0, m.start() - w // 2)
            s = ("..." if a else "") + s[a:a + w] + ("..." if a + w < len(s) else "")
        print(f"[{i}] {s}")
        n += 1
        if n >= k:
            break