"""Two snapshots of a tiny synthetic project. The input code is never run."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .audit import scan
from .model import Report


def demo() -> tuple[Report, Report]:
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "trip-analysis"
        project.mkdir()
        (project / "Trips.csv").write_text("ride,km\n1,8\n", encoding="utf8")
        script = project / "trips.py"
        readme = project / "README.md"
        notebook = project / "plots.ipynb"

        def write_cell(name):
            cells = [{"cell_type": "code", "source": [f'pd.read_csv("{name}")']}]
            notebook.write_text(json.dumps({"cells": cells}), encoding="utf8")

        readme.write_text("python trips_old.py\n", encoding="utf8")
        script.write_text(
            'import pandas as pd\nsource = r"C:\\Documents\\Trips.csv"\n'
            'trips = pd.read_csv(source)\n', encoding="utf8")
        write_cell("trips.csv")
        before = scan(project)
        readme.write_text("python trips.py\n", encoding="utf8")
        script.write_text(
            'from pathlib import Path\nimport pandas as pd\n'
            'source = Path(__file__).with_name("Trips.csv")\n'
            'trips = pd.read_csv(source)\n', encoding="utf8")
        write_cell("Trips.csv")
        return before, scan(project)
