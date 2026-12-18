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

"""TemplateCircuitBuilder"""

from collections.abc import Iterable, Iterator, Sequence
from typing import Self

from qiskit.circuit import ClassicalRegister, Clbit, Delay, QuantumCircuit, QuantumRegister, Qubit
from qiskit.circuit.classical import expr
from qiskit.circuit.classical.expr import Stretch
from qiskit.converters import dag_to_circuit
from qiskit.dagcircuit import DAGCircuit

from ..aliases import (
    CircuitInstruction,
    ClbitIndex,
    DAGOpNode,
    ParameterExpression,
    ParamSpec,
    QubitIndex,
)
from ..exceptions import TemplateBuildError
from .param_iter import ParamIter


class TemplateState:
    """The state of a template construction owned by a template builder.

    Args:
        template: The template DAG circuit being built.
        qubit_map: A map from qubits in the source circuit to corresponding qubits in the template.
        param_iter: An iterator over parameters to use in the circuit being built.
        scope_idx: The nested index of the scope currently being built.
        stretch_map: A map from stretches in the source circuit to corresponding stretches in the
            template.
    """

    def __init__(
        self,
        template: DAGCircuit,
        qubit_map: dict[Qubit, QubitIndex],
        param_iter: ParamIter,
        scope_idx: list[int],
        stretch_map: dict[Stretch, Stretch],
        debug: bool = False,
    ):
        self.template: DAGCircuit = template
        self.qubit_map = qubit_map
        self.param_iter = param_iter
        self.scope_idx = scope_idx
        self.stretch_map = stretch_map
        self.debug = debug

    def remap(
        self, scoped_qubit_map: dict[Qubit, Qubit], last_scope_idx: int | None = None
    ) -> "TemplateState":
        """Return a new :class:`~.TemplateState` whose source qubits are different.

        Args:
            scoped_qubit_map: A map to qubits in some inner scope from qubits in its parent scope.
            last_scope_idx: A new nesting level to append to the scope index, if wanted.

        Returns:
            A new :class:`~.TemplateState` pointing to the same template and param iter, but where
            the qubit map has a new source.
        """
        new_qubit_map = {
            qubit: self.qubit_map[parent_scope_qubit]
            for parent_scope_qubit, qubit in scoped_qubit_map.items()
        }
        scope_idx = self.scope_idx if last_scope_idx is None else self.scope_idx + [last_scope_idx]
        return TemplateState(
            self.template, new_qubit_map, self.param_iter, scope_idx, self.stretch_map, self.debug
        )

    @classmethod
    def construct_for_circuit(cls, circuit: QuantumCircuit, debug: bool = False) -> Self:
        """Construct a new instance from a quantum circuit.

        Use this method when you need to parse the entirety of a particular circuit.

        Args:
            circuit: The circuit you intend to parse.
        """
        template_circuit = DAGCircuit()
        template_circuit.add_qreg(QuantumRegister(circuit.num_qubits, "q"))
        for creg in circuit.cregs:
            template_circuit.add_creg(creg)

        qubit_map = {q: idx for idx, q in enumerate(circuit.qubits)}
        stretch_map = {}
        for stretch in circuit.iter_stretches():
            stretch_map[stretch] = stretch
            template_circuit.add_declared_stretch(stretch)
        # TODO: This estimate might not hold for dynamic circuits, where the same qubit will be
        # collected twice - once in the if branch and another in the else branch.
        param_iter = ParamIter(sum(param_counter(circuit)))

        return cls(template_circuit, qubit_map, param_iter, [], stretch_map, debug)

    def qubits(self, idxs: Iterable[int] | None = None) -> Sequence[Qubit]:
        """Return the qubits in the template at the given indices.

        Args:
            idxs: The indices of qubits to collect, or ``None`` to get all of them.

        Returns:
            A sequence of qubits, in order.
        """
        idxs = self.qubit_map.values() if idxs is None else idxs
        return [self.template.qubits[i] for i in idxs]

    def add_stretches(self, stretches: Iterable[Stretch]):
        """Add stretches to the template circuit.

        This method adds new stretches to the template circuit with the same name as those in
        ``stretches`` with the scope index prepended if it has not already been added.

        Args:
            stretches: An iterable of stretches to add.
        """
        prefix = ".".join(str(i) for i in self.scope_idx)
        for stretch in stretches:
            if stretch in self.stretch_map:
                continue
            new_stretch = Stretch.new(f"{prefix}.{stretch.name}")
            self.stretch_map[stretch] = new_stretch
            self.template.add_declared_stretch(new_stretch)

    def _remap_params(self, params: Sequence) -> tuple[list, ParamSpec]:
        """Replace the symbolic parameters of an instruction with new template parameters.

        Only :class:`~.ParameterExpression` arguments are replaced and recorded in the returned
        mapping. Bound (numeric) arguments are kept as they are, so that gates which mix symbolic
        and bound arguments, such as ``u(p, 0.5, 0.7)``, only contribute their symbolic arguments
        to the template parameters.

        Args:
            params: The parameters of an instruction.

        Returns:
            The new parameters, and the mapping from template parameter indices to the replaced
            parameter expressions.
        """
        new_params = []
        param_mapping = []
        for param in params:
            if isinstance(param, ParameterExpression):
                param_mapping.append([self.param_iter.idx, param])
                new_params.append(next(self.param_iter))
            else:
                new_params.append(param)
        return new_params, param_mapping

    def append_remapped_gate(self, dag_op_node: DAGOpNode) -> ParamSpec:
        """Remap the parameters and qubits of a gate and append it to the circuit."""
        param_mapping = []
        new_qubits = self.qubits(self.qubit_map.get(qubit, qubit) for qubit in dag_op_node.qargs)

        if dag_op_node.is_parameterized():
            new_params, param_mapping = self._remap_params(dag_op_node.op.params)
            new_operation = type(dag_op_node.op)(*new_params) if param_mapping else dag_op_node.op
        elif isinstance(delay := dag_op_node.op, Delay) and isinstance(
            duration := delay.duration, Stretch
        ):
            new_operation = Delay(self.stretch_map[duration])
        else:
            new_operation = dag_op_node.op

        self.template.apply_operation_back(new_operation, new_qubits, dag_op_node.cargs)

        return param_mapping

    def remap_subcircuit(self, circuit: QuantumCircuit) -> tuple[QuantumCircuit, ParamSpec]:
        """Remap the parameters and qubits of a sub-circuit."""
        new_qubits = [
            self.template.qubits[self.qubit_map[qubit]] if qubit in self.qubit_map else qubit
            for qubit in circuit.qubits
        ]
        remapped_circuit = QuantumCircuit(new_qubits, circuit.clbits)
        param_mapping = []

        for instr in circuit:
            new_qubits = [
                self.template.qubits[self.qubit_map[qubit]] if qubit in self.qubit_map else qubit
                for qubit in instr.qubits
            ]
            new_params, instr_param_mapping = self._remap_params(instr.operation.params)
            new_operation = (
                type(instr.operation)(*new_params) if instr_param_mapping else instr.operation
            )
            remapped_circuit.append(CircuitInstruction(new_operation, new_qubits, instr.clbits))
            param_mapping.extend(instr_param_mapping)

        return (remapped_circuit, param_mapping)

    def get_condition_clbits(
        self, condition: tuple[ClassicalRegister, int] | tuple[Clbit, int] | expr.Expr
    ) -> list[ClbitIndex]:
        """Return the indices of the classical bits involved in an `IfElseOp` condition.

        Args:
            condition: The condition to be evaluated.

        Raises:
            TemplateBuildError: If the condition is of unknown form.
        """
        if isinstance(condition, expr.Expr):
            clbits = []
            for var in expr.iter_vars(condition):
                if isinstance(var.var, Clbit):
                    clbits.append(self.template.find_bit(var.var).index)
                if isinstance(var.var, ClassicalRegister):
                    clbits.extend(self.template.find_bit(clbit).index for clbit in var.var)
            return clbits
        elif isinstance(condition[0], ClassicalRegister):
            return [self.template.find_bit(clbit).index for clbit in condition[0]]
        elif isinstance(condition[0], Clbit):
            return [self.template.find_bit(condition[0]).index]
        else:
            raise TemplateBuildError(
                "A classical condition should be a 2-tuple of `(ClassicalRegister | Clbit, int)`,"
                f" or a classical `Expr` but received '{condition}'."
            )

    def finalize(self) -> QuantumCircuit:
        """Return the quantum circuit template."""
        return dag_to_circuit(self.template)


def param_counter(circuit: QuantumCircuit) -> Iterator[int]:
    """Yield the number of parameters required for each instruction.

    Each annotated box will have 3 per qubit for the dressing, and potentially more from
    other gates. As parameters are flattened in the template circuit, each parameterized
    instruction contributes one rather than the number of parameters in a circuit.

    Args:
        circuit: The circuit to count the parameters of.

    Yields:
        The number of parameters of the circuit's instructions that require parameters.
    """
    for instr in circuit:
        if instr.operation.name == "box":
            yield 5 * len(instr.qubits)
        if instr.is_parameterized():
            yield 3
