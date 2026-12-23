# Changes

## 0.1.0

This first version checks whether other people can find the files a Python
project expects after cloning it.

- Find inaccessible local paths, case mismatches, missing inputs and README
  commands that refer to missing scripts.
- Trace simple Python assignments across notebook cells. Report both the
  affected cell and line, with a suggested correction when possible.
- Compare local files with the Git index using `--tracked`.
- View results as terminal text, JSON, GitHub annotations or a searchable
  offline HTML report.

**Try it** with Python 3.10 or later. Download the attached `FirstRunLint.zip`
and run `python FirstRunLint.zip --demo --html report.html`. The demo shows
three broken references, then checks a corrected copy.

**Known limitations** include dynamic filenames, generated inputs, shell
working-directory changes and notebook cells run out of order. A successful
scan covers recognized file references only.
