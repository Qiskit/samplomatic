# This code is a Qiskit project.
#
# (C) Copyright IBM 2025-2026.
#
# This code is licensed under the Apache License, Version 2.0. You may
# obtain a copy of this license in the LICENSE.txt file in the root directory
# of this source tree or at http://www.apache.org/licenses/LICENSE-2.0.
#
# Any modifications or derivative works of this code must retain this
# copyright notice, and modified files need to carry a notice indicating
# that they have been altered from the originals.

"""Internal helpers for Clifford rotation angles."""

import numpy as np
from qiskit.circuit import Gate


def clifford_rotation_index(gate: Gate) -> int | None:
    """Return the quarter-turn index modulo four for a bound Clifford rotation.

    Use a fixed angular tolerance after reducing modulo 2π, rather than a relative
    tolerance that grows with the unreduced angle.
    """
    if gate.is_parameterized():
        return None

    angle = float(gate.params[0])
    if not np.isfinite(angle):
        return None

    angle %= 2 * np.pi
    quarter_turn = round(angle / (np.pi / 2))
    if np.isclose(angle, quarter_turn * np.pi / 2, rtol=0, atol=1e-10):
        return quarter_turn % 4
    return None
