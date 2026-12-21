# This code is a Qiskit project.
#
# (C) Copyright IBM 2025, 2026.
#
# This code is licensed under the Apache License, Version 2.0. You may
# obtain a copy of this license in the LICENSE.txt file in the root directory
# of this source tree or at http://www.apache.org/licenses/LICENSE-2.0.
#
# Any modifications or derivative works of this code must retain this
# copyright notice, and modified files need to carry a notice indicating
# that they have been altered from the originals.

"""Test that templates keep the control state of gates"""

import pytest
from qiskit.circuit import Parameter, QuantumCircuit
from qiskit.circuit.library import CPhaseGate, CRXGate, CRYGate, CRZGate
from qiskit.quantum_info import Operator

from samplomatic.annotations import Twirl
from samplomatic.builders import pre_build


@pytest.mark.parametrize("ctrl_state", [0, 1])
@pytest.mark.parametrize("gate_type", [CPhaseGate, CRXGate, CRYGate, CRZGate])
def test_parametric_gates_keep_control_state(gate_type, ctrl_state):
    """Test that open controls stay open, also inside of a conditional."""
    gate = gate_type(Parameter("p"), ctrl_state=ctrl_state)
    circuit = QuantumCircuit(2, 1)
    with circuit.box([Twirl(dressing="left")]):
        circuit.noop(0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)
    circuit.append(gate, [0, 1])
    circuit.measure(0, 0)
    with circuit.if_test((circuit.clbits[0], 1)):
        circuit.append(gate, [0, 1])

    template_state, _ = pre_build(circuit)
    template = template_state.finalize()

    (if_else,) = template.get_instructions("if_else")
    template_gates = [
        instr.operation
        for instr in [*template, *if_else.operation.blocks[0]]
        if isinstance(instr.operation, gate_type)
    ]
    assert len(template_gates) == 2
    for template_gate in template_gates:
        assert template_gate.ctrl_state == ctrl_state
        bound = QuantumCircuit(2)
        bound.append(template_gate, [0, 1])
        bound.assign_parameters([0.7], inplace=True)
        assert Operator(bound) == Operator(gate_type(0.7, ctrl_state=ctrl_state))
