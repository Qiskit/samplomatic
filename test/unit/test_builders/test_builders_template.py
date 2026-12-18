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

"""Test BoxBuilder for Templates"""

from qiskit.circuit import Parameter, QuantumCircuit
from qiskit.circuit.classical.expr import Stretch

from samplomatic.annotations import Twirl
from samplomatic.builders import pre_build
from samplomatic.builders.template_state import TemplateState, param_counter


class TestTemplateState:
    """Test the template state class."""

    def test_qubits(self):
        """Test the qubits method."""
        state = TemplateState.construct_for_circuit(QuantumCircuit(4))
        assert state.qubits() == state.template.qubits
        assert state.qubits([]) == []
        assert state.qubits([0, 3]) == [state.template.qubits[i] for i in [0, 3]]

        new_state = state.remap({state.template.qubits[2]: 1})
        assert len(new_state.qubits()) == 1
        assert new_state.qubits() == [state.template.qubits[2]]

    def test_stretch(self):
        """Test that stretches are added appropriately."""
        circuit = QuantumCircuit(2)
        x = circuit.add_stretch("x")
        circuit.delay(x, 0)
        circuit.x(0)
        circuit.delay(x, 0)
        circuit.measure_all()

        state = TemplateState.construct_for_circuit(circuit)

        assert state.template.num_stretches == 1

        stretch = next(state.template.iter_stretches())
        assert stretch == circuit.get_stretch("x")

    def test_rescoped_stretch(self):
        """Test that stretches with the same name in different scopes do not overlap."""
        circuit = QuantumCircuit(1)
        state = TemplateState.construct_for_circuit(circuit)

        new_state = state.remap({state.template.qubits[0]: 0}, 0)
        new_new_state = new_state.remap({0: 0}, 1)
        new_new_state.add_stretches([Stretch.new("x")])  # scope 0.1
        new_state.add_stretches([Stretch.new("x")])  # scope 0

        new_state = state.remap({state.template.qubits[0]: 0}, 2)  # scope 2
        new_state.add_stretches([stretch := Stretch.new("x")])

        new_state = new_state.remap({0: 0}, 0)
        new_state.add_stretches([stretch])  # scope 2.0, but this stretch added in outer scope

        assert {s.name for s in state.stretch_map.values()} == {"0.x", "0.1.x", "2.x"}


