"""Checks on the manufactured solid, independent of viewer rendering."""

from dataclasses import replace
from itertools import product

import numpy as np
import pytest
import trimesh

from asmagic.Cube.geometry import CubeSpec, build_mesh, corner_centers, corner_normals, export_stl


def _m3_spec(**changes):
    """Retain coverage of the earlier 6 mm flats with explicitly sized hardware."""
    return replace(CubeSpec(flat_diameter=6, insert_diameter=4.2, insert_depth=3,
                            clearance=.15, socket_diameter=5), **changes)


def _component_count(mesh):
    """Union-find avoids optional scipy/networkx graph engines."""
    parents = list(range(len(mesh.vertices)))
    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    for a, b, c in mesh.faces:
        parents[find(int(a))] = find(int(b))
        parents[find(int(b))] = find(int(c))
    return len({find(i) for i in range(len(parents))})


def test_face_distance_and_closed_connected_surface():
    for size in (20, 40, 70):
        spec = _m3_spec(size=size) if size == 20 else CubeSpec(size=size)
        mesh = build_mesh(spec)
        assert mesh.is_watertight
        assert mesh.is_winding_consistent
        assert mesh.volume > 0
        assert _component_count(mesh) == 1
        np.testing.assert_allclose(mesh.bounds, ((-size / 2,) * 3, (size / 2,) * 3), atol=1e-5)


@pytest.mark.parametrize("corner_cuts", (True, False))
def test_all_twelve_edge_sections_are_circular_cylindrical_fillets(corner_cuts):
    spec = CubeSpec(corner_cuts=corner_cuts)
    mesh = build_mesh(spec)
    radius = spec.edge_radius
    inner = spec.size / 2 - radius
    for axis in range(3):
        transverse = [index for index in range(3) if index != axis]
        for axial_position in (-inner * .45, 0, inner * .45):
            normal = np.eye(3)[axis]
            section = trimesh.intersections.mesh_plane(mesh, normal, normal * axial_position)
            for signs in product((-1, 1), repeat=2):
                local = section[:, :, transverse] * signs - inner
                arc = local[np.all(local >= -1e-6, axis=(1, 2))]
                arc = arc[np.linalg.norm(arc[:, 1] - arc[:, 0], axis=1) > 1e-7]
                assert len(arc) > 0
                midpoints = arc.mean(axis=1)
                samples = np.concatenate((arc.reshape(-1, 2), midpoints))
                # A flat 45-degree bevel misses this circle by millimeters;
                # the default tessellation stays within six micrometers.
                np.testing.assert_allclose(np.linalg.norm(samples, axis=1), radius, atol=.006)
                tangent = arc[:, 1] - arc[:, 0]
                outward = np.column_stack((-tangent[:, 1], tangent[:, 0]))
                outward *= np.where(np.sum(outward * midpoints, axis=1) < 0, -1, 1)[:, None]
                angles = np.unique(np.round(np.degrees(np.arctan2(outward[:, 1], outward[:, 0])), 3))
                assert len(angles) >= 20
                assert angles[0] < 2.1 and angles[-1] > 87.9
                assert np.max(np.diff(angles)) < 4.1


@pytest.mark.parametrize("corner_cuts", (True, False))
def test_all_eight_corner_patches_are_spherical_surfaces(corner_cuts):
    spec = CubeSpec(corner_cuts=corner_cuts)
    mesh = build_mesh(spec)
    radius = spec.edge_radius
    inner = spec.size / 2 - radius
    for signs in product((-1, 1), repeat=3):
        center = np.asarray(signs) * inner
        local = mesh.triangles - center
        in_octant = np.all(local * signs > 1e-6, axis=(1, 2))
        outer = np.all(np.abs(np.linalg.norm(local, axis=2) - radius) < .025, axis=1)
        curved = in_octant & outer
        if corner_cuts:
            diagonal = np.asarray(signs) / np.sqrt(3)
            # The intentional circular insert flat is planar; the surrounding
            # corner must retain its spherical curvature.
            curved &= np.abs(mesh.triangles_center @ diagonal - spec.corner_offset) > .01
        radial = mesh.triangles_center[curved] - center
        assert len(radial) > 0
        np.testing.assert_allclose(np.linalg.norm(radial, axis=1), radius, atol=.015)
        unit = radial / np.linalg.norm(radial, axis=1)[:, None]
        normals = mesh.face_normals[curved]
        assert np.linalg.matrix_rank(normals) == 3
        assert len(np.unique(np.round(normals, 3), axis=0)) >= 24
        assert np.min(np.sum(normals * unit, axis=1)) > np.cos(np.radians(2.1))


