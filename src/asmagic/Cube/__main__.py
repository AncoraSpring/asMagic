"""``ascube`` viewer and headless STL, MJCF or marker SVG export."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .core import AsCube
from .geometry import CubeSpec
from .markers import MarkerLayout


def _pairs(value):
    if value.lower() in ("all", "true"):
        return (0, 1, 2, 3)
    if value.lower() in ("none", "false", "blind"):
        return ()
    try:
        result = tuple(int(i) for i in value.split(","))
        if not result or any(i not in range(4) for i in result):
            raise ValueError
        return result
    except ValueError as error:
        raise argparse.ArgumentTypeError("use none, all, or comma-separated pair indices 0..3") from error


def _parser(export=False):
    parser = argparse.ArgumentParser(
        prog="ascube export" if export else "ascube",
        description="Parametric rounded calibration cube: MuJoCo navigation and printable STL.",
    )
    from . import __version__
    parser.add_argument("--version", action="version", version=f"asCube {__version__}")
    parser.add_argument("--marker-design", metavar="blade34|JSON", help="marker preset or marker layout JSON")
    parser.add_argument("--show-markers", action=argparse.BooleanOptionalAction, default=None, help="show or hide the selected marker design")
    parser.add_argument("--fillet-radius", type=float, help="explicit round-edge radius, mm")
    parser.add_argument("--size", type=float, default=None, help="opposite planar face distance, mm (default: 40)")
    parser.add_argument("--corner-cuts", action=argparse.BooleanOptionalAction, default=None,
                        help="eight corner flats and insert seats (default: enabled)")
    parser.add_argument("--flat-diameter", type=float, default=None,
                        help="circular corner flat diameter, mm (default: 10)")
    parser.add_argument("--insert-diameter", type=float, default=None,
                        help="brass insert outer diameter, mm (default: 8)")
    parser.add_argument("--insert-depth", type=float, default=None,
                        help="inward insert-hole depth, mm (default: 6)")
    parser.add_argument("--clearance", type=float, default=None,
                        help="signed radial bore adjustment, mm; bore = insert OD + 2 x adjustment (default: -0.2)")
    parser.add_argument("--socket-diameter", type=float, default=None,
                        help="access bore diameter, mm (default: 9)")
    parser.add_argument("--through", type=_pairs, default=None, metavar="none|all|0,2",
                        help="diagonal pairs with socket access; +X retains insert, -X is access")
    parser.add_argument("--segments", type=int, default=None, help="round surface tessellation,32..512 (default96)")
    parser.add_argument("--output", "-o", type=Path,
                        default=Path("asCube.stl") if export else Path("exports/asCube.stl"),
                        help="output .stl body, .xml MuJoCo scene or .svg marker print sheet" if export
                        else "STL export path")
    if not export:
        parser.add_argument("scene", nargs="?", type=Path, help="MJCF/XML scene to open")
        parser.add_argument("--model", type=Path, help="existing MJCF scene to navigate")
        parser.add_argument("--orthographic", action="store_true")
        parser.add_argument("--screenshot", type=Path, help="render the editor to PNG and exit")
        parser.add_argument("--width", type=int, default=1200)
        parser.add_argument("--height", type=int, default=800)
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    export = bool(argv and argv[0] == "export")
    parser = _parser(export)
    args = parser.parse_args(argv[1:] if export else argv)
    try:
        layout = MarkerLayout.load(args.marker_design) if args.marker_design else None
        updates = {name: getattr(args, name) for name in
                   ("size", "corner_cuts", "flat_diameter", "insert_diameter", "insert_depth",
                    "clearance", "socket_diameter", "segments", "fillet_radius")
                   if getattr(args, name) is not None}
        if args.through is not None:
            updates["through_pairs"] = args.through
        spec = layout.cube_spec(**updates) if layout else CubeSpec(**updates)
        visible = layout is not None if args.show_markers is None else args.show_markers
        if export:
            cube = AsCube(spec=spec, marker_layout=layout, show_markers=visible)
            if args.output.suffix.lower() == ".svg":
                target = cube.export_marker_svg(args.output)
            elif args.output.suffix.lower() == ".xml":
                target = cube.export_mjcf(args.output)
            else:
                target = cube.export_stl(args.output)
            print(f"Saved {target.resolve()}")
            if args.output.suffix.lower() == ".xml":
                print("Open the XML in https://live.mujoco.org/; MJCF lengths use meters.")
            elif args.output.suffix.lower() == ".svg":
                print("Print at 100% / Actual size; dimensions are millimeters.")
            else:
                print(f"Face distance {spec.size:g} mm; corner flats {spec.flat_diameter:g} mm; STL units mm.")
        else:
            if args.scene is not None and args.model is not None:
                parser.error("pass a scene path or --model, not both")
            if not (1000 <= args.width <= 8192 and 800 <= args.height <= 8192):
                parser.error("viewer dimensions must be at least1000x800 and at most8192x8192")
            from .demo import Viewer
            viewer = Viewer(spec if updates or layout else None, marker_layout=layout,
                            show_markers=args.show_markers, model_path=args.scene or args.model, output=args.output,
                            width=args.width, height=args.height)
            viewer.camera.orthographic = args.orthographic
            if args.screenshot:
                viewer.screenshot(args.screenshot)
                print(f"Saved {args.screenshot.resolve()}")
            else:
                viewer.run()
    except (ValueError, TypeError, RuntimeError, OSError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
