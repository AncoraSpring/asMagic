"""Calibration cubes and MuJoCo view controls bundled with asMagic."""

from asmagic.Cube import (
    AsCube as AsCube,
    CubeSpec as CubeSpec,
    MarkerLayout as MarkerLayout,
    __all__ as __all__,
    __getattr__ as __getattr__,
    __version__ as __version__,
    build_mesh as build_mesh,
    export_stl as export_stl,
    set_marker_visibility as set_marker_visibility,
)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


if __name__ == "__main__":
    from asmagic.Cube.__main__ import main

    raise SystemExit(main())