@pytest.mark.parametrize("flat_diameter", (6, 8, 9.3))
def test_eight_circular_spherical_corner_sections(flat_diameter):
    spec = _m3_spec(flat_diameter=flat_diameter)
    mesh = build_mesh(spec)
    for normal, center in zip(corner_normals(), corner_centers(spec)):
        # Vertices of the annular face live precisely on the trimming plane.
        plane = np.abs(mesh.vertices @ normal - spec.corner_offset) < 1e-4
        radii = np.linalg.norm(mesh.vertices[plane] - center, axis=1)
        assert len(radii) >= spec.segments // 2
        assert radii.max() == pytest.approx(flat_diameter / 2, abs=0.035)
        assert radii.min() == pytest.approx(spec.insert_bore_diameter / 2, abs=1e-4)
        # The full circle must remain within the spherical corner's octant.
        sphere_center = np.sign(normal) * (spec.size / 2 - spec.edge_radius)
        outer = mesh.vertices[plane][radii > flat_diameter / 2 - 0.06]
        assert np.all((outer - sphere_center) * np.sign(normal) > 0)


def _axial_surface_coordinates(mesh, normal, offset=None):
    """Intersect a body diagonal against triangles without optional rtree."""
    origin = -normal * 100 + (np.zeros(3) if offset is None else offset)
    triangles = mesh.triangles
    edge1 = triangles[:, 1] - triangles[:, 0]
    edge2 = triangles[:, 2] - triangles[:, 0]
    p = np.cross(np.broadcast_to(normal, edge2.shape), edge2)
    determinant = np.einsum("ij,ij->i", edge1, p)
    usable = np.abs(determinant) > 1e-9
    inv = np.zeros_like(determinant)
    inv[usable] = 1 / determinant[usable]
    tvec = origin - triangles[:, 0]
    u = np.einsum("ij,ij->i", tvec, p) * inv
    q = np.cross(tvec, edge1)
    v = np.einsum("j,ij->i", normal, q) * inv
    distance = np.einsum("ij,ij->i", edge2, q) * inv
    hit = usable & (u >= -1e-7) & (v >= -1e-7) & (u + v <= 1 + 1e-7) & (distance >= 0)
    return np.unique(np.round(distance[hit] - 100, decimals=5))


def test_blind_pocket_has_correct_bottom_depth_on_each_diagonal():
    spec = CubeSpec()
    assert spec.flat_diameter == 10
    assert spec.insert_diameter == 8
    assert spec.insert_depth == 6
    assert spec.insert_bore_diameter == pytest.approx(7.6)
    mesh = build_mesh(spec)
    bottom = spec.corner_offset - spec.insert_depth
    for normal in corner_normals()[:4]:
        np.testing.assert_allclose(_axial_surface_coordinates(mesh, normal), (-bottom, bottom), atol=2e-5)


@pytest.mark.parametrize("allowance,diameter", ((-.2, 7.6), (0, 8), (.15, 8.3)))
def test_signed_radial_allowance_sets_actual_insert_pilot_diameter(allowance, diameter):
    spec = CubeSpec(clearance=allowance)
    mesh = build_mesh(spec)
    assert spec.insert_bore_diameter == pytest.approx(diameter)
    for normal, center in zip(corner_normals(), corner_centers(spec)):
        plane = np.abs(mesh.vertices @ normal - spec.corner_offset) < 1e-4
        radii = np.linalg.norm(mesh.vertices[plane] - center, axis=1)
        assert radii.min() == pytest.approx(diameter / 2, abs=1e-4)


