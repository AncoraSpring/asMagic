"""Dimensionless proportions shared by simulation and printable models.

Every length is a multiple of the origin sphere diameter. Shaft thickness is
independent of the cone radius, so slender axes retain compact 1:1 cone heads.
"""

ORIGIN_RADIUS = 0.5
AXIS_LENGTH = 4.0
# Balanced visual hierarchy: a compact head, a readable shaft, and a distinct
# center sphere. All dimensions remain fixed multiples of the sphere diameter.
HEAD_LENGTH = 0.8
SHAFT_FRACTION = (AXIS_LENGTH - HEAD_LENGTH) / AXIS_LENGTH
HEAD_RADIUS = HEAD_LENGTH / 2.0
SHAFT_RADIUS = 0.18
