# This code is a Qiskit project.
#
# (C) Copyright IBM 2027.
#
# This code is licensed under the Apache License, Version 2.0. You may
# obtain a copy of this license in the LICENSE.txt file in the root directory
# of this source tree or at http://www.apache.org/licenses/LICENSE-2.0.
#
# Any modifications or derivative works of this code must retain this
# copyright notice, and modified files need to carry a notice indicating
# that they have been altered from the originals.

"""Regression tests for RZZ twirling at Clifford angles."""

import numpy as np
import pytest
from qiskit.circuit import Parameter, QuantumCircuit
from qiskit.quantum_info import Operator

from samplomatic import Twirl, build
from samplomatic.exceptions import BuildError
from samplomatic.utils import unbox


@pytest.mark.parametrize("group", ["pauli", "local_pauli", "local_c1"])
@pytest.mark.parametrize("quarter_turn", [0, 1, -1, 2, -2, 3, -3, 4, 5, -5])
def test_rzz_clifford_angles(group, quarter_turn):
    """Check the size of the twirling group and equivalence of the sampled circuits."""
    circuit = QuantumCircuit(2)
    with circuit.box([Twirl(group=group)]):
        circuit.rzz(quarter_turn * np.pi / 2, 0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    template, samplex = build(circuit)
    values = samplex.sample({}, num_randomizations=512, rng=0)["parameter_values"]
    expected_size = 64 if group == "local_c1" and quarter_turn % 2 else 16
    assert len(np.unique(np.round(values, 4), axis=0)) == expected_size

    expected = Operator(unbox(circuit))
    for row in np.unique(values, axis=0):
        assert Operator(template.assign_parameters(row)).equiv(expected, atol=1e-6)


@pytest.mark.parametrize(
    ("group", "angle"),
    [(group, angle) for group in ("local_pauli", "local_c1") for angle in (0, np.pi, 2 * np.pi)]
    + [("local_pauli", angle) for angle in (3 * np.pi / 2, -5 * np.pi / 2)],
)
def test_rzz_with_entangler(group, angle):
    """Supported Clifford RZZ rotations compose with another entangler."""
    circuit = QuantumCircuit(2)
    with circuit.box([Twirl(group=group)]):
        circuit.cx(0, 1)
        circuit.rzz(angle, 0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    template, samplex = build(circuit)
    values = samplex.sample({}, num_randomizations=64, rng=0)["parameter_values"]
    expected = Operator(unbox(circuit))
    for row in values:
        assert Operator(template.assign_parameters(row)).equiv(expected, atol=1e-6)


@pytest.mark.parametrize("group", ["pauli", "local_c1"])
@pytest.mark.parametrize("angle", [np.pi / 4, Parameter("theta")])
def test_non_clifford_rzz_not_accepted(group, angle):
    """Non-Clifford and unbound RZZ rotations still require local Pauli twirling."""
    circuit = QuantumCircuit(2)
    with circuit.box([Twirl(group=group)]):
        circuit.rzz(angle, 0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    with pytest.raises(BuildError, match="Non-Clifford and unbound"):
        build(circuit)