@pytest.mark.parametrize("depth", (1, 3, 7))
def test_insert_depth_changes_hole_bottom_without_moving_corner_flats(depth):
    spec = CubeSpec(insert_depth=depth)
    mesh = build_mesh(spec)
    bottom = spec.corner_offset - depth
    for normal, center in zip(corner_normals(), corner_centers(spec)):
        np.testing.assert_allclose(_axial_surface_coordinates(mesh, normal), (-bottom, bottom), atol=2e-5)
        on_flat = np.abs(mesh.vertices @ normal - spec.corner_offset) < 1e-4
        radii = np.linalg.norm(mesh.vertices[on_flat] - center, axis=1)
        assert radii.max() == pytest.approx(spec.flat_diameter / 2, abs=.035)


def test_disabling_corner_cuts_restores_spherical_caps_and_removes_seat_holes():
    cut_spec = CubeSpec()
    solid_spec = replace(cut_spec, corner_cuts=False)
    cut, solid = build_mesh(cut_spec), build_mesh(solid_spec)
    assert solid.is_watertight and solid.is_winding_consistent
    assert _component_count(solid) == 1
    assert solid.volume > cut.volume
    np.testing.assert_allclose(solid.extents, (40, 40, 40), atol=1e-5)
    for normal in corner_normals():
        hits = _axial_surface_coordinates(solid, normal)
        assert len(hits) == 2
        assert hits[0] < -cut_spec.corner_offset
        assert hits[1] > cut_spec.corner_offset
        np.testing.assert_allclose(hits, (-solid_spec.corner_offset, solid_spec.corner_offset), atol=.025)


def test_small_uncut_cube_ignores_stored_hardware_dimensions():
    ordinary = CubeSpec(size=5, corner_cuts=False)
    stored_hardware = replace(ordinary, flat_diameter=80, insert_diameter=50, insert_depth=100,
                              socket_diameter=70, clearance=10)
    one, two = build_mesh(ordinary), build_mesh(stored_hardware)
    assert ordinary.edge_radius == pytest.approx(.9)
    assert one.is_watertight and _component_count(one) == 1
    np.testing.assert_allclose(one.extents, (5, 5, 5), atol=1e-5)
    np.testing.assert_array_equal(one.vertices, two.vertices)
    np.testing.assert_array_equal(one.faces, two.faces)
    assert stored_hardware.corner_offset > 0
    with pytest.raises(ValueError):
        replace(stored_hardware, corner_cuts=True)


def test_corner_toggle_preserves_positional_configuration():
    previous = CubeSpec(40, 6, 4.2, 5, .15, (), 5, 96)
    assert previous.corner_cuts is True
    uncut = CubeSpec(40, 6, 4.2, 5, .15, (), 5, 96, False)
    assert uncut.corner_cuts is False and uncut.insert_depth == 5


@pytest.mark.parametrize("pairs", ((0,), True))
def test_socket_access_requires_enabled_corner_cuts(pairs):
    with pytest.raises(ValueError, match="through_pairs require corner_cuts=True"):
        CubeSpec(corner_cuts=False, through_pairs=pairs)


@pytest.mark.parametrize("pairs", ((0,), (1, 3), True))
def test_selected_pairs_are_actually_open_and_unselected_pairs_remain_blind(pairs):
    spec = CubeSpec(through_pairs=pairs)
    mesh = build_mesh(spec)
    assert mesh.is_watertight
    assert _component_count(mesh) == 1
    for i, normal in enumerate(corner_normals()[:4]):
        intersections = _axial_surface_coordinates(mesh, normal)
        if i in spec.through_pairs:
            assert len(intersections) == 0
        else:
            # Other diagonal tunnels cross the centre, but the blind seats
            # must still terminate at solid walls at their nominal depth.
            assert len(intersections) >= 2
            np.testing.assert_allclose(intersections[[0, -1]], (
                -spec.corner_offset + spec.insert_depth,
                spec.corner_offset - spec.insert_depth,
            ), atol=2e-5)


