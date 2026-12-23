# FirstRunLint

**Will the file paths in your Python project work for the next person who clones it?**

A teammate follows the README and gets “file not found.” The command still points
to last week's script. The notebook uses a path under your Downloads folder.
A CSV exists locally but never made it into Git.

FirstRunLint checks those references in Python scripts, Jupyter notebooks and
README commands. It shows the source line or notebook cell and points to a
matching file when there is a single candidate. The scanner runs locally with
Python 3.10+ and uses only the standard library.

## Try it in a minute

If you have the **FirstRunLint.zip** archive, open a terminal in the download
folder. You can run it directly with Python 3.10 or later. On Windows you can
replace `python` with `py`.

```sh
python FirstRunLint.zip --demo --html report.html
```

For a source checkout, run this command in the directory containing this README.

```sh
python -m firstrunlint --demo --html report.html
```

The example creates a temporary trip analysis project, detects three mistakes,
writes **report.html** in the current directory and checks a corrected copy.
Open the HTML in a browser to filter the original findings. Use a fresh
directory or move any existing report.html first.

To check a real project, run `python FirstRunLint.zip ../my-project`. From a
source checkout, stay in the FirstRunLint directory and use the module form.

```sh
python -m firstrunlint ../my-project --html report.html
python -m firstrunlint ../my-project --tracked --strict
```

An example finding looks like this.

```text
plots.ipynb (cell 1):1  [FR103] ERROR  Filename case mismatch
  'trips.csv' differs from the checkout.
  Use the exact spelling 'Trips.csv' on every platform.
```

## Install the command

Install from this source tree in a virtual environment to use the command
from any folder. Pip may need to fetch build tools. The commands above
work directly from the source without installing anything.

```sh
python -m pip install .
firstrunlint . --tracked --format json
```

## What the checks mean

| Rule | Level | Trigger | What to do |
| --- | --- | --- | --- |
| FR101 | Error | Absolute, home, drive, UNC or local file URL | Use a project-relative file or a configurable input. |
| FR102 | Error | Normalized path leaves the root | Document how to supply the external input. |
| FR103 | Error | Filename differs only by case | Copy the spelling from Git. |
| FR104 | Error | File exists locally but is missing from the Git index | Review the file before tracking it. Document private data setup separately. |
| FR105 | Warning | Input file absent | Supply a sample or document how to generate the file. |
| FR106 | Warning | Existing path uses Windows separators | Join path components with pathlib. |
| FR107 | Warning | A string escape became a control character | Check tabs and newlines in path literals. |
| FR201 | Error | README command names an absent Python script | Update the command or its working directory instructions. |
| FR901 | Warning | Source could not be fully checked | Inspect encoding, syntax, size or unsupported notebook cells. |

## Example fix

Keep a small shareable dataset next to the script. This works even when a user
launches the script from a different directory.

```python
from pathlib import Path

import pandas as pd

data_path = Path(__file__).resolve().with_name("trips.csv")
trips = pd.read_csv(data_path)
```

In a notebook, choose a working directory and document it. A notebook normally
has no `__file__`. Use paths relative to the documented working directory.

## Command options

| Option | Behavior |
| --- | --- |
| `--tracked` | Use Git's index for the file list. Run at a checkout root. Untracked inputs referenced by tracked sources become errors. |
| `--strict` | Return status 1 on warnings as well as errors. |
| `--exclude DIR` | Ignore directories with this basename at any depth. Repeat for more directories. |
| `--format json` | Emit a JSON object with counts, coverage, and findings. Schema version 1. |
| `--format github` | Print GitHub Actions annotations. Notebook positions are included in the message. |
| `--html PATH.html` | Write or replace the named offline report. Avoid using a project file as the output. |

In demo mode a successful before-and-after check exits with status 0.
For normal scans the exit status is **0** when the selected checks pass, **1** for findings
that meet the failure threshold, and **2** for a usage or setup error. A check
can pass with zero recognized inputs. Review the coverage counts.

## Automate checks

After installing FirstRunLint in a CI environment, run
`firstrunlint . --tracked --format github` at the repository root. The included
workflow tests this project on Windows and Linux. A pre-commit hook definition
is also included. To use the installed tool as a local hook, add the following
to your project's pre-commit configuration.

```yaml
repos:
  - repo: local
    hooks:
      - id: firstrunlint
        name: Check first-run file references
        entry: firstrunlint --tracked .
        language: system
        pass_filenames: false
        always_run: true
```

From Python, the same checks are available through a small API.

```python
from firstrunlint import scan

report = scan(".", tracked=True)
for issue in report.findings:
    print(issue.location, issue.code, issue.fix)
```

## Coverage and limitations

- Python source and notebooks are parsed as UTF-8 with an 8 MiB limit per
  source. The scanner does not import the target project, run notebook cells
  or read CSV contents. It inventories filenames, skips symlinks and ignores
  common virtual environments, caches and version-control directories.
- It recognizes simple string assignments, concatenation, common pathlib
  joins, `os.path.join`, read-mode `open`, pathlib reads, selected pandas
  readers and NumPy loaders. A matching function name can occasionally
  refer to a different library.
- Relative paths start at the scan root, except for explicit script-relative
  expressions. Root-relative README checks cover single-line Python script
  invocations. Shell state, prior `cd` commands, generated inputs, complex
  control flow, package imports and arbitrary dynamic expressions are outside
  scope. Remote references and recognized dynamic arguments are counted
  separately. Unrecognized constructs may be missed entirely.
- Notebook code is analyzed in saved cell order, starting at cell 1 including
  Markdown cells. Line magics and shell lines are ignored. Whole-cell magics
  produce a warning. Actual execution order can differ.
- Git mode reads the current working copy of indexed paths. Staged or local
  edits can differ from a remote branch. Run on a clean checkout to check a
  specific commit. Only use Git mode with a trusted checkout.
- Absolute directory strings are omitted from findings. Relative paths,
  project names and suggested filenames may still contain private information.
  Review reports and logs before sharing them.

## Contribute

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests and issue guidance.
Available under the [MIT license](LICENSE).
