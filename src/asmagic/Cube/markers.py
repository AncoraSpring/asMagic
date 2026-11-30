"""Measured ArUco face layouts and visual-only MuJoCo surface graphics."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from importlib.resources import files
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import numpy as np

from .geometry import CubeSpec

FACE_NORMALS = {"+X": (1, 0, 0), "-X": (-1, 0, 0),
                "+Y": (0, 1, 0), "-Y": (0, -1, 0),
                "+Z": (0, 0, 1), "-Z": (0, 0, -1)}
MARKER_PREFIX = "ascube_marker_"


@dataclass(frozen=True)
class MarkerFace:
    face: str
    id: int
    paper_right: tuple[float, float, float]
    paper_up: tuple[float, float, float]
    black_cells: tuple[str, ...]

    def __post_init__(self):
        if self.face not in FACE_NORMALS:
            raise ValueError("marker face must be +X, -X, +Y, -Y, +Z or -Z")
        if isinstance(self.id, bool) or not isinstance(self.id, int) or not 0 <= self.id < 1024:
            raise ValueError("DICT_ARUCO_ORIGINAL marker IDs must be integers from 0 to 1023")
        right, up = np.asarray(self.paper_right), np.asarray(self.paper_up)
        if right.shape != (3,) or up.shape != (3,) or not np.all(np.isfinite((right, up))):
            raise ValueError("paper_right and paper_up must be finite three-vectors")
        if not (np.isclose(right @ right, 1) and np.isclose(up @ up, 1)
                and np.isclose(right @ up, 0)
                and np.allclose(np.cross(right, up), self.normal)):
            raise ValueError("paper_right × paper_up must equal the outward face normal")
        cells = tuple(self.black_cells)
        if len(cells) != 7 or any(len(row) != 7 or set(row) - {"0", "1"} for row in cells):
            raise ValueError("markers require a 7 × 7 binary pattern, including the black border")
        if not (cells[0] == cells[-1] == "1111111" and all(row[0] == row[-1] == "1" for row in cells)):
            raise ValueError("the outer marker modules must form a complete black border")
        object.__setattr__(self, "paper_right", tuple(float(v) for v in right))
        object.__setattr__(self, "paper_up", tuple(float(v) for v in up))
        object.__setattr__(self, "black_cells", cells)

    @property
    def normal(self):
        return np.asarray(FACE_NORMALS[self.face], dtype=float)

    @property
    def rotation(self):
        """Columns: marker +X/right, +Y/up, +Z/outward in cube coordinates."""
        return np.column_stack((self.paper_right, self.paper_up, self.normal))

    def center_mm(self, spec):
        return self.normal * spec.size / 2

    def corners_mm(self, spec, pattern_mm):
        """Black-boundary corners: top-left, top-right, bottom-right, bottom-left."""
        coordinates = np.array(((-1, 1, 0), (1, 1, 0), (1, -1, 0), (-1, -1, 0))) * pattern_mm / 2
        return coordinates @ self.rotation.T + self.center_mm(spec)


@dataclass(frozen=True)
class MarkerLayout:
    name: str
    dictionary: str
    white_patch_mm: float
    pattern_mm: float
    faces: tuple[MarkerFace, ...]
    reference_size_mm: float = 34
    reference_fillet_mm: float = 1.5
    reference_spec: CubeSpec | None = None

    def __post_init__(self):
        if self.dictionary != "DICT_ARUCO_ORIGINAL":
            raise ValueError("this layout uses DICT_ARUCO_ORIGINAL")
        for field in ("white_patch_mm", "pattern_mm", "reference_size_mm", "reference_fillet_mm"):
            value = getattr(self, field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{field} must be a finite positive dimension in mm")
        if self.white_patch_mm + 1e-8 < self.pattern_mm * 9 / 7:
            raise ValueError("include at least one white module around the black marker boundary")
        object.__setattr__(self, "faces", tuple(self.faces))
        if not all(isinstance(face, MarkerFace) for face in self.faces):
            raise TypeError("faces must contain MarkerFace definitions")
        if len(self.faces) != 6 or {face.face for face in self.faces} != set(FACE_NORMALS):
            raise ValueError("provide one marker for each of the six cube faces")
        if len({face.id for face in self.faces}) != 6:
            raise ValueError("the six faces require distinct marker IDs")

    @classmethod
    def from_dict(cls, value):
        geometry = value["cube_spec"]
        spec = CubeSpec(**geometry)
        return cls(value["name"], value["dictionary"], value["white_patch_mm"], value["pattern_mm"],
                   tuple(MarkerFace(**{key: face[key] for key in
                                       ("face", "id", "paper_right", "paper_up", "black_cells")})
                         for face in value["faces"]), spec.size, spec.edge_radius, spec)

    @classmethod
    def load(cls, design="blade34"):
        """Load the packaged preset, an exported layout, or the supplied print JSON/SVG pair."""
        if isinstance(design, cls):
            return design
        if str(design) == "blade34":
            path = files(__package__).joinpath("data", "blade34.json")
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        path = Path(design)
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("schema") == "ascube.markers.v1":
            return cls.from_dict(value)
        return cls.from_dict(_print_layout(value, path.with_name("tip_marker_faces.svg")))

    def cube_spec(self, **updates):
        if self.reference_spec is not None:
            return replace(self.reference_spec, **updates)
        return CubeSpec(**({"size": self.reference_size_mm, "fillet_radius": self.reference_fillet_mm,
                            "corner_cuts": False} | updates))

    def dimensions_mm(self, spec):
        """Linked white-patch and black-boundary sizes at the current cube size."""
        scale = spec.size / self.reference_size_mm
        return self.white_patch_mm * scale, self.pattern_mm * scale

    def validate(self, spec):
        patch, _ = self.dimensions_mm(spec)
        available = spec.size - 2 * spec.edge_radius
        if patch > available + 1e-7:
            raise ValueError(f"the {patch:g} mm marker patch needs a planar face at least "
                             f"{patch:g} mm wide; this cube provides {available:g} mm")

    def to_dict(self, spec=None):
        spec = self.cube_spec() if spec is None else spec
        self.validate(spec)
        patch, pattern = self.dimensions_mm(spec)
        faces = []
        for face in self.faces:
            transform = np.eye(4)
            transform[:3, :3], transform[:3, 3] = face.rotation, face.center_mm(spec)
            faces.append(asdict(face) | {"normal": face.normal.tolist(), "center_mm": face.center_mm(spec).tolist(),
                                         "marker_to_cube_mm": transform.tolist(),
                                         "corners_mm": face.corners_mm(spec, pattern).tolist()})
        return {"schema": "ascube.markers.v1", "name": self.name, "dictionary": self.dictionary,
                "cube_spec": asdict(spec), "white_patch_mm": patch,
                "pattern_mm": pattern, "faces": faces}

    def export(self, path, spec=None):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(spec), indent=2) + "\n", encoding="utf-8")
        return path

    def print_svg(self, spec=None):
        """Six vector labels at physical scale, with orientation captions outside the patches."""
        spec = self.cube_spec() if spec is None else spec
        self.validate(spec)
        patch, pattern = self.dimensions_mm(spec)
        module, gap, margin, caption = pattern / 7, 8, 6, 12
        width, height = 2 * margin + 3 * patch + 2 * gap, 2 * margin + 2 * (patch + caption) + gap
        root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=f"{width:.9g}mm",
                          height=f"{height:.9g}mm", viewBox=f"0 0 {width:.12g} {height:.12g}")
        ET.SubElement(root, "title").text = f"asCube {spec.size:g} mm - ArUco ORIGINAL IDs 100-105"
        ET.SubElement(root, "rect", width=str(width), height=str(height), fill="white")
        for index, face in enumerate(self.faces):
            x, y = margin + index % 3 * (patch + gap), margin + index // 3 * (patch + caption + gap)
            ET.SubElement(root, "rect", x=str(x), y=str(y), width=str(patch), height=str(patch),
                          fill="white", stroke="#aaa", **{"stroke-width": "0.08", "stroke-dasharray": "1 1"})
            offset = (patch - pattern) / 2
            for row, values in enumerate(face.black_cells):
                for column, black in enumerate(values):
                    if black == "1":
                        ET.SubElement(root, "rect", x=f"{x + offset + column * module:.12g}",
                                      y=f"{y + offset + row * module:.12g}", width=f"{module:.12g}",
                                      height=f"{module:.12g}", fill="black")
            for line, text in enumerate((f"{face.face} | ID {face.id}",
                                        f"UP {_axis(face.paper_up)} | RIGHT {_axis(face.paper_right)}",
                                        f"Cube {spec.size:g} | patch {patch:.3f} | black {pattern:.3f} mm")):
                label = ET.SubElement(root, "text", x=str(x), y=str(y + patch + 3 + line * 3),
                                      **{"font-size": "2.2" if line < 2 else "1.6", "font-family": "sans-serif", "fill": "#222"})
                label.text = text
        return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"

    def export_print_svg(self, path, spec=None):
        path = Path(path)
        if path.suffix.lower() != ".svg":
            raise ValueError("marker print output must end in .svg")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.print_svg(spec), encoding="utf-8")
        return path


def _axis(vector):
    index = int(np.argmax(np.abs(vector)))
    return ("+" if vector[index] > 0 else "-") + "XYZ"[index]


def _print_layout(design, svg_path):
    """Read exact supplied vector cells; user file contents are design data."""
    patches, current = [], None
    for element in ET.parse(svg_path).getroot():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "rect" and element.get("fill") == "white" and np.isclose(float(element.get("width")), design["white_patch_design_mm"]):
            current = {"x": float(element.get("x")), "y": float(element.get("y")), "black": []}
            patches.append(current)
        elif tag == "rect" and element.get("fill") == "black" and current is not None:
            current["black"].append((float(element.get("x")), float(element.get("y"))))
        elif tag == "text" and current is not None:
            match = re.fullmatch(r"([+-][XYZ]), ID (\d+)", "".join(element.itertext()))
            if match:
                current.update(face=match[1], id=int(match[2]))
    if len(patches) != len(design["faces"]):
        raise ValueError("the print SVG must contain all six marker patches")
    faces = []
    for face, patch in zip(design["faces"], patches):
        if (face["face"], face["id"], face["black_cells"]) != (patch.get("face"), patch.get("id"), len(patch["black"])):
            raise ValueError("marker IDs, faces and black-cell counts must match the print JSON")
        module = design["black_pattern_side_mm"] / 7
        margin = (design["white_patch_design_mm"] - design["black_pattern_side_mm"]) / 2
        cells = [["0"] * 7 for _ in range(7)]
        for x, y in patch["black"]:
            column, row = round((x - patch["x"] - margin) / module), round((y - patch["y"] - margin) / module)
            if not (0 <= row < 7 and 0 <= column < 7):
                raise ValueError("a marker cell lies outside the 7 × 7 black boundary")
            cells[row][column] = "1"
        faces.append({key: face[key] for key in ("face", "id", "paper_right", "paper_up")} |
                     {"black_cells": ["".join(row) for row in cells]})
    return {"name": design.get("name", "Marker cube"), "dictionary": design["dictionary"],
            "cube_spec": {"size": design["cube_side_mm"], "fillet_radius": design["fillet_mm"], "corner_cuts": False},
            "white_patch_mm": design["white_patch_design_mm"], "pattern_mm": design["black_pattern_side_mm"], "faces": faces}


def append_markers(root, spec, layout, visible):
    """Embed crisp finite visual cells in XML; exported files need no image sidecars."""
    import mujoco

    layout.validate(spec)
    custom = root.find("custom")
    if custom is None:
        custom = ET.SubElement(root, "custom")
    ET.SubElement(custom, "text", name="ascube_markers",
                  data=json.dumps({"layout": layout.to_dict(spec), "visible": visible}, separators=(",", ":")))
    world = root.find("./worldbody/body[@name='asCube']")
    if world is None:
        world = root.find("worldbody")
        cube_geom = world.find("geom[@name='calibration_cube']")
        if cube_geom is not None:
            world.remove(cube_geom)
            world = ET.SubElement(world, "body", name="asCube")
            world.append(cube_geom)
    alpha = "1" if visible else "0"
    patch, pattern = layout.dimensions_mm(spec)
    module = pattern / 7
    for face in layout.faces:
        quaternion = np.empty(4)
        mujoco.mju_mat2Quat(quaternion, face.rotation.ravel())
        orientation = " ".join(f"{value:.16g}" for value in quaternion)

        def box(suffix, x, y, side, offset, rgb):
            position = (face.center_mm(spec) + np.asarray(face.paper_right) * x
                        + np.asarray(face.paper_up) * y + face.normal * offset) * .001
            ET.SubElement(world, "geom", name=f"{MARKER_PREFIX}{face.id}_{suffix}", type="box",
                          size=f"{side / 2000:.16g} {side / 2000:.16g} 0.000001", quat=orientation,
                          pos=" ".join(f"{value:.16g}" for value in position), rgba=f"{rgb} {alpha}",
                          contype="0", conaffinity="0", mass="0")

        box("paper", 0, 0, patch, .006, "1 1 1")
        for row, values in enumerate(face.black_cells):
            for column, black in enumerate(values):
                if black == "1":
                    box(f"r{row}c{column}", (column - 3) * module, (3 - row) * module, module, .012, "0 0 0")


def marker_geom_ids(model):
    return np.array([index for index in range(model.ngeom)
                     if (model.geom(index).name or "").startswith(MARKER_PREFIX)], dtype=int)


def set_marker_visibility(model, visible):
    """Show or hide the supplied marker graphics; simulation state is unchanged."""
    if not isinstance(visible, bool):
        raise TypeError("visible must be True or False")
    indices = marker_geom_ids(model)
    model.geom_rgba[indices, 3] = float(visible)
    return len(indices)


def marker_metadata(model):
    import mujoco

    index = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_TEXT, "ascube_markers")
    if index < 0:
        return None
    start, size = model.text_adr[index], model.text_size[index]
    raw = model.text_data[start:start + size]
    return json.loads(bytes(raw).rstrip(b"\0").decode("utf-8"))
