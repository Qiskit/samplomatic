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

"""Test PreSamplex"""

import numpy as np
import pytest
from qiskit.circuit import ClassicalRegister, Parameter, QuantumCircuit, QuantumRegister
from qiskit.circuit.library import CXGate, Measure, RXGate, RYGate, RZGate
from qiskit.converters import circuit_to_dag
from qiskit.dagcircuit import DAGOpNode
from rustworkx import topological_sort

from samplomatic.annotations import Twirl
from samplomatic.builders import pre_build
from samplomatic.builders.specs import InstructionMode
from samplomatic.constants import Direction
from samplomatic.exceptions import SamplexBuildError
from samplomatic.optionals import HAS_PLOTLY
from samplomatic.partition import QubitIndicesPartition, QubitPartition, SubsystemIndicesPartition
from samplomatic.pre_samplex import PreSamplex
from samplomatic.pre_samplex.graph_data import PreCollect, PreEmit, PrePropagate, PreReset
from samplomatic.pre_samplex.pre_samplex import DanglerMatch, DanglerType
from samplomatic.samplex.nodes.pauli_past_clifford_node import PauliPastCliffordNode
from samplomatic.samplex.nodes.slice_register_node import SliceRegisterNode
from samplomatic.synths.rzsx_synth import RzSxSynth
from samplomatic.virtual_registers import PauliRegister, VirtualType


class TestDanglers:
    """Test danglers handling"""

    def test_add_then_find_danglers(self):
        """Test that added danglers are then found"""
        qreg = QuantumRegister(2)
        qubit_idxs = QubitIndicesPartition.from_elements([0, 1])
        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        node_id = pre_samplex.graph.add_node(
            PreCollect(qubit_idxs, Direction.LEFT, RzSxSynth(), [])
        )

        pre_samplex.add_dangler([0], node_id, DanglerType.REQUIRED)
        pre_samplex.add_dangler([1], node_id, DanglerType.OPTIONAL)

        # Only REQUIRED
        match = DanglerMatch(dangler_type=DanglerType.REQUIRED)
        qubit_0 = QubitIndicesPartition.from_elements([0])
        assert list(pre_samplex.find_danglers(match, qubit_0)) == [(node_id, qubit_0)]
        # Only OPTIONAL
        match = DanglerMatch(dangler_type=DanglerType.OPTIONAL)
        qubit_1 = QubitIndicesPartition.from_elements([1])
        assert list(pre_samplex.find_danglers(match, qubit_1)) == [(node_id, qubit_1)]
        # All
        match = DanglerMatch(dangler_type=None)
        assert list(pre_samplex.find_danglers(match, qubit_0)) == [(node_id, qubit_0)]
        assert list(pre_samplex.find_danglers(match, qubit_idxs)) == [(node_id, qubit_idxs)]

    def test_add_then_find_remove_danglers(self):
        """Test that added danglers are then found and removed"""
        qreg = QuantumRegister(2)
        qubit_idxs = QubitIndicesPartition.from_elements([0, 1])
        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        node_id = pre_samplex.graph.add_node(
            PreCollect(qubit_idxs, Direction.LEFT, RzSxSynth(), [])
        )

        pre_samplex.add_dangler([0], node_id, DanglerType.REQUIRED)
        pre_samplex.add_dangler([1], node_id, DanglerType.OPTIONAL)

        # REQUIRED
        match = DanglerMatch(dangler_type=DanglerType.REQUIRED)
        qubit_0 = QubitIndicesPartition.from_elements([0])
        assert list(pre_samplex.find_then_remove_danglers(match, qubit_0)) == [(node_id, qubit_0)]
        assert list(pre_samplex.find_then_remove_danglers(match, qubit_0)) == []
        # Optional
        match = DanglerMatch(dangler_type=DanglerType.OPTIONAL)
        qubit_1 = QubitIndicesPartition.from_elements([1])
        assert list(pre_samplex.find_then_remove_danglers(match, qubit_1)) == [(node_id, qubit_1)]
        assert list(pre_samplex.find_then_remove_danglers(match, qubit_1)) == []


