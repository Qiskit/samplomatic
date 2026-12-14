# This code is a Qiskit project.
#
# (C) Copyright IBM 2025.
#
# This code is licensed under the Apache License, Version 2.0. You may
# obtain a copy of this license in the LICENSE.txt file in the root directory
# of this source tree or at http://www.apache.org/licenses/LICENSE-2.0.
#
# Any modifications or derivative works of this code must retain this
# copyright notice, and modified files need to carry a notice indicating
# that they have been altered from the originals.

import pytest
from qiskit.circuit import Annotation, BoxOp, QuantumCircuit, Qubit
from qiskit.dagcircuit import DAGOpNode

from samplomatic.annotations import (
    ChangeBasis,
    DressingMode,
    InjectLocalClifford,
    InjectNoise,
    Tag,
    Twirl,
)
from samplomatic.builders.get_builder import (
    change_basis_parser,
    get_builder,
    inject_local_clifford_parser,
    inject_noise_parser,
    twirl_parser,
)
from samplomatic.builders.passthrough_builder import PassthroughBuilder
from samplomatic.builders.specs import CollectionSpec, EmissionSpec
from samplomatic.exceptions import BuildError
from samplomatic.partition import QubitPartition
from samplomatic.synths import RzSxSynth


def test_get_builder_errors():
    """Test the errors when getting builders."""
    circuit = QuantumCircuit(1)
    op = DAGOpNode(BoxOp(circuit, annotations=[Annotation()]))
    with pytest.raises(BuildError, match="Cannot get a builder"):
        get_builder(op, circuit.qubits)

    op = DAGOpNode(BoxOp(circuit, annotations=[Twirl(), Twirl()]))
    with pytest.raises(BuildError, match="Cannot specify more than one"):
        get_builder(op, circuit.qubits)


def test_twirl_parser_errors():
    """Test the errors when parsing a twirl annotation."""
    qubits = QubitPartition(1, [(Qubit(),)])
    collection = CollectionSpec(qubits, dressing=DressingMode.LEFT, synth=RzSxSynth())
    emission = EmissionSpec(qubits, dressing=DressingMode.LEFT)

    with pytest.raises(BuildError, match="Cannot use different dressings"):
        twirl_parser(Twirl(dressing="right"), collection, emission)

    with pytest.raises(BuildError, match="Cannot use different synthesizers"):
        twirl_parser(Twirl(decomposition="rzrx"), collection, emission)


def test_change_frame_parser_errors():
    """Test the errors when parsing frame changing annotations."""
    qubits = QubitPartition(1, [(Qubit(),)])
    collection = CollectionSpec(qubits, dressing=DressingMode.LEFT, synth=RzSxSynth())
    emission = EmissionSpec(qubits, dressing=DressingMode.LEFT, basis_ref="my_basis")

    with pytest.raises(BuildError, match="Cannot specify multiple frame changing annotations"):
        change_basis_parser(ChangeBasis(), collection, emission)

    with pytest.raises(BuildError, match="Cannot specify multiple frame changing annotations"):
        inject_local_clifford_parser(InjectLocalClifford("my_basis"), collection, emission)


def test_inject_noise_parser_errors():
    """Test the errors when parsing inject noise annotations."""
    qubits = QubitPartition(1, [(Qubit(),)])
    collection = CollectionSpec(qubits, dressing=DressingMode.LEFT, synth=RzSxSynth())
    emission = EmissionSpec(qubits, dressing=DressingMode.LEFT, noise_ref="my_noise")

    with pytest.raises(BuildError, match="with noise reference 'my_noise'"):
        inject_noise_parser(InjectNoise(ref="other_ref"), collection, emission)


def test_tag_only_box_returns_passthrough_builder():
    """A box carrying only a ``Tag`` annotation has no dressing and uses ``PassthroughBuilder``."""
    circuit = QuantumCircuit(2)
    op = DAGOpNode(BoxOp(circuit, annotations=[Tag("a")]))
    assert isinstance(get_builder(op, circuit.qubits), PassthroughBuilder)
