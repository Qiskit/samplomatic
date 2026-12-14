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

"""Tests that twirling samples are produced correctly from static circuits."""

from itertools import permutations, product

import numpy as np
from qiskit.circuit import BoxOp, QuantumCircuit
from qiskit.quantum_info import Operator, average_gate_fidelity

from samplomatic.annotations import Twirl
from samplomatic.builders import pre_build
from samplomatic.utils import unbox


def make_circuits():
    for pair1, pair2 in product([[1, 2], [2, 1]], repeat=2):
        for op_name in ["cx", "cz", "ecr", "noop"]:
            circuit = QuantumCircuit(4)
            with circuit.box([Twirl(dressing="left")]):
                getattr(circuit, op_name)(*pair1)
            with circuit.box([Twirl(dressing="right")]):
                getattr(circuit, op_name)(*pair2)

            yield circuit, f"{op_name}_{str(pair1).replace(' ', '')}_{str(pair2).replace(' ', '')}"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(dressing="left")]):
        circuit.cx(1, 0)

    circuit.cx(0, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.cx(1, 0)

    yield circuit, "prop_between_box"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(dressing="left")]):
        circuit.cx(1, 0)

    circuit.cx(1, 0)

    with circuit.box([Twirl(dressing="right")]):
        circuit.cx(1, 0)

    yield circuit, "prop_between_box2"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(dressing="left")]):
        circuit.cx(0, 1)
        circuit.cx(3, 2)
        circuit.cx(2, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "multi_depth_box"

    for dressing_direction in ["left", "right"]:
        circuit = QuantumCircuit(4)
        with circuit.box([Twirl(dressing="left")]):
            circuit.cx(0, 1)
            circuit.cx(3, 2)
            circuit.cx(2, 1)

        with circuit.box([Twirl(dressing=dressing_direction)]):
            circuit.cx(0, 1)
            circuit.cx(2, 3)

        with circuit.box([Twirl(dressing=dressing_direction)]):
            circuit.cx(1, 0)
            circuit.cx(3, 2)

        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1, 2, 3)

        yield circuit, f"multiple_{dressing_direction}_boxes"

    for dressing_direction in ["left", "right"]:
        circuit = QuantumCircuit(4)
        with circuit.box([Twirl(dressing="left")]):
            circuit.cx(1, 0)
            circuit.cz(2, 3)

        with circuit.box([Twirl(dressing=dressing_direction)]):
            circuit.ecr(0, 1)

        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1, 2, 3)

        yield circuit, f"small_{dressing_direction}_box_between_two_bigger_boxes"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(dressing="left")]):
        circuit.noop(0, 1, 2)

    with circuit.box([Twirl(dressing="left")]):
        circuit.noop(3)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(1, 2, 3)

    yield circuit, "non_overlapping_boxes_with_noops"

    circuit = QuantumCircuit(3)
    with circuit.box([Twirl(dressing="left")]):
        circuit.cx(0, 1)

    with circuit.box([Twirl(dressing="left")]):
        circuit.cx(1, 2)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2)

    yield circuit, "non_overlapping_boxes_with_gates"

    circuit = QuantumCircuit(1)
    with circuit.box([Twirl()]):
        circuit.h(0)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0)

    yield circuit, "hadamard_left"

    circuit = QuantumCircuit(1)
    with circuit.box([Twirl()]):
        circuit.noop(0)

    with circuit.box([Twirl(dressing="right")]):
        circuit.h(0)

    yield circuit, "hadamard_right"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl()]):
        circuit.h(0)

    with circuit.box([Twirl()]):
        circuit.cx(0, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    yield circuit, "bell_state_different_boxes"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl()]):
        circuit.h(0)
        circuit.cx(0, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    yield circuit, "bell_state_same_box"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl()]):
        circuit.t(0)
        circuit.h(0)
        circuit.cx(0, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.t(0)
        circuit.t(1)

    yield circuit, "weird_phase_bell_state"

    circuit = QuantumCircuit(5)

    with circuit.box([Twirl()]):
        circuit.rz(np.pi / 2, 0)
        circuit.sx(0)
        circuit.rz(np.pi / 2, 0)
        circuit.cx(0, 3)
        circuit.noop(range(5))

    circuit.cx(0, 1)

    with circuit.box([Twirl(decomposition="rzrx")]):
        circuit.rz(0.123, 2)
        circuit.cx(3, 4)
        circuit.cx(3, 2)
        circuit.noop(1)

    with circuit.box([Twirl()]):
        circuit.cx(0, 1)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(range(5))

    yield circuit, "general_5q_static_circuit"

    circuit = QuantumCircuit(1)
    with circuit.box([Twirl(dressing="left")]):
        circuit.noop(0)
    circuit.x(0)
    circuit.z(0)
    circuit.y(0)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0)

    yield circuit, "propagate_through_invariant_gates"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl(dressing="left")]):
        circuit.noop(0)
    with circuit.box([Twirl(dressing="left")]):
        circuit.noop(1)
    circuit.x(0)
    circuit.x(1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    yield circuit, "propagate_through_merged_invariant_gates"

    for pairs in permutations([(0, 1), (2, 3), (4, 5)]):
        circuit = QuantumCircuit(6)
        with circuit.box([Twirl(dressing="left")]):
            circuit.noop(*range(6))
        with circuit.box([Twirl(dressing="right")]):
            for t, c in pairs:
                circuit.cz(t, c)

        yield circuit, f"r_cz_gates_with_odd_qubit_arrangements_{pairs}"

    for pair in permutations([(0, 3), (1, 4), (2, 5)]):
        circuit = QuantumCircuit(6)
        with circuit.box([Twirl(dressing="left")]):
            for t, c in pair:
                circuit.cz(t, c)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(*range(6))

        yield circuit, f"l_cz_gates_with_odd_qubit_arrangements_{pairs}"

    circuit = QuantumCircuit(2)

    body0 = QuantumCircuit(1)
    box0 = BoxOp(body0, annotations=[Twirl()])
    circuit.append(box0, [0])

    body1 = QuantumCircuit(1)
    box1 = BoxOp(body1, annotations=[Twirl(dressing="right")])
    circuit.append(box1, [0])

    yield circuit, "boxes_with_different_qubits"

    circuit = QuantumCircuit(3)

    body0 = QuantumCircuit(2)
    body0.cx(1, 0)
    box0 = BoxOp(body0, annotations=[Twirl()])
    circuit.append(box0, [2, 0])

    body1 = QuantumCircuit(2)
    box1 = BoxOp(body1, annotations=[Twirl(dressing="right")])
    circuit.append(box1, [0, 2])

    yield circuit, "cx_on_subset_boxop"

    circuit = QuantumCircuit(5)

    body0 = QuantumCircuit(3)
    body0.cx(1, 0)
    body0.cz(0, 2)
    box0 = BoxOp(body0, annotations=[Twirl()])
    circuit.append(box0, [4, 1, 3])

    body1 = QuantumCircuit(3)
    box1 = BoxOp(body1, annotations=[Twirl(dressing="right")])
    circuit.append(box1, [1, 3, 4])

    yield circuit, "cx_and_cz_on_subset_boxop"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cx(0, 1)
        circuit.noop(2, 3)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "local_c1_cx_split"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cx(1, 0)
        circuit.noop(2, 3)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "local_c1_cx_split_opposite"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cx(0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    yield circuit, "local_c1_cx_pure_c1"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cx(0, 1)
        circuit.noop(2, 3)
    with circuit.box([Twirl(group="local_c1", dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "local_c1_left_right"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cz(0, 1)
        circuit.noop(2, 3)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "local_c1_cz_split"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.ecr(0, 1)
        circuit.noop(2, 3)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "local_c1_ecr_split"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.noop(0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)

    yield circuit, "local_c1_noop_fallback"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cx(0, 1)
        circuit.noop(2, 3)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cx(2, 3)
        circuit.noop(0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "local_c1_multiple_boxes"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="pauli", dressing="left")]):
        circuit.cx(0, 1)
        circuit.noop(2, 3)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.cx(2, 3)
        circuit.noop(0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1, 2, 3)

    yield circuit, "mixed_pauli_local_c1"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl(group="local_c1", dressing="left")]):
        circuit.noop(0, 1, 2, 3)
    with circuit.box([Twirl(group="local_c1", dressing="right")]):
        circuit.cx(0, 1)
        circuit.noop(2, 3)

    yield circuit, "local_c1_right_dressed_cx"

    circuit = QuantumCircuit(4, 2)
    with circuit.box([Twirl(group="balanced_pauli", dressing="left")]):
        circuit.cx(0, 1)
        circuit.cx(2, 3)
        circuit.cx(1, 2)
    with circuit.box([Twirl(group="balanced_pauli", dressing="left")]):
        circuit.cx(1, 3)
    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 1)
    with circuit.box([Twirl(group="balanced_pauli", dressing="right")]):
        circuit.cx(3, 2)

    yield circuit, "balanced_pauli"

    # 1Q Clifford gates in PROPAGATE mode (between two multi-qubit gates in the same Twirl box)
    for gate_name in ["sx", "s", "sdg", "sxdg"]:
        circuit = QuantumCircuit(3)
        with circuit.box([Twirl(dressing="left")]):
            circuit.cz(0, 1)
            getattr(circuit, gate_name)(1)
            circuit.cz(1, 2)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1, 2)
        yield circuit, f"propagate_1q_clifford_{gate_name}"

    # rz at Clifford angles resolved and canonicalized via _resolve_to_clifford_gate
    for angle, label in [(np.pi / 2, "pi_over_2"), (3 * np.pi / 2, "3pi_over_2")]:
        circuit = QuantumCircuit(3)
        with circuit.box([Twirl(dressing="left")]):
            circuit.cz(0, 1)
            circuit.rz(angle, 1)
            circuit.cz(1, 2)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1, 2)
        yield circuit, f"propagate_rz_{label}"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl()]):
        circuit.rzz(np.pi / 2, 0, 1)
        circuit.rzz(np.pi / 2, 2, 3)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(0, 3)
        circuit.rzz(-np.pi / 2, 1, 2)

    yield circuit, "rzz_pauli_half_pi"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl("local_c1")]):
        circuit.rzz(np.pi / 2, 0, 1)
        circuit.rzz(np.pi / 2, 2, 3)

    with circuit.box([Twirl("local_c1")]):
        circuit.noop(0, 3)
        circuit.rzz(-np.pi / 2, 1, 2)

    with circuit.box([Twirl(dressing="right")]):
        circuit.noop(range(4))

    yield circuit, "rzz_local_c1_half_pi"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl("local_pauli")]):
        circuit.rzz(np.pi / 4, 0, 1)
        circuit.rzz(np.pi / 3, 2, 3)

    with circuit.box([Twirl("phase", dressing="right")]):
        circuit.noop(range(4))

    yield circuit, "rzz_non_clifford_bound_angles"

    circuit = QuantumCircuit(4)
    with circuit.box([Twirl("local_pauli")]):
        circuit.rzz(np.pi / 4, 0, 1)
        circuit.cz(2, 3)

    with circuit.box([Twirl("phase", dressing="right")]):
        circuit.noop(range(2))

    with circuit.box([Twirl("pauli", dressing="right")]):
        circuit.noop(range(2, 4))

    yield circuit, "rzz_non_clifford_bound_angle_and_cz"

    circuit = QuantumCircuit(5)
    with circuit.box([Twirl("local_pauli")]):
        circuit.rzz(np.pi / 4, 0, 1)
        circuit.cz(2, 3)
        circuit.cz(3, 4)

    with circuit.box([Twirl("phase", dressing="right")]):
        circuit.noop(range(2))

    with circuit.box([Twirl("pauli", dressing="right")]):
        circuit.noop(range(2, 5))

    yield circuit, "rzz_non_clifford_bound_angle_and_cz_overlap"

    for gate_name, params0, params1 in [
        ("ry", (0.3,), (0.5,)),
        ("p", (0.3,), (0.5,)),
        ("u", (0.1, 0.2, 0.3), (0.4, 0.5, 0.6)),
        ("r", (0.2, 0.4), (0.7, 0.9)),
    ]:
        circuit = QuantumCircuit(2)
        with circuit.box([Twirl()]):
            getattr(circuit, gate_name)(*params0, 0)
            getattr(circuit, gate_name)(*params1, 1)
            circuit.cz(0, 1)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1)

        yield circuit, f"distinct_bound_{gate_name}_left_dressed"

    circuit = QuantumCircuit(2)
    with circuit.box([Twirl()]):
        circuit.noop(0, 1)
    with circuit.box([Twirl(dressing="right")]):
        circuit.cz(0, 1)
        circuit.ry(0.3, 0)
        circuit.ry(0.5, 1)

    yield circuit, "distinct_bound_ry_right_dressed"


def pytest_generate_tests(metafunc):
    if "circuit" in metafunc.fixturenames:
        circuits, descriptions = zip(*make_circuits())
        metafunc.parametrize("circuit", list(circuits), ids=descriptions)


def test_sampling(circuit, save_plot):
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

    samplex_input = samplex.inputs()
    samplex_output = samplex.sample(samplex_input, num_randomizations=10)
    parameter_values = samplex_output["parameter_values"]

    assert parameter_values.dtype == np.float32

    expected_op = Operator(unbox(circuit))
    for row in parameter_values:
        op = Operator(template.assign_parameters(row))
        assert np.allclose(f := average_gate_fidelity(expected_op, op), 1), f