class TestBuildPreSamplex:
    """Test the functions used to build the pre-samplex."""

    def test_collect_left_emit(self):
        """Test collecting an emit on the left side of a box."""
        qreg = QuantumRegister(2)
        subsystems = QubitPartition.from_elements(qreg)

        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])

        subsystem_idxs = QubitIndicesPartition.from_elements([0, 1])
        expected_nodes = [
            PreCollect(subsystem_idxs, Direction.BOTH, RzSxSynth(), []),
            PreEmit(subsystem_idxs, Direction.BOTH, PauliRegister),
            PreCollect(subsystem_idxs, Direction.BOTH, RzSxSynth(), []),
        ]

        assert pre_samplex.graph.nodes() == expected_nodes

    def test_emit_left_errors(self):
        """Test that adding an emit without collect raises an error."""
        qreg = QuantumRegister(2)
        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})

        # Found an emission without a collector on subsystems {(0,), (1,)}
        emit_subsystems = QubitPartition.from_elements(qreg)
        with pytest.raises(
            SamplexBuildError, match=r"without a collector on subsystems \{\(0,\), \(1,\)\}"
        ):
            pre_samplex.add_emit_twirl(emit_subsystems, PauliRegister)

        smaller_subsystems = QubitPartition.from_elements(qreg[:1])
        pre_samplex.add_collect(smaller_subsystems, RzSxSynth(), [])
        with pytest.raises(
            SamplexBuildError, match=r"without a collector on subsystems \{\(1,\)\}"
        ):
            pre_samplex.add_emit_twirl(emit_subsystems, PauliRegister)

    def test_emit_basis_errors(self):
        """Test that adding emit basis with same name but different length errors."""
        qreg = QuantumRegister(2)
        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        pre_samplex.add_emit_left_basis_change(
            QubitPartition.from_elements(qreg[:1]), "meas", VirtualType.PAULI
        )

        with pytest.raises(SamplexBuildError, match=r"Cannot add basis change"):
            pre_samplex.add_emit_left_basis_change(
                QubitPartition.from_elements(qreg), "meas", VirtualType.PAULI
            )

        with pytest.raises(SamplexBuildError, match=r"Cannot add basis change"):
            pre_samplex.add_emit_right_basis_change(
                QubitPartition.from_elements(qreg), "meas", VirtualType.PAULI
            )

    def test_propagate_preceded_by_collect(self):
        """Test that add_propagate adds leftwards pre-propagate node."""
        qreg = QuantumRegister(2)
        subsystems = QubitPartition.from_elements(qreg)

        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.add_propagate(DAGOpNode(CXGate(), qreg), InstructionMode.NONE, [])

        subsys_idxs = QubitIndicesPartition.from_elements([0, 1])
        assert pre_samplex.graph.nodes()[0] == PreCollect(
            subsys_idxs, Direction.BOTH, RzSxSynth(), []
        )
        assert pre_samplex.graph.nodes()[1] == PrePropagate(
            subsys_idxs, Direction.LEFT, CXGate(), [[0, 1]], InstructionMode.NONE, []
        )

        assert len(pre_samplex.graph.edges()) == 1

    def test_propagate_preceded_by_emit(self):
        """Test that add_propagate adds right pre-propagate node."""
        qreg = QuantumRegister(2)
        subsystems = QubitPartition.from_elements(qreg)

        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        pre_samplex.add_propagate(DAGOpNode(CXGate(), qreg), InstructionMode.NONE, [])

        subsys_idxs = QubitIndicesPartition.from_elements([0, 1])
        assert pre_samplex.graph.nodes()[0] == PreCollect(
            subsys_idxs, Direction.BOTH, RzSxSynth(), []
        )
        assert pre_samplex.graph.nodes()[1] == PreEmit(subsys_idxs, Direction.BOTH, PauliRegister)
        assert pre_samplex.graph.nodes()[2] == PrePropagate(
            subsys_idxs, Direction.RIGHT, CXGate(), [[0, 1]], InstructionMode.NONE, []
        )
        assert pre_samplex.graph.nodes()[3] == PrePropagate(
            subsys_idxs, Direction.LEFT, CXGate(), [[0, 1]], InstructionMode.NONE, []
        )

        assert len(pre_samplex.graph.edges()) == 3

    def test_propagate_errors_when_not_all_qubits_are_dangling(self):
        """Test that propagate errors when there are not enough dangling qubits."""
        qreg = QuantumRegister(2)

        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        pre_samplex.add_collect(QubitPartition.from_elements(qreg[:1]), RzSxSynth(), [])
        pre_samplex.add_emit_twirl(QubitPartition.from_elements(qreg[:1]), PauliRegister)
        with pytest.raises(SamplexBuildError, match="overlaps partially with .* left-to-right"):
            pre_samplex.add_propagate(DAGOpNode(CXGate(), qreg), InstructionMode.NONE, [])

        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0, qreg[1]: 1})
        pre_samplex.add_collect(QubitPartition.from_elements(qreg[:1]), RzSxSynth(), [])
        with pytest.raises(SamplexBuildError, match="overlaps partially with .* collectors.* left"):
            pre_samplex.add_propagate(DAGOpNode(CXGate(), qreg), InstructionMode.NONE, [])

    def test_add_measure_propagate(self):
        """Test add_measure_propagate."""
        qreg = QuantumRegister(2)
        creg = ClassicalRegister(1)

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(qreg)}, cregs=[creg])
        pre_samplex.add_collect(QubitPartition.from_elements([qreg[0], qreg[1]]), RzSxSynth(), [])
        pre_samplex.add_emit_twirl(QubitPartition.from_elements([qreg[0], qreg[1]]), PauliRegister)
        pre_samplex.add_measure_propagate(DAGOpNode(Measure(), [qreg[0]]), 0, [])
        pre_samplex.add_collect(QubitPartition.from_elements([qreg[0], qreg[1]]), RzSxSynth(), [])

        # edges: collect0 to emit, emit to measure, emit to collect1, measure to collect1
        assert len(pre_samplex.graph.edges()) == 4
        assert len(pre_samplex.graph.nodes()) == 4

    def test_add_measure_propagate_removes_left_danglers(self):
        """Test that add_measure_propagate removes left danglers."""
        qreg = QuantumRegister(1)
        creg = ClassicalRegister(1)

        left_match = DanglerMatch(direction=Direction.LEFT)
        subsystems = QubitIndicesPartition.from_elements([0])

        pre_samplex = PreSamplex(qubit_map={qreg[0]: 0}, cregs=[creg])
        pre_samplex.add_collect(QubitPartition.from_elements(qreg), RzSxSynth(), [])
        assert len(list(pre_samplex.find_danglers(left_match, subsystems))) == 1

        pre_samplex.add_measure_propagate(DAGOpNode(Measure(), qreg), 0, [])
        assert len(list(pre_samplex.find_danglers(left_match, subsystems))) == 0

    @pytest.mark.parametrize("gate", [RXGate, RZGate])
    def test_prepropagate_validation(self, gate):
        """Test that error is raised when not enough bounded angles are provided"""
        PrePropagate(
            QubitIndicesPartition.from_elements([0]),
            Direction.LEFT,
            gate(1.2),
            [[0]],
            InstructionMode.PROPAGATE,
            [],
        )
        PrePropagate(
            QubitIndicesPartition.from_elements([0]),
            Direction.LEFT,
            gate(1.2),
            [[0], [1]],
            InstructionMode.PROPAGATE,
            [],
            bounded_params=[1.2, 1.4],
        )
        with pytest.raises(
            SamplexBuildError,
            match="The number of bounded parameters does not match the number of subsystems",
        ):
            PrePropagate(
                QubitIndicesPartition.from_elements([0]),
                Direction.LEFT,
                gate(1.2),
                [[0], [1]],
                InstructionMode.PROPAGATE,
                [],
                bounded_params=[1.2],
            )


