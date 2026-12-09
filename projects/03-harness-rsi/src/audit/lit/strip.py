import html
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
raw = open(src, "rb").read().decode("utf-8", "ignore")
raw = re.sub(r"(?is)<(script|style|svg|math)[^>]*>.*?</\1>", " ", raw)
raw = re.sub(r"(?i)<br\s*/?>", "\n", raw)
raw = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|section|figure|table|blockquote|dd|dt)>", "\n\n", raw)
txt = re.sub(r"(?s)<[^>]+>", " ", raw)
txt = html.unescape(txt)
txt = txt.replace("\u00a0", " ")
lines = []
for line in txt.split("\n"):
    line = re.sub(r"[ \t]+", " ", line).strip()
    if line:
        lines.append(line)
out = "\n".join(lines)
out = re.sub(r"\n{3,}", "\n\n", out)
open(dst, "w", encoding="utf-8").write(out)
print(dst, len(out))