# Contributing to FirstRunLint

A useful bug report shows a tiny folder tree, the command, the finding code,
and what happened when you ran the original script. Use synthetic names and
empty data files. A short notebook cell is enough. Do not attach an original
dataset, credentials, customer data or a private repository.

## Run the checks

Use Python 3.10 or later. Git is needed for the index test and the last command.

```sh
python -m unittest discover -s tests -v
python -m firstrunlint --demo --html report.html
python -m firstrunlint . --tracked --strict
```

For a new reader, add a failing example and a nearby case that must stay
quiet. Keep detection in `inputs.py`, file matching and rule severity in
`audit.py`, and presentation in `render.py`. Update the README rule table.
Keep the runtime free of external dependencies.

## Maintainer checklist

1. Reproduce the finding in a temporary project on the reported OS. Check
   filename case, Git status, working directory and notebook order.
2. Add the smallest regression test. Run the existing test suite and demo.
3. Review the output for unintended path disclosure. Explain any changed exit
   codes or JSON fields in the change log.
4. Before a release, check that packaging and module versions match, install
   the wheel in a fresh environment, and smoke-test the installed CLI on a
   separate project. Publish release notes describing what was tested.

## Packaging a release

Run the following from the root of a clean checkout of the version to ship.
Git includes the committed files and excludes untracked local outputs.

```sh
git archive --format=zip --output=FirstRunLint.zip HEAD
python FirstRunLint.zip --demo --html report.html
```

Attach `FirstRunLint.zip` to the matching release. The root of this archive
contains the Python entry point, so people can run it directly. GitHub's
automatically generated source archives have a wrapping directory and need
to be extracted first.