class TestHelpersAttributes:
    """Test helper and attributes."""

    def test_sorted_predecessor_idxs(self):
        """Test the sorted_predecessor_idxs method."""
        q0, q1, q2, q3 = QuantumRegister(4)
        subsystems = QubitIndicesPartition(1, ((q0,), (q1,), (q2,), (q3,)))
        subsystems0 = QubitIndicesPartition(1, ((q0,), (q1,)))
        subsystems1 = QubitIndicesPartition(1, ((q2,), (q3,)))

        pre_samplex = PreSamplex(qubit_map={q0: 0, q1: 1, q2: 2, q3: 3})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        prep_idx0 = pre_samplex.add_emit_right_basis_change(
            subsystems, "prepare", VirtualType.PAULI
        )
        emit_idx0 = pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        collect_idx1 = pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        meas_idx0 = pre_samplex.add_emit_left_basis_change(subsystems, "measure", VirtualType.PAULI)
        emit_idx10 = pre_samplex.add_emit_twirl(subsystems0, PauliRegister)
        emit_idx11 = pre_samplex.add_emit_twirl(subsystems1, PauliRegister)
        collect_idx2 = pre_samplex.add_collect(subsystems, RzSxSynth(), [])

        order = {emit_idx0: 1, prep_idx0: 0, emit_idx10: 2, emit_idx11: 3, meas_idx0: 4}
        assert pre_samplex.sorted_predecessor_idxs(collect_idx1, order) == [
            emit_idx11,
            emit_idx10,
            meas_idx0,
            prep_idx0,
            emit_idx0,
        ]

        order = {emit_idx0: 50, prep_idx0: 51, emit_idx10: 4, emit_idx11: 2, meas_idx0: 1}
        assert pre_samplex.sorted_predecessor_idxs(collect_idx1, order) == [
            emit_idx10,
            emit_idx11,
            meas_idx0,
            emit_idx0,
            prep_idx0,
        ]

        order = {emit_idx0: 50, emit_idx10: 4, emit_idx11: 2}
        assert pre_samplex.sorted_predecessor_idxs(collect_idx2, order) == [emit_idx11, emit_idx10]


class TestFinalize:
    """Test the finalize method."""

    def test_parameterless_circuit(self):
        """Test that a samplex from produced by finalize has a `parameter_values` output spec."""
        samplex = PreSamplex().finalize()
        parameter_values_spec = next(iter(samplex.outputs().specs))
        assert parameter_values_spec.name == "parameter_values"
        assert parameter_values_spec.shape == ("num_randomizations", 0)

    def test_finalize_validates_rightward_danglers(self):
        """Test that we raise when the graph has unterminated nodes."""
        qreg = QuantumRegister(4)
        subsystems = QubitPartition.from_elements(qreg)
        subsystems0 = QubitPartition.from_elements(qreg[:2])
        subsystems1 = QubitPartition.from_elements(qreg[2:])

        pre_samplex = PreSamplex(qubit_map={qubit: idx for idx, qubit in enumerate(qreg)})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.add_emit_twirl(subsystems0, VirtualType.PAULI)
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.add_emit_twirl(subsystems1, VirtualType.PAULI)

        with pytest.raises(SamplexBuildError, match=r"unterminated .* on qubit indices \[2, 3\]"):
            pre_samplex.finalize()

    def test_finalize_prunes_unreachable_nodes(self):
        """Test the finalize method prunes unreachable nodes."""
        qreg = QuantumRegister(2)
        subsystems = QubitPartition.from_elements(qreg)

        pre_samplex = PreSamplex(qubit_map={qubit: idx for idx, qubit in enumerate(qreg)})
        pre_samplex.add_collect(subsystems, RzSxSynth(), np.array([[0, 1, 2], [3, 4, 5]]))
        pre_samplex.add_propagate(DAGOpNode(CXGate(), qreg), InstructionMode.NONE, [])
        pre_samplex.finalize()
        assert not pre_samplex.graph.nodes()

        pre_samplex = PreSamplex(qubit_map={qubit: idx for idx, qubit in enumerate(qreg)})
        pre_samplex.add_collect(subsystems, RzSxSynth(), np.array([[0, 1, 2], [3, 4, 5]]))
        pre_samplex.add_emit_twirl(subsystems, VirtualType.PAULI)
        pre_samplex.add_collect(subsystems, RzSxSynth(), np.array([[0, 1, 2], [3, 4, 5]]))
        pre_samplex.add_propagate(DAGOpNode(CXGate(), qreg), InstructionMode.NONE, [])
        assert len(pre_samplex.graph) == 4
        assert len(pre_samplex.graph.edges()) == 3

        pre_samplex.finalize()
        assert len(pre_samplex.graph) == 3
        assert len(pre_samplex.graph.edges()) == 2


class TestPrePropagateClustering:
    """Test the `_cluster_nodes` function."""

    def test_nodes_clustered(self):
        """Test that nodes are clustered"""
        circ = QuantumCircuit(6)
        circ.cx(0, 1)
        circ.cx(2, 3)
        circ.sx(4)
        circ.sx(5)
        subsystems = QubitPartition(1, ((q,) for q in circ.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(circ.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in circuit_to_dag(circ).topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)

        clusters = pre_samplex._cluster_nodes([0, 1, 2, 3, 4, 5], PrePropagate)  # noqa: SLF001
        assert clusters == [[1, 2], [3, 4]]

    def test_nodes_different_modes(self):
        """Test that nodes are not clustered if the mode is different"""
        circ = QuantumCircuit(4)
        circ.cx(0, 1)
        circ.cx(2, 3)
        dag = circuit_to_dag(circ)
        subsystems = QubitPartition(1, ((q,) for q in circ.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(dag.qubits)})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for n, m in zip(dag.op_nodes(), [InstructionMode.MULTIPLY, InstructionMode.PROPAGATE]):
            pre_samplex.add_propagate(n, m, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)

        clusters = pre_samplex._cluster_nodes([0, 1, 2, 3], PrePropagate)  # noqa: SLF001
        assert clusters == [[1], [2]]

    def test_nodes_different_predecessors(self):
        """Test that nodes are not clustered if they don't share predecessors."""
        circ = QuantumCircuit(4)
        circ.cx(0, 1)
        circ.cx(2, 3)
        dag = circuit_to_dag(circ)
        subsystems = QubitPartition(1, ((q,) for q in circ.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(dag.qubits)})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.add_collect(
            QubitPartition(1, ((circ.qubits[2],), (circ.qubits[3],))), RzSxSynth(), []
        )
        for instr in dag.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(
            QubitPartition(1, ((circ.qubits[0],), (circ.qubits[1],))), PauliRegister
        )
        pre_samplex.add_emit_twirl(
            QubitPartition(1, ((circ.qubits[2],), (circ.qubits[3],))), PauliRegister
        )

        clusters = pre_samplex._cluster_nodes([0, 1, 2, 3], PrePropagate)  # noqa: SLF001
        assert clusters == [[2], [3]]

    def test_nodes_different_operation(self):
        """Test that nodes are not clustered if they don't share operation."""
        circ = QuantumCircuit(4)
        circ.cx(0, 1)
        circ.cz(2, 3)
        dag = circuit_to_dag(circ)
        subsystems = QubitPartition(1, ((q,) for q in circ.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(dag.qubits)})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in dag.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)

        clusters = pre_samplex._cluster_nodes([0, 1, 2, 3], PrePropagate)  # noqa: SLF001
        assert clusters == [[1], [2]]

    def test_nodes_overlaping_qubits(self):
        """Test that nodes are not clustered if they share qubits."""
        circ = QuantumCircuit(3)
        circ.cx(0, 1)
        circ.cx(1, 2)
        dag = circuit_to_dag(circ)
        subsystems = QubitPartition(1, ((q,) for q in circ.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(dag.qubits)})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in dag.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)

        clusters = pre_samplex._cluster_nodes([0, 1, 2, 3], PrePropagate)  # noqa: SLF001
        assert clusters == [[1], [2]]


