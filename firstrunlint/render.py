"""Output adapters. Repository strings are data, never markup or scripts."""
import html
from importlib.resources import files
from pathlib import Path
from string import Template

from .model import Report


def clean(s: str) -> str:
    return "".join(c if c.isprintable() else "?" for c in s)


def summary(r: Report) -> str:
    return (f"{r.files} source files, {r.references} local references, "
            f"{r.errors} errors, {r.warnings} warnings. "
            f"Skipped: {r.unresolved} dynamic, {r.external} remote, {r.incomplete} incomplete.")


def console(r: Report) -> str:
    lines = []
    for f in r.findings:
        lines.extend([f"{f.location}  [{f.code}] {f.level.upper()}  {f.title}",
                      "  " + f.detail, "  " + f.fix, ""])
    return "\n".join(map(clean, [*lines, summary(r)]))


def annotations(r: Report) -> str:
    def escape(value, prop=False):
        value = clean(value).replace("%", "%25")
        return value.replace(":", "%3A").replace(",", "%2C") if prop else value

    lines = []
    for f in r.findings:
        line = 1 if f.cell else f.line
        pos = f"Cell {f.cell}, line {f.line}. " if f.cell else ""
        lines.append(f"::{f.level} file={escape(f.file, True)},line={line},title={f.code}::"
                     + escape(f"{pos}{f.title}. {f.detail} {f.fix}"))
    return "\n".join([*lines, summary(r)])


def html_report(path: Path, r: Report, project: str) -> None:
    def h(s):
        return html.escape(clean(s))

    cards = []
    for f in r.findings:
        cards.append(f"""<article data-level="{f.level}">
          <div class="meta"><span class="badge">{f.level}</span> <code>{f.code}</code>
          <span class="where">{h(f.location)}</span></div>
          <h3>{h(f.title)}</h3><p>{h(f.detail)}</p>
          <p class="fix"><b>Suggested fix</b> {h(f.fix)}</p></article>""")
    if r.errors:
        status = "Fix before sharing"
    elif r.warnings:
        status = "Review the warnings"
    elif not r.references:
        status = "No local references checked"
    else:
        status = "No issues detected"
    template = Template(files("firstrunlint").joinpath("report.html").read_text(encoding="utf8"))
    result = template.substitute(project=h(project), mode="Git index" if r.tracked else "Working tree",
        status=status, files=r.files, refs=r.references, errors=r.errors, warnings=r.warnings,
        unresolved=r.unresolved, external=r.external, incomplete=r.incomplete,
        cards="\n".join(cards), total=len(cards), hidden="hidden" if cards else "",
        empty="No findings match this filter." if cards else "No findings to display.")
    path.write_text(result, encoding="utf-8")