class TestTemplateBuilder:
    """Test strictly the template aspects of build."""

    def test_empty(self):
        """Test building an empty circuit."""
        template_state, _ = pre_build(QuantumCircuit())
        template = template_state.finalize()

        assert template.num_qubits == 0
        assert template.num_clbits == 0
        assert template.num_parameters == 0
        assert not template.data

    def test_no_box(self):
        """Test building a circuit with no boxes."""
        circuit = QuantumCircuit(2)
        circuit.h(0)
        circuit.rz(Parameter("a") + Parameter("b"), 0)
        circuit.barrier(0, 1)
        circuit.cx(0, 1)
        circuit.measure_all()

        template_state, _ = pre_build(circuit)
        template = template_state.finalize()

        assert template.num_qubits == 2
        assert template.num_clbits == 2
        assert [p.name for p in template.parameters] == ["p0"]

        for instr0, instr1 in zip(circuit, template):
            assert instr0.operation.name == instr1.operation.name

            for q0, q1 in zip(instr0.qubits, instr1.qubits):
                assert circuit.find_bit(q0).index == template.find_bit(q1).index

            for q0, q1 in zip(instr0.clbits, instr1.clbits):
                assert circuit.find_bit(q0).index == template.find_bit(q1).index

    def test_box_no_annotations(self):
        """Test building a circuit with a box that has no annotations."""
        circuit = QuantumCircuit(2)

        with circuit.box():
            circuit.h(0)

        circuit.rz(Parameter("a") + Parameter("b"), 0)

        with circuit.box():
            circuit.cx(0, 1)

        circuit.measure_all()

        template_state, _ = pre_build(circuit)
        template = template_state.finalize()

        assert template.num_qubits == 2
        assert template.num_clbits == 2
        assert [p.name for p in template.parameters] == ["p00"]

        expected_circuit = QuantumCircuit(2)
        expected_circuit.barrier(0)
        expected_circuit.h(0)
        expected_circuit.barrier(0)
        expected_circuit.rz(Parameter("a") + Parameter("b"), 0)
        expected_circuit.barrier(0, 1)
        expected_circuit.cx(0, 1)
        expected_circuit.barrier(0, 1)
        expected_circuit.measure_all()

        for instr0, instr1 in zip(expected_circuit, template):
            assert instr0.operation.name == instr1.operation.name

            for q0, q1 in zip(instr0.qubits, instr1.qubits):
                assert circuit.find_bit(q0).index == template.find_bit(q1).index

            for q0, q1 in zip(instr0.clbits, instr1.clbits):
                assert circuit.find_bit(q0).index == template.find_bit(q1).index

    def test_box_left_right(self):
        """Test putting the dressing on different sides of a box."""
        circuit = QuantumCircuit(2)
        with circuit.box([Twirl(dressing="left")]):
            circuit.cx(0, 1)
        with circuit.box([Twirl(dressing="right")]):
            circuit.cx(0, 1)
        circuit.measure_all()

        template_state, _ = pre_build(circuit)
        template = template_state.finalize()

        assert template.num_qubits == 2
        assert template.num_clbits == 2
        assert [p.name for p in template.parameters] == [f"p{str(i).zfill(2)}" for i in range(12)]

        expected_names = ["barrier"]
        expected_names += ["rz", "sx", "rz", "sx", "rz"]
        expected_names += ["rz", "sx", "rz", "sx", "rz"]
        expected_names += ["barrier", "cx", "barrier"]
        expected_names += ["barrier", "cx", "barrier"]
        expected_names += ["rz", "sx", "rz", "sx", "rz"]
        expected_names += ["rz", "sx", "rz", "sx", "rz"]
        expected_names += ["barrier"]

        for idx, (instr, name) in enumerate(zip(template, expected_names)):
            assert instr.name == name, f"Instruction {idx}"

    def test_box_stretches(self):
        """Test boxes with stretches."""
        circuit = QuantumCircuit(2)
        with circuit.box([Twirl()]):
            x = circuit.add_stretch("x")
            circuit.delay(x)
            circuit.measure_all()

        with circuit.box([Twirl()]):
            x = circuit.add_stretch("x")
            circuit.delay(x)
            circuit.measure_all()

        x = circuit.add_stretch("x")
        circuit.delay(x)
        circuit.measure_all()

        template_state, _ = pre_build(circuit)
        template = template_state.finalize()

        assert template.num_stretches == 3
        assert {s.name for s in template.iter_stretches()} == {"0.x", "1.x", "x"}
        assert template.get_stretch("x") == x

    def test_outer_stretch_used_in_box(self):
        """Test that a stretch declared in the outer circuit is not rescoped."""
        circuit = QuantumCircuit(2)
        x = circuit.add_stretch("x")
        with circuit.box([Twirl()]):
            circuit.delay(x, 0)
            circuit.cx(0, 1)
        circuit.measure_all()

        template_state, _ = pre_build(circuit)
        template = template_state.finalize()

        assert template.num_stretches == 1
        assert template.get_stretch("x") == x

    def test_box_decomposition(self):
        """Test decomposition modes of a box."""
        circuit = QuantumCircuit(2)
        circuit.h(0)
        with circuit.box([Twirl(decomposition="rzrx")]):
            circuit.cx(0, 1)

        circuit.rz(Parameter("c"), 0)

        with circuit.box([Twirl(decomposition="rzsx", dressing="right")]):
            circuit.cx(0, 1)

        circuit.measure_all()

        template_state, _ = pre_build(circuit)
        template = template_state.finalize()

        assert template.num_qubits == 2
        assert template.num_clbits == 2
        assert [p.name for p in template.parameters] == [f"p{str(i).zfill(2)}" for i in range(13)]

        expected_names = ["h"]

        expected_names += ["barrier"]
        expected_names += ["rz", "rx", "rz"] * 2 + ["barrier", "cx"]
        expected_names += ["barrier"]

        expected_names += ["rz"]

        expected_names += ["barrier"]
        expected_names += ["cx", "barrier"] + ["rz", "sx", "rz", "sx", "rz"] * 2
        expected_names += ["barrier"]

        expected_names += ["barrier"] + ["measure"] * 4

        for idx, (instr, name) in enumerate(zip(template, expected_names)):
            assert instr.operation.name == name, f"Instruction {idx}"

    def test_general_5q_static_circuit(self):
        """Test with a general static circuit of 5 qubits"""
        circuit = QuantumCircuit(5)
        with circuit.box([Twirl()]):
            circuit.rz(0.5, 0)
            circuit.sx(0)
            circuit.rz(0.5, 0)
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

        circuit.measure_all()

        template_state, _ = pre_build(circuit)
        template = template_state.finalize()

        assert template.num_qubits == 5
        assert template.num_clbits == 5

        # Verify that we get the expected number of operations
        ops_count = template.count_ops()
        # 3 boxes of rzsx for a total of 12 qubits, 1 box of rzrx for a total of 4 qubits.
        assert ops_count["rz"] == 44  # 12 * 3 + 4 * 2
        assert ops_count["rx"] == 4  # 4 * 1
        assert ops_count["sx"] == 24  # 12 * 2
        assert ops_count["barrier"] == 13  # 3 * 4 boxes + 1 for measure all
        assert ops_count["cx"] == 5  # as in the original circuit
        assert ops_count["measure"] == 5  # as in the original circuit
        assert len(ops_count) == 6

        # Verify that we get the expected number of parameters
        assert len(template.parameters) == 48  # One parameter per rz\rx gate

    def test_parametric_gates_with_fixed_params(self):
        """Test that parametric gates with fixed parameters do not cause building to fail."""
        circuit = QuantumCircuit(2)
        circuit.rzz(0.0, 0, 1)
        _, samplex = pre_build(circuit)
        samplex.finalize()

        circuit = QuantumCircuit(2)
        circuit.rz(0.0, 0)
        _, samplex = pre_build(circuit)
        samplex.finalize()

        circuit = QuantumCircuit(2)
        circuit.rz(Parameter("p"), 0)
        circuit.rzz(0.0, 0, 1)
        _, samplex = pre_build(circuit)
        samplex.finalize()

    def test_partially_parametric_gates(self):
        """Test gates that mix symbolic and bound parameters.

        Only the symbolic parameters should become template parameters, and the bound ones
        should be kept as they are.
        """
        p = Parameter("p")
        circuit = QuantumCircuit(2)
        circuit.u(p, 0.5, 0.7, 0)
        circuit.r(p, 0.5, 1)
        circuit.cu(p, 0.5, 0.7, 0.1, 0, 1)

        template_state, pre_samplex = pre_build(circuit)
        template = template_state.finalize()
        samplex = pre_samplex.finalize()

        assert [instr.operation.name for instr in template] == ["u", "r", "cu"]
        assert [instr.operation.params[1:] for instr in template] == [
            [0.5, 0.7],
            [0.5],
            [0.5, 0.7, 0.1],
        ]
        assert len(template.parameters) == 3
        assert samplex.num_parameters == 1

    def test_partially_parametric_gate_in_conditional(self):
        """Test a gate that mixes symbolic and bound parameters inside a conditional."""
        circuit = QuantumCircuit(2, 2)
        with circuit.box([Twirl(dressing="left")]):
            circuit.h(0)
            circuit.noop(1)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1)
        circuit.measure(0, 0)
        with circuit.if_test((circuit.clbits[0], 1)):
            circuit.u(Parameter("p"), 0.5, 0.7, 1)

        template_state, pre_samplex = pre_build(circuit)
        template = template_state.finalize()
        samplex = pre_samplex.finalize()

        (if_else,) = [instr for instr in template if instr.operation.name == "if_else"]
        (u_gate,) = if_else.operation.params[0]
        assert u_gate.operation.params[1:] == [0.5, 0.7]
        assert samplex.num_parameters == 1


class TestParamCounter:
    """Test the estimate for maximum of parameters in a template circuit."""

    def test_empty_circuit(self):
        circuit = QuantumCircuit(1)
        assert sum(param_counter(circuit)) == 0

    def test_many_parameters_outside_boxes(self):
        num_params = 6
        circuit = QuantumCircuit(1)
        parameter = Parameter("a")
        for _ in range(num_params):
            circuit.rx(parameter, 0)

        assert sum(param_counter(circuit)) == 6 * 3

    def test_boxes_and_parameters(self):
        circuit = QuantumCircuit(2)
        circuit.rx(Parameter("a"), 0)
        with circuit.box():
            circuit.rx(Parameter("b"), 0)
            circuit.noop(1)
        circuit.rx(Parameter("c"), 0)

        # three each for the rxs at the end, 5 parameters * 2 qubits for the box
        assert list(param_counter(circuit)) == [3, 10, 3]