def test_stepped_socket_retains_receiver_seat_and_opens_access_end():
    spec = CubeSpec(through_pairs=(0,))
    mesh = build_mesh(spec)
    centers = corner_centers(spec)
    for i, expected_radius in ((0, spec.insert_bore_diameter / 2), (4, spec.socket_diameter / 2)):
        normal = corner_normals()[i]
        plane = np.abs(mesh.vertices @ normal - spec.corner_offset) < 1e-4
        radii = np.linalg.norm(mesh.vertices[plane] - centers[i], axis=1)
        assert radii.min() == pytest.approx(expected_radius, abs=1e-4)
    normal = corner_normals()[0]
    radial = np.cross(normal, (0, 0, 1))
    radial /= np.linalg.norm(radial)
    radius = (spec.insert_bore_diameter + spec.socket_diameter) / 4
    # Between the two bore radii there must be a full insert_depth of retained
    # receiver wall, while the entire access-side tube remains empty.
    np.testing.assert_allclose(_axial_surface_coordinates(mesh, normal, radial * radius), (
        spec.corner_offset - spec.insert_depth, spec.corner_offset,
    ), atol=2e-5)


def test_export_roundtrip_in_mm_at_print_bed(tmp_path):
    path = export_stl(tmp_path / "nested" / "cube.stl", CubeSpec(size=35, through_pairs=(2,)))
    mesh = trimesh.load_mesh(path)
    assert mesh.is_watertight
    assert _component_count(mesh) == 1
    np.testing.assert_allclose(mesh.extents, (35, 35, 35), atol=1e-5)
    assert mesh.bounds[0, 2] == 0


def test_mesh_returns_independent_copy():
    spec = CubeSpec()
    one = build_mesh(spec)
    one.apply_scale(2)
    np.testing.assert_allclose(build_mesh(spec).extents, (40, 40, 40))


def test_unresolved_corner_flats_reject_insufficient_tessellation():
    spec = CubeSpec(size=120, flat_diameter=6, insert_diameter=4.2,
                    insert_depth=3, segments=32)
    with pytest.raises(ValueError, match=r"segments=32.*6 mm.*120 mm; increase segments"):
        build_mesh(spec)
    assert spec.segments == 32


def test_resolved_small_flats_keep_the_requested_geometry():
    spec = CubeSpec(size=120, flat_diameter=6, insert_diameter=4.2,
                    insert_depth=3, segments=96)
    mesh = build_mesh(spec)
    assert mesh.is_watertight
    for normal, center in zip(corner_normals(), corner_centers(spec)):
        on_flat = np.abs(mesh.vertices @ normal - spec.corner_offset) < 1e-4
        radii = np.linalg.norm(mesh.vertices[on_flat] - center, axis=1)
        assert len(radii) >= 3
        assert radii.max() > spec.insert_bore_diameter / 2 + .1
    # With cuts disabled there is no circular plane to resolve.
    uncut = build_mesh(replace(spec, corner_cuts=False, segments=32))
    assert uncut.is_watertight


def test_pair_normalization():
    assert CubeSpec(through_pairs=True).through_pairs == (0, 1, 2, 3)
    assert CubeSpec(through_pairs=False).through_pairs == ()
    assert CubeSpec(through_pairs=[3, 0, 3]).through_pairs == (0, 3)


@pytest.mark.parametrize("kwargs", [
    {"size": 0}, {"size": float("nan")}, {"flat_diameter": -1},
    {"size": 10}, {"insert_diameter": 10}, {"insert_depth": 100},
    {"clearance": -4}, {"clearance": -5}, {"clearance": float("nan")},
    {"clearance": float("inf")}, {"clearance": True},
    {"segments": 3}, {"segments": 5000},
    {"through_pairs": (4,)}, {"through_pairs": (1.0,)}, {"through_pairs": (True,)},
    {"through_pairs": True, "socket_diameter": 9.5},
    {"through_pairs": True, "socket_diameter": 4},
    {"corner_cuts": 1}, {"corner_cuts": "false"}, {"corner_cuts": None},
    {"corner_cuts": False, "flat_diameter": 0},
])
def test_invalid_or_unmanufacturable_dimensions_are_rejected(kwargs):
    with pytest.raises(ValueError):
        CubeSpec(**kwargs)
