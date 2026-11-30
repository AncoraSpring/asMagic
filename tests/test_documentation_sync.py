"""GitBook is the source of every user-run chapter example."""
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def synchronizer():
    spec = importlib.util.spec_from_file_location("gitbook_example_sync", ROOT / "tools/sync_documentation_examples.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_recorded_gitbook_block_matches_local_code_and_reference():
    assert synchronizer().main(["--check"]) == 0


@pytest.mark.parametrize("change", ["code", "block", "chapter"])
def test_gitbook_drift_fails_without_overwriting_examples(tmp_path, capsys, change):
    sync = synchronizer()
    catalog = sync.catalog()
    folder = tmp_path / "asMagic/doc/receiving-streamed-data"
    folder.mkdir(parents=True)
    for group in catalog["groups"]:
        entries = sorted(
            (entry for entry in catalog["examples"] if entry["group"] == group["id"]),
            key=lambda entry: entry["block"],
        )
        blocks = [(sync.SOURCE / entry["file"]).read_text(encoding="utf-8") for entry in entries]
        (folder / group["page"]).write_text(
            "".join(f"```python\n{code}```\n" for code in blocks), encoding="utf-8"
        )
    assert sync.main(["--check", "--gitbook", str(tmp_path)]) == 0
    page = folder / "imu-data-receiving-examples.md"
    if change == "code":
        page.write_text(page.read_text().replace('"usb"', '"usb:changed-device"', 1))
    elif change == "block":
        page.write_text(page.read_text() + '\n```python\nprint("new block")\n```\n')
    else:
        (folder / "new-receiver.md").write_text('# New receiver\n\n```python\nprint("new chapter")\n```\n')
    example = ROOT / "examples/documentation/imu/01_all_sensors_usb.py"
    before = example.read_bytes()
    assert sync.main(["--check", "--gitbook", str(tmp_path)]) == 1
    assert example.read_bytes() == before
    output = capsys.readouterr()
    assert "differ" in output.out + output.err
