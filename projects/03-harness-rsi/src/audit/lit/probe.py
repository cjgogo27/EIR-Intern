import re, sys

path = sys.argv[1]
groups = sys.argv[2].split(",")
K = int(sys.argv[3]) if len(sys.argv) > 3 else 5
W = int(sys.argv[4]) if len(sys.argv) > 4 else 300

PATS = {
 "prop": r"propos|mutation|mutat|generate(s|d)? (a |new )?(candidate|solution|variant)|candidate (solution|program|agent|patch)",
 "space": r"artifact|search space|design space|edits? (its|the) (own )?(code|prompt|reward|scaffold)|hyperparameter|reward function|environment (design|generation)",
 "pop": r"population|archive|stepping stone|parent selection|batch of \d+|n candidates|candidates? per (round|iteration)",
 "mech": r"sandbox|unit test|compile|syntax|rollback|revert|static analysis|execution (check|error)|apply (the )?(patch|diff)",
 "eval": r"held-out|held out|validation set|test set|seeds?\b|episodes|trials|samples? per|n = \d+|benchmark",
 "acc": r"accept(ed|ance)?|select(ed|ion)? (the|best)|threshold|significan|p-value|p <|confidence|majority vote|critic|gate",
 "budget": r"budget|compute (cost|budget)|evaluation budget|number of (evaluations|samples)|calls? to|GPU[- ]hours?|wall[- ]clock",
 "meta": r"meta-|meta |improve the improvement|self-modif|modif(y|ies) (its|the) own|rewrite(s|d)? (its|the) (own )?(code|procedure|prompt|scaffold)|edit(s|ed)? (its|the) own",
 "stop": r"until|converg|stopping|stop(s|ped)? when|time limit|plateau|maximum (number of )?(iteration|generation)",
 "iters": r"iteration|generation|we run \d|steps? of evolution|cycle",
 "cost": r"\$|USD|API cost|GPU[- ]hour|compute cost|expensive",
 "fail": r"fail(ed|ure)?|limitation|does not|no significant|hacking|degenerat|collapse|overfit",
}
import os
if os.path.exists("pats.txt"):
    for line in open("pats.txt", encoding="utf-8"):
        if "\t" in line:
            k, v = line.rstrip("\n").split("\t", 1)
            PATS[k] = v

lines = open(path, encoding="utf-8").read().split("\n")
for g in groups:
    if g.startswith("L") and "-" in g:
        a, b = g[1:].split("-")
        print("##", g)
        for i in range(int(a), min(int(b) + 1, len(lines))):
            s = lines[i].strip()
            if s:
                print(f"[{i}] {s[:700]}")
        continue
    rx = re.compile(PATS[g], re.I)
    shown = 0
    print("##", g)
    for i, line in enumerate(lines):
        m = rx.search(line)
        if not m:
            continue
        s = line.strip()
        if len(s) > W:
            a2 = max(0, m.start() - W // 3)
            s = ("..." if a2 else "") + s[a2:a2 + W] + ("..." if a2 + W < len(s) else "")
        print(f"[{i}] {s}")
        shown += 1
        if shown >= K:
            break