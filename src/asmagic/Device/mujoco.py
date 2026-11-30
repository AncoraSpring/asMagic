"""Generate an MJCF body rooted at device 01 without importing MuJoCo."""

from html import escape

from .catalog import list_definitions, get_model
from .frames import DeviceFrames
from .geometry import Transform, finite_number


def _values(items) -> str:
    return " ".join(f"{value:.12g}" for value in items)


def mujoco_body_xml(
    frames: DeviceFrames,
    sim_from_01: Transform,
    *,
    name: str = "iphone",
    mocap: bool = True,
    site_size_m: float = .002,
) -> str:
    """Return one MJCF body with origin 01, nominal box and base-frame sites.

    ``sim_from_01`` explicitly maps the current device 01 into the simulation
    world. Body thickness extends behind the screen (negative local Z). Named
    sites ``<name>_01``, ``<name>_03``, etc. retain each base frame's axes.
    The body is geometric; mass/inertia and contact properties are not a
    measured physical iPhone model. Set ``mocap=False`` for a fixed MJCF body.
    """
    if not isinstance(frames, DeviceFrames) or not isinstance(sim_from_01, Transform):
        raise TypeError("frames must be DeviceFrames and sim_from_01 must be Transform")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be a nonempty string")
    if not isinstance(mocap, bool):
        raise TypeError("mocap must be bool")
    site_size_m = finite_number(site_size_m, "site_size_m")
    if site_size_m <= 0:
        raise ValueError("site_size_m must be positive")
    dimensions = get_model(frames.model_key, revision=frames.definition_revision)["dimensions"]
    width, height = dimensions["width_m"], dimensions["height_m"]
    if frames.orientation.is_landscape:
        width, height = height, width
    thickness = dimensions.get("body_thickness_m")
    if thickness is None:
        raise ValueError("model has no nominal body thickness")
    body_name = escape(name, quote=True)
    out = [f'<body name="{body_name}" mocap="{str(mocap).lower()}" '
           f'pos="{_values(sim_from_01.translation)}" '
           f'quat="{_values(sim_from_01.quaternion_wxyz)}">',
           f'<geom type="box" pos="0 0 {-thickness/2:.12g}" '
           f'size="{_values((width/2, height/2, thickness/2))}" rgba=".18 .24 .3 1"/>']
    for definition in list_definitions(frames.model_key, revision=frames.definition_revision, defined_only=True):
        code = definition.removeprefix(frames.model_key + "_")
        if len(code) != 2:
            continue
        local = frames.resolve_frame(definition).T_01_from_frame
        out.append(f'<site name="{body_name}_{code}" pos="{_values(local.translation)}" '
                   f'quat="{_values(local.quaternion_wxyz)}" size="{site_size_m:.12g}" '
                   'rgba=".2 .6 1 1"/>')
    out.append('</body>')
    return "\n".join(out)
