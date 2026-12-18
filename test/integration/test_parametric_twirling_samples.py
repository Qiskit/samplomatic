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

"""Tests that twirling samples are produced correctly from parametric circuits."""

from itertools import product

import numpy as np
from qiskit.circuit import Parameter, QuantumCircuit
from qiskit.quantum_info import Operator, average_gate_fidelity

from samplomatic.annotations import Twirl
from samplomatic.builders import pre_build
from samplomatic.utils import unbox


def make_circuits():
    circuit = QuantumCircuit(1)
    with circuit.box([Twirl()]):
        circuit.rx(Parameter("a"), 0)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0)

    yield circuit, "parametric_x_circuit"

    a = Parameter("a")
    circuit = QuantumCircuit(1)
    circuit.rz(Parameter("e") + a, 0)
    with circuit.box([Twirl()]):
        circuit.rz(a + Parameter("b"), 0)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0)

    circuit.rz(2 * Parameter("c"), 0)
    circuit.rz(a, 0)

    yield circuit, "parametric_expression_circuit"

    a, b = Parameter("a"), Parameter("b")
    circuit = QuantumCircuit(2)
    circuit.u(a, 0.5, 0.7, 0)
    circuit.r(b, 0.5, 1)
    with circuit.box([Twirl()]):
        circuit.cx(0, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    circuit.cu(a, 0.5, 0.7, 0.1, 0, 1)

    yield circuit, "partially_parametric_gates_outside_boxes"

    circuit = QuantumCircuit(3)
    with circuit.box([Twirl()]):
        circuit.rx(Parameter("a"), 0)
        circuit.cx(0, 1)

    with circuit.box([Twirl()]):
        circuit.cx(1, 2)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2)

    yield circuit, "parametric_entangling_circuit"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl(dressing="left")]):
        circuit.rx(np.pi, 0)
        circuit.rx(np.pi / 2, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    yield circuit, "merge_parametric_gate_static_angles"

    a, b = Parameter("a"), Parameter("b")

    for idx, (x, y) in enumerate(product([a, b, a + b], [a, b, a + b])):
        circuit = QuantumCircuit(2)
        with circuit.box([Twirl(dressing="left")]):
            circuit.rx(x, 0)
            circuit.rx(y, 1)

        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1)

        yield circuit, f"merge_parametric_gate_{idx}"

    circuit = QuantumCircuit(1)
    with circuit.box([Twirl()]):
        circuit.noop(0)

    with circuit.box([Twirl(dressing="right")]):
        circuit.rx(Parameter("a"), 0)
        circuit.rz(2 * Parameter("b"), 0)

    yield circuit, "parametric_right_box"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(dressing="left")]):
        circuit.rx(1, 0)
        circuit.rx(a, 1)
        circuit.rx(b, 2)
        circuit.rx(2, 3)

    with circuit.box([Twirl(dressing="right")]):
        circuit.rz(1, 0)
        circuit.rz(a, 1)
        circuit.rz(b, 2)
        circuit.rz(2, 3)

    yield circuit, "merge_mix_static_and_parametric"

    circuit = QuantumCircuit(1)
    with circuit.box([Twirl(group="balanced_pauli")]):
        circuit.rx(Parameter("a"), 0)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0)

    yield circuit, "balanced_pauli_parametric"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl("local_pauli")]):
        circuit.rzz(Parameter("a"), 0, 1)
        circuit.rzz(Parameter("b"), 2, 3)

    with circuit.box([Twirl("phase", dressing="right")]):
        circuit.noop(range(4))

    yield circuit, "rzz_unbound_angles"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl("local_pauli")]):
        circuit.rzz(Parameter("a"), 0, 1)
        circuit.rzz(np.pi / 3, 2, 3)

    with circuit.box([Twirl("phase", dressing="right")]):
        circuit.noop(range(4))

    yield circuit, "rzz_mix_bound_unbound_angles"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_pauli")]):
        circuit.rzz(np.pi / 2, 0, 1)
        circuit.rzz(np.pi / 3, 2, 3)

    with circuit.box([Twirl(group="local_pauli")]):
        circuit.rzz(np.pi / 2, 0, 1)
        circuit.rzz(Parameter("a"), 2, 3)

    with circuit.box([Twirl(group="local_pauli")]):
        circuit.rzz(np.pi / 3, 0, 1)
        circuit.rzz(Parameter("b"), 2, 3)

    with circuit.box([Twirl(group="phase", dressing="right")]):
        circuit.noop(range(4))

    yield circuit, "rzz_bound_clifford_mixed_with_unbound"


def pytest_generate_tests(metafunc):
    if "circuit" in metafunc.fixturenames:
        circuits, descriptions = zip(*make_circuits())
        metafunc.parametrize("circuit", list(circuits), ids=descriptions)


def test_sampling(rng, circuit, save_plot):
    """Test sampling.

    Casts the given ``circuit`` and the twirled circuit into operators, and it compares their
    fidelities.
    """
    save_plot(lambda: circuit.draw("mpl"), "Base Circuit", delayed=True)

    template_state, pre_samplex = pre_build(circuit)
    template = template_state.finalize()
    save_plot(lambda: template.draw("mpl"), "Template Circuit", delayed=True)
    save_plot(lambda: pre_samplex.draw(), "Unfinalized Pre-Samplex", delayed=True)

    samplex = pre_samplex.finalize()
    samplex.finalize()
    save_plot(lambda: pre_samplex.draw(), "Finalized Pre-Samplex", delayed=True)
    save_plot(lambda: samplex.draw(), "Samplex", delayed=True)

    circuit_params = rng.random(len(circuit.parameters))
    samplex_input = samplex.inputs()
    if circuit.num_parameters:
        samplex_input.bind(parameter_values=circuit_params)
    samplex_output = samplex.sample(samplex_input, num_randomizations=10)
    parameter_values = samplex_output["parameter_values"]

    expected_op = Operator(unbox(circuit).assign_parameters(circuit_params))
    for row in parameter_values:
        op = Operator(template.assign_parameters(row))
        assert np.allclose(f := average_gate_fidelity(expected_op, op), 1), f