class TestMergeParallelPrePropagateNodes:
    """Test the `merge_parallel_pre_propagate_nodes` function."""

    def test_pre_samplex_with_mergeable_pre_propagates(self):
        """Test propagating an instruction on disjoint qubits merges nodes together."""
        box = QuantumCircuit(4)
        box.cx(0, 1)
        box.cx(2, 3)
        subsystems = QubitPartition(1, ((q,) for q in box.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        dag = circuit_to_dag(box)
        for instr in dag.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        for instr in dag.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.prune_prenodes_unreachable_from_emission()

        assert len(pre_samplex.graph.nodes()) == 7

        pre_samplex.merge_parallel_nodes(PrePropagate)
        assert len(pre_samplex.graph.nodes()) == 5

        node_idxs = topological_sort(pre_samplex.graph)

        assert isinstance(pre_samplex.graph[node_idxs[0]], PreEmit)
        assert isinstance(pre_samplex.graph[node_idxs[1]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[2]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[3]], PreCollect)
        assert isinstance(pre_samplex.graph[node_idxs[4]], PreCollect)

        assert pre_samplex.graph[node_idxs[1]].subsystems.all_elements == {0, 1, 2, 3}
        assert pre_samplex.graph[node_idxs[2]].subsystems.all_elements == {0, 1, 2, 3}

    def test_pre_samplex_with_reset(self):
        """Test propagating through resets acts as expected."""
        box = QuantumCircuit(2)
        box.cx(0, 1)
        box.reset(0)
        box.reset(1)
        box.cx(0, 1)

        dag = circuit_to_dag(box)
        ops = dag.topological_op_nodes()
        subsystems = QubitPartition(1, ((q,) for q in box.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        pre_samplex.add_propagate(next(ops), InstructionMode.PROPAGATE, [])
        pre_samplex.add_reset_propagate(next(ops))
        pre_samplex.add_reset_propagate(next(ops))
        pre_samplex.add_propagate(next(ops), InstructionMode.PROPAGATE, [])
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.prune_prenodes_unreachable_from_emission()

        assert len(pre_samplex.graph.nodes()) == 7

        pre_samplex.merge_parallel_nodes(PreReset)
        assert len(pre_samplex.graph.nodes()) == 6

        # the CX before the resets do not get propagated so we remove the node
        pre_samplex.prune_uncollected_prenodes()
        assert len(pre_samplex.graph.nodes()) == 5

    @pytest.mark.parametrize("gate_type", ["rz", "rx"])
    def test_merging_of_fractional_gates(self, gate_type):
        """Test mixing of parameterized and non-parameterized rz/rx gates."""
        p = Parameter("p")
        box = QuantumCircuit(4)
        getattr(box, gate_type)(p, 0)
        getattr(box, gate_type)(1.2, 1)
        getattr(box, gate_type)(2 * p, 2)
        getattr(box, gate_type)(3, 3)
        subsystems = QubitPartition(1, ((q,) for q in box.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in circuit_to_dag(box).topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.PROPAGATE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.prune_prenodes_unreachable_from_emission()

        assert len(pre_samplex.graph.nodes()) == 7
        pre_samplex.merge_parallel_nodes(PrePropagate)
        # The two parametric gates are merged, and the non-parameteric gates are merged
        assert len(pre_samplex.graph.nodes()) == 5

    def test_merging_of_distinct_bound_1q_gates(self):
        """Parallel bound 1Q gates in MULTIPLY mode preserve per-qubit unitaries."""
        box = QuantumCircuit(2)
        box.ry(0.3, 0)
        box.ry(0.5, 1)
        subsystems = QubitPartition(1, ((q,) for q in box.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in circuit_to_dag(box).topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.MULTIPLY, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.prune_prenodes_unreachable_from_emission()

        assert len(pre_samplex.graph.nodes()) == 5
        pre_samplex.merge_parallel_nodes(PrePropagate)
        assert len(pre_samplex.graph.nodes()) == 4

        merged_nodes = [
            node for node in pre_samplex.graph.nodes() if isinstance(node, PrePropagate)
        ]
        assert len(merged_nodes) == 1
        assert merged_nodes[0].bounded_unitaries is not None
        assert merged_nodes[0].bounded_unitaries.shape == (2, 1, 2, 2)
        expected_by_qubit = {0: np.asarray(RYGate(0.3)), 1: np.asarray(RYGate(0.5))}
        expected = np.stack([expected_by_qubit[q] for (q,) in merged_nodes[0].subsystems])[
            :, None, :, :
        ]
        assert np.allclose(merged_nodes[0].bounded_unitaries, expected)

    def test_merging_of_identical_bound_1q_gates_keeps_broadcast_form(self):
        """Identical parallel bound 1Q gates avoid storing redundant per-qubit unitaries."""
        box = QuantumCircuit(2)
        box.ry(0.3, 0)
        box.ry(0.3, 1)
        subsystems = QubitPartition(1, ((q,) for q in box.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in circuit_to_dag(box).topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.MULTIPLY, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.prune_prenodes_unreachable_from_emission()

        pre_samplex.merge_parallel_nodes(PrePropagate)
        merged_nodes = [
            node for node in pre_samplex.graph.nodes() if isinstance(node, PrePropagate)
        ]
        assert len(merged_nodes) == 1
        assert merged_nodes[0].bounded_unitaries is None

    def test_pre_propagate_bounded_unitaries_validation(self):
        """Mismatched bounded_unitaries length raises SamplexBuildError."""
        subsystems = QubitIndicesPartition.from_elements([0, 1])
        partition = SubsystemIndicesPartition(1, [(0,), (1,)])
        with pytest.raises(SamplexBuildError, match="number of bounded unitaries"):
            PrePropagate(
                subsystems,
                Direction.LEFT,
                RYGate(0.3),
                partition,
                InstructionMode.MULTIPLY,
                [],
                bounded_unitaries=np.zeros((1, 1, 2, 2), dtype=complex),
            )

    def test_pre_samplex_with_no_mergeable_pre_propagates(self):
        """Test propagating an instruction on overlapping qubits adds a new propagate node."""
        box = QuantumCircuit(4)
        box.cx(0, 1)
        box.cx(1, 2)
        subsystems = QubitPartition(1, ((q,) for q in box.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        dag = circuit_to_dag(box)
        for instr in dag.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        for instr in dag.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        pre_samplex.prune_prenodes_unreachable_from_emission()

        assert len(pre_samplex.graph.nodes()) == 7

        pre_samplex.merge_parallel_nodes(PrePropagate)
        assert len(pre_samplex.graph.nodes()) == 7

        node_idxs = topological_sort(pre_samplex.graph)
        assert isinstance(pre_samplex.graph[node_idxs[0]], PreEmit)
        assert isinstance(pre_samplex.graph[node_idxs[1]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[2]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[3]], PreCollect)
        assert isinstance(pre_samplex.graph[node_idxs[4]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[5]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[6]], PreCollect)

        assert pre_samplex.graph[node_idxs[1]].subsystems.all_elements == {0, 1}
        assert pre_samplex.graph[node_idxs[1]].partition.all_elements == {0, 1}

        assert pre_samplex.graph[node_idxs[2]].subsystems.all_elements == {1, 2}
        assert pre_samplex.graph[node_idxs[2]].partition.all_elements == {0, 1}

        assert pre_samplex.graph[node_idxs[4]].subsystems.all_elements == {1, 2}
        assert pre_samplex.graph[node_idxs[4]].partition.all_elements == {0, 1}

        assert pre_samplex.graph[node_idxs[5]].subsystems.all_elements == {0, 1}
        assert pre_samplex.graph[node_idxs[5]].partition.all_elements == {0, 1}

    def test_pre_samplex_with_mergeable_pre_propagates_in_series(self):
        box1 = QuantumCircuit(4)
        box1.cx(0, 1)
        box1.cx(2, 3)
        box1.cx(0, 1)
        box1.cx(2, 3)
        box1.cx(0, 1)
        box1.cx(2, 3)

        subsystems = QubitPartition(1, ((q,) for q in box1.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box1.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in circuit_to_dag(box1).topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)
        pre_samplex.prune_prenodes_unreachable_from_emission()

        assert len(pre_samplex.graph.nodes()) == 8

        pre_samplex.merge_parallel_nodes(PrePropagate)
        assert len(pre_samplex.graph.nodes()) == 5

        node_idxs = topological_sort(pre_samplex.graph)
        assert isinstance(pre_samplex.graph[node_idxs[0]], PreEmit)
        assert isinstance(pre_samplex.graph[node_idxs[1]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[2]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[3]], PrePropagate)
        assert isinstance(pre_samplex.graph[node_idxs[4]], PreCollect)

        assert pre_samplex.graph[node_idxs[1]].subsystems.all_elements == {0, 1, 2, 3}
        assert pre_samplex.graph[node_idxs[1]].partition.all_elements == {0, 1, 2, 3}

        assert pre_samplex.graph[node_idxs[2]].subsystems.all_elements == {0, 1, 2, 3}
        assert pre_samplex.graph[node_idxs[2]].partition.all_elements == {0, 1, 2, 3}

        assert pre_samplex.graph[node_idxs[3]].subsystems.all_elements == {0, 1, 2, 3}
        assert pre_samplex.graph[node_idxs[3]].partition.all_elements == {0, 1, 2, 3}

    def test_partitions_are_rescaled_correctly(self):
        """Test that partitions are rescaled correctly."""
        box = QuantumCircuit(8)
        box.cx(1, 2)
        box.cx(0, 3)
        box.cx(7, 4)

        subsystems = QubitPartition(1, ((q,) for q in box.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in circuit_to_dag(box).topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, PauliRegister)

        pre_samplex.prune_prenodes_unreachable_from_emission()
        pre_samplex.merge_parallel_nodes(PrePropagate)

        node_idxs = topological_sort(pre_samplex.graph)
        assert isinstance(pre_samplex.graph[node_idxs[1]], PrePropagate)

        qubit_idxs = QubitIndicesPartition(1, [(7,), (4,), (1,), (2,), (0,), (3,)])
        assert pre_samplex.graph[node_idxs[1]].subsystems == qubit_idxs

        partition = SubsystemIndicesPartition(2, [(0, 1), (2, 3), (4, 5)])
        assert pre_samplex.graph[node_idxs[1]].partition == partition

    def test_unsupported_propagate_error(self):
        """Test that add_propagate_node errors when trying to add an unsupported operation."""
        circuit = QuantumCircuit(2)
        circuit.cx(0, 1)
        dag_op = next(iter(circuit_to_dag(circuit).op_nodes()))
        subsystems = QubitPartition(1, ((q,) for q in circuit.qregs[0]))

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(circuit.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), np.arange(6).reshape(2, 3))
        pre_samplex.add_propagate(dag_op, InstructionMode.MULTIPLY, [])
        pre_samplex.add_emit_twirl(subsystems, VirtualType.PAULI)
        pre_samplex.add_collect(subsystems, RzSxSynth(), np.arange(6).reshape(2, 3))

        with pytest.raises(
            SamplexBuildError,
            match="Encountered unsupported cx propagation with mode InstructionMode.MULTIPLY.",
        ):
            pre_samplex.finalize()

    def test_if_else_with_mergable_preedges(self):
        """Test that merging of PreEdges maintains their force_register_copy property.

        Because it is a bit difficult to do by hand, we use the full pre_build.
        """
        # circuit = QuantumCircuit(2, 1)
        # circuit.measure(0, 0)
        # with circuit.box([Twirl(dressing="left")]):
        #     with circuit.if_test((circuit.clbits[0], 1)) as _else:
        #         circuit.x(0)
        #         circuit.x(1)
        #     with _else:
        #         circuit.sx(0)
        #         circuit.sx(1)
        # with circuit.box([Twirl(dressing="right")]):
        #     circuit.noop(0, 1)

        # _, pre_samplex = pre_build(circuit)
        # pre_samplex.merge_parallel_nodes(PrePropagate)
        # graph = pre_samplex.graph
        # for emit_node in [6, 7]:
        #     assert not graph.get_edge_data(emit_node, 4).force_register_copy
        #     assert graph.get_edge_data(emit_node, 9).force_register_copy
        # assert graph[4].operation.name == "x"
        # assert graph[9].operation.name == "sx"
        # assert graph[9].subsystems.all_elements == {0, 1}


class TestDraw:
    """Test the ``draw`` method."""

    @pytest.mark.skipif(not HAS_PLOTLY, reason="plotly is not installed")
    def test_draw(self, save_plot):
        """Test the ``draw`` method."""
        box = QuantumCircuit(4)
        box.cx(0, 1)
        box.cx(1, 2)
        subsystems = QubitPartition.from_elements(box.qubits)
        dag_box = circuit_to_dag(box)

        pre_samplex = PreSamplex(qubit_map={q: idx for idx, q in enumerate(box.qregs[0])})
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])
        for instr in dag_box.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_emit_twirl(subsystems, VirtualType.PAULI)
        for instr in dag_box.topological_op_nodes():
            pre_samplex.add_propagate(instr, InstructionMode.NONE, [])
        pre_samplex.add_collect(subsystems, RzSxSynth(), [])

        save_plot(pre_samplex.draw())


class TestTrivialSliceOptimization:
    """Test that the trivial-slice optimization in add_combine_node fires correctly.

    The optimization skips creating a SliceRegisterNode when a PrePropagate has a single
    predecessor with matching type, identity index mapping, and matching subsystem counts.
    This applies to passthrough gates between boxes, where the PrePropagate has exactly one
    predecessor (a single emit).
    """

    @staticmethod
    def _build_and_sample(circuit, num_randomizations=10):
        _, pre_samplex = pre_build(circuit)
        samplex = pre_samplex.finalize()
        samplex.finalize()
        samplex_input = samplex.inputs()
        output = samplex.sample(samplex_input, num_randomizations=num_randomizations)
        return samplex, output

    def test_trivial_slice_skipped_for_single_qubit_passthrough(self):
        """Test trivial slice is skipped for a 1Q passthrough gate with matching subsystems."""
        circuit = QuantumCircuit(1)
        with circuit.box([Twirl(dressing="left")]):
            circuit.noop(0)
        circuit.h(0)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0)

        samplex, output = self._build_and_sample(circuit)

        has_ppcliff = False
        for node_idx in samplex.graph.node_indices():
            if isinstance(samplex.graph[node_idx], PauliPastCliffordNode):
                has_ppcliff = True
                for pred_idx in samplex.graph.predecessor_indices(node_idx):
                    assert not isinstance(samplex.graph[pred_idx], SliceRegisterNode)
        assert has_ppcliff
        assert output["parameter_values"].shape[0] == 10

    def test_trivial_slice_and_invariant_passthrough(self):
        """Test that invariant passthrough gates produce no propagation or slice nodes."""
        circuit = QuantumCircuit(1)
        with circuit.box([Twirl(dressing="left")]):
            circuit.noop(0)
        circuit.x(0)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0)

        samplex, output = self._build_and_sample(circuit)

        for node_idx in samplex.graph.node_indices():
            assert not isinstance(samplex.graph[node_idx], PauliPastCliffordNode)
        assert output["parameter_values"].shape[0] == 10

    def test_trivial_slice_not_skipped_for_subsystem_mismatch(self):
        """Test trivial slice does NOT fire when emit and propagation differ in qubit count."""
        circuit = QuantumCircuit(2)
        with circuit.box([Twirl(dressing="left")]):
            circuit.noop(0, 1)
        circuit.h(0)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1)

        samplex, output = self._build_and_sample(circuit)

        has_ppcliff = False
        ppcliff_has_slice_pred = False
        for node_idx in samplex.graph.node_indices():
            if isinstance(samplex.graph[node_idx], PauliPastCliffordNode):
                has_ppcliff = True
                for pred_idx in samplex.graph.predecessor_indices(node_idx):
                    if isinstance(samplex.graph[pred_idx], SliceRegisterNode):
                        ppcliff_has_slice_pred = True
        assert has_ppcliff
        assert ppcliff_has_slice_pred
        assert output["parameter_values"].shape[0] == 10

    def test_trivial_slice_skipped_for_multi_qubit_passthrough(self):
        """Test trivial slice fires for a 2Q passthrough gate covering all emit subsystems."""
        circuit = QuantumCircuit(2)
        with circuit.box([Twirl(dressing="left")]):
            circuit.noop(0, 1)
        circuit.cx(0, 1)
        with circuit.box([Twirl(dressing="right")]):
            circuit.noop(0, 1)

        samplex, output = self._build_and_sample(circuit)

        has_ppcliff = False
        for node_idx in samplex.graph.node_indices():
            if isinstance(samplex.graph[node_idx], PauliPastCliffordNode):
                has_ppcliff = True
                for pred_idx in samplex.graph.predecessor_indices(node_idx):
                    assert not isinstance(samplex.graph[pred_idx], SliceRegisterNode)
        assert has_ppcliff
        assert output["parameter_values"].shape[0] == 10
