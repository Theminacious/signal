"""Rebuild the sample report from the checked-in fictional data."""

from pathlib import Path

from core.importer import read_file
from core.planner import TEMPLATES
from core.schema import prepare
from core.workspace import run_audit
from reports.generator import build_report, to_pdf
from samples.generate_demo_data import FILES, FOLDER

if __name__ == "__main__":
    datasets = [prepare(source) for name, kind in FILES for source in read_file(name, (FOLDER / name).read_bytes(), kind)]
    audit = run_audit(datasets, TEMPLATES["Full performance audit"],
                      platform_compatible=True, competitor_compatible=True)
    report = build_report(audit, synthetic=True)
    target = Path(__file__).resolve().parents[1] / "output" / "pdf" / "signal-sample-audit.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(to_pdf(report))
    print(target)
