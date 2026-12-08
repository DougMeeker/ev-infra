import builtins
import importlib.util
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "reassign_vehicle_sites_from_departments.py"
SPEC = importlib.util.spec_from_file_location("reassign_vehicle_sites_from_departments", SCRIPT_PATH)
module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = module
SPEC.loader.exec_module(module)


def test_write_preview_csv_creates_missing_parent_dir(tmp_path):
    out_path = tmp_path / "nested" / "preview.csv"

    result = module.write_preview_csv([], str(out_path))

    assert result == str(out_path)
    assert out_path.exists()


def test_write_preview_csv_falls_back_when_target_is_not_writable(tmp_path, monkeypatch):
    out_path = tmp_path / "preview.csv"
    real_open = builtins.open
    calls = []

    def fake_open(path, *args, **kwargs):
        calls.append(str(path))
        if str(path) == str(out_path):
            raise PermissionError("simulated permission denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fake_open)

    result = module.write_preview_csv([], str(out_path))

    assert result != str(out_path)
    assert result.endswith(".csv")
    assert len(calls) >= 2
