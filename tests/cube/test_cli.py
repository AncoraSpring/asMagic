"""The printable package must work independently of a desktop window."""

import pytest
import trimesh

from asmagic.Cube import CubeSpec, build_mesh
from asmagic.Cube.__main__ import main


@pytest.mark.parametrize("options,spec", [
    ((), CubeSpec()),
    (("--size", "32", "--flat-diameter", "12", "--through", "0,2"),
     CubeSpec(size=32, flat_diameter=12, through_pairs=(0, 2))),
])
def test_headless_cli_exports_default_and_custom_geometry(options, spec, tmp_path, capsys):
    target = tmp_path / "cube.stl"
    assert main(["export", *options, "--output", str(target)]) == 0
    mesh = trimesh.load_mesh(target)
    assert mesh.is_watertight
    assert mesh.extents == pytest.approx((spec.size,) * 3)
    assert mesh.bounds[0, 2] == 0
    expected = build_mesh(spec)
    # Keep the CLI's insert pilot, depth and access defaults aligned with the
    # library geometry, rather than merely checking the outer cube dimension.
    assert len(mesh.faces) == len(expected.faces)
    assert mesh.volume == pytest.approx(expected.volume, rel=1e-6)
    assert "units mm" in capsys.readouterr().out


@pytest.mark.parametrize("options", [
    ["--size", "nan"], ["--through", "4"], ["--flat-diameter", "2"],
    ["--through", "all", "--socket-diameter", "10"], ["--output", "cube.obj"],
])
def test_invalid_cli_dimensions_fail_before_export(options, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as result:
        main(["export", *options])
    assert result.value.code == 2
    assert not list(tmp_path.iterdir())
