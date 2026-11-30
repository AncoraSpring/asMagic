"""Command-line entry point: asTriad or python -m asTriad."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

from .core import asTriad
from . import __version__


def _positive(value: str) -> float:
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("must be a finite positive number")
    return result


def _pixels(value: str) -> int:
    try:
        result = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer") from error
    if not 200 <= result <= 8192:
        raise argparse.ArgumentTypeError("must be between 200 and 8192 pixels")
    return result


def _export_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="asTriad export",
        description="Export a printable STL (millimeters) or a portable MuJoCo XML model (meters)",
    )
    parser.add_argument(
        "--size",
        type=_positive,
        required=True,
        help="origin sphere diameter in millimeters; all geometry scales together",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=Path("asTriad.stl"),
        help="output .stl for printing or .xml for MuJoCo (default: asTriad.stl)",
    )
    parser.add_argument(
        "--axes",
        default="xyz",
        help="axes to include: xyz, xz, y, or none (default: xyz)",
    )
    args = parser.parse_args(argv)
    try:
        if args.output.suffix.lower() == ".xml":
            from .mjcf import export_mjcf as exporter
        elif args.output.suffix.lower() == ".stl":
            from .export import export_stl as exporter
        else:
            raise ValueError("output path must end in .stl or .xml")
        output = exporter(
            args.output,
            size=args.size,
            axes="" if args.axes.lower() == "none" else args.axes,
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(f"Saved {output.resolve()}")
    units = "MJCF coordinates use meters." if args.output.suffix.lower() == ".xml" else "STL coordinates use millimeters."
    print(f"Sphere diameter: {args.size:g} mm. {units}")
    return 0


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["export"]:
        return _export_main(arguments[1:])
    if arguments[:1] == ["attached"]:
        from .attached import main as attached_main

        return attached_main(arguments[1:])
    parser = argparse.ArgumentParser(
        prog="asTriad",
        description="asTriad: physically sized RGB axes in MuJoCo",
        epilog="Object attachment: asTriad attached | 3D printing: asTriad export --size 20 [--output asTriad.stl]",
    )
    parser.add_argument(
        "--axes",
        default="xyz",
        help="visible axes, e.g. xyz, xz, y; use none to hide all",
    )
    parser.add_argument(
        "--version", action="version", version="%(prog)s " + __version__
    )
    parser.add_argument(
        "--size",
        type=_positive,
        default=20,
        help="origin sphere physical diameter in millimeters (default: 20 mm)",
    )
    parser.add_argument(
        "--name", default="F", help="coordinate-frame symbol, shown as {F}"
    )
    parser.add_argument(
        "--no-labels", action="store_true", help="hide frame and axis labels"
    )
    parser.add_argument(
        "--position",
        type=float,
        nargs=3,
        default=(0, 0, 0.02),
        metavar=("X", "Y", "Z"),
        help="frame origin in meters (default: 0 0 0.02)",
    )
    parser.add_argument(
        "--distance",
        type=_positive,
        default=0.55,
        help="initial camera distance in meters (default: 0.55)",
    )
    parser.add_argument(
        "--orthographic", action="store_true", help="use orthographic projection"
    )
    parser.add_argument(
        "--model", help="optional MJCF/XML model to use as the background"
    )
    parser.add_argument("--width", type=_pixels, default=1200)
    parser.add_argument("--height", type=_pixels, default=800)
    args = parser.parse_args(arguments)
    try:
        triad = asTriad(
            size=args.size,
            axes="" if args.axes.lower() == "none" else args.axes,
            labels=not args.no_labels,
            name=args.name,
            position=args.position,
        )
    except (ValueError, TypeError) as error:
        parser.error(str(error))

    # The GUI imports only after parsing, so --help does not initialize OpenGL.
    from .demo import Demo, load_model, make_camera

    model, data = load_model(args.model)
    camera = make_camera(args.distance, args.orthographic)
    Demo(model, data, triad, camera, args.width, args.height).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
