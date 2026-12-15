"""Build a single offline handover from the three reviewed Markdown documents."""

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs"
PAGES = {"IMPLEMENTATION.md": "Handover", "PLACEMENTS.md": "Placements", "STUDY.md": "Study guide"}


def inline(line: str) -> str:
    text = html.escape(line).replace("&lt;br&gt;", "<br>")
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    for name in PAGES:
        text = text.replace("](" + name + ")", "](#" + name.split(".")[0] + ")")
    return re.sub(r"\[([^\]]+)\]\((https://[^ )]+|#[A-Z]+)\)", r'<a href="\2">\1</a>', text)


def render(source: str) -> str:
    out: list[str] = []
    table = False
    block = False
    for line in source.splitlines() + [""]:
        if line.startswith("```"):
            out.append("</pre>" if block else "<pre>")
            block = not block
            continue
        if block:
            out.append(html.escape(line))
            continue
        if line.startswith("|"):
            if line.startswith("|---"):
                continue
            cell = "td" if table else "th"
            if not table:
                out.append('<div class="scroll"><table>')
                table = True
            out.append(
                "<tr>"
                + "".join(f"<{cell}>{inline(v.strip())}</{cell}>" for v in line.strip("|").split("|"))
                + "</tr>"
            )
            continue
        if table:
            out.append("</table></div>")
            table = False
        if not line:
            continue
        if line.startswith("#"):
            n = len(line) - len(line.lstrip("#"))
            out.append(f"<h{n}>{inline(line[n:].strip())}</h{n}>")
        else:
            out.append("<p>" + inline(line.removeprefix("* ")) + "</p>")
    return "\n".join(out)


def build() -> None:
    parts = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>iCare · AI writing · Engineering handover</title>
<style>
body{margin:auto;background:#f7f9fc;color:#18324b;font:16px/1.55 system-ui,sans-serif}
nav{position:sticky;top:0;background:#102e43;color:white;padding:1em 5%;display:flex;flex-wrap:wrap;gap:1rem}
nav a{color:#7ce2d4}nav b{margin-right:auto}main{margin:auto;max-width:1160px;padding:0 4% 4rem}
section{scroll-margin-top:6rem}h1{font-size:2rem;line-height:1.2;margin-top:2rem}h2{color:#076b65;margin-top:2em}
a{color:#006f72}p{max-width:92ch}code{background:#ebf1f5;padding:.12em .25em;border-radius:.25em}
pre{background:#102e43;color:#ddf6f0;padding:1rem;border-radius:.4rem;white-space:pre-wrap}
.scroll{overflow-x:auto}table{background:white;width:100%;font-size:.9rem;border-collapse:collapse}
th,td{text-align:left;vertical-align:top;border-bottom:1px solid #d8e3e9;padding:.8em;min-width:5em}
th{background:#d9efed}tr:nth-child(even){background:#f0f5f8}td:first-child{min-width:2em}
td,pre,p{overflow-wrap:anywhere}td code{word-break:break-word}
@media print{nav{display:none}section{break-before:page}tr{break-inside:avoid}table{font-size:9pt}.scroll{overflow:visible}}
</style><nav><b>iCare &nbsp; / &nbsp; Engineering</b>"""
    ]
    for file, title in PAGES.items():
        parts.append(f'<a href="#{file.split(".")[0]}">{title}</a>')
    parts.append("</nav><main>")
    for file in PAGES:
        parts.append(f'<section id="{file.split(".")[0]}">')
        parts.append(render((ROOT / file).read_text(encoding="utf8")))
        parts.append("</section>")
    parts.append("</main></html>")
    (ROOT / "writing-assistant.html").write_text("\n".join(parts), encoding="utf8", newline="\n")


if __name__ == "__main__":
    build()
