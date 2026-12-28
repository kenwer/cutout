"""Rewrite the cutout model so that CoreML runs all of it, with much less memory.

onnxruntime gives CoreML only the operators that it supports, and splits the model around the
others. Each part keeps its own working memory, which made 17 GB for BiRefNet. See ADR 0007.

The changes are small, so this reads and writes the ONNX format itself instead of adding the onnx
package to the app. The numbers of the fields are those in onnx.proto.
"""

from collections.abc import Iterable, Iterator, Sequence

import numpy as np

# Has to change with every change of the result. Otherwise CoreML keeps using its old copy.
VERSION = 1

# TensorProto.DataType
_FLOAT = 1
_INT64 = 7
_FLOAT16 = 10
# AttributeProto.AttributeType
_INT = 2
_TENSOR = 4
_INTS = 7

_MAX_DIMENSIONS = 5
_MINUS_ONE = "coreml_minus_one"
_FIRST_AXIS = "coreml_first_axis"
_INPUT = "coreml_input"
_OUTPUT = "coreml_output"

type _Value = int | memoryview


class _Node:
    """One operator of the graph."""

    def __init__(self, message: memoryview) -> None:
        self.inputs = _texts(message, 1)
        self.outputs = _texts(message, 2)
        self.name = "".join(_texts(message, 3))
        self.operator = "".join(_texts(message, 4))
        self.attributes: dict[str, memoryview] = {}
        for attribute in _messages(message, 5):
            self.attributes[_texts(attribute, 1)[0]] = attribute
            if _TENSOR in _integers(attribute, 20):
                raise ValueError(f"The operator {self.name} contains weights")
        if self.operator == "Cast":
            raise ValueError(f"The operator {self.name} converts to another type")

    def integers(self, attribute: str) -> list[int]:
        """Return the value of an attribute that is a list of whole numbers."""
        return _integers(self.attributes[attribute], 8)

    def integer(self, attribute: str) -> int:
        """Return the value of an attribute that is a whole number."""
        return _integers(self.attributes[attribute], 3)[0]


def convert_for_coreml(model: memoryview, cache_key: str) -> bytes:
    """Return the model with 16 bit weights and only operators that CoreML supports.

    Input and output keep their names and 32 bit. CoreML recognizes its converted copy by the cache
    key, which may only contain letters and digits. Raises a ValueError if the model has something
    that this function does not know.
    """
    graph = _messages(model, 7)[0]
    weights = {_texts(tensor, 8)[0]: tensor for tensor in _messages(graph, 5)}
    nodes, new_weights, used = _supported_nodes(
        [_Node(message) for message in _messages(graph, 1)],
        weights,
        _texts(_messages(graph, 11)[0], 1)[0],
        _texts(_messages(graph, 12)[0], 1)[0],
    )
    # 13 are the shapes between the operators. They have changed, and onnxruntime finds them itself.
    parts = [_field(number, value) for number, value in _fields(graph) if number not in (1, 5, 13)]
    parts += nodes
    parts += new_weights
    for name, tensor in weights.items():
        # onnxruntime warns about shapes that were only used by a replaced operator.
        if name in used:
            parts += _with_half_precision(name, tensor)
    header = [_field(number, value) for number, value in _fields(model) if number != 7]
    header.append(_field(14, _field(1, "COREML_CACHE_KEY") + _field(2, cache_key)))
    header.append(_tag(7, sum(map(len, parts))))
    # Joined only once, because each copy needs 0.6 GB.
    return b"".join([*header, *parts])


def _supported_nodes(
    nodes: Sequence[_Node], weights: dict[str, memoryview], source: str, result: str
) -> tuple[list[bytes], list[bytes], set[str]]:
    """Return the messages of the new operators, those of their new weights, and all used names."""
    # CoreML allows 5 dimensions. All larger values have 6, are transposed, and the first
    # dimension is always 1, so it can be left out.
    large = {
        name
        for node in nodes
        if node.operator == "Transpose" and len(node.integers("perm")) > _MAX_DIMENSIONS
        for name in (*node.inputs, *node.outputs)
    }
    new_names = {source: _INPUT, result: _OUTPUT}
    messages = [_node("Cast", [source], [_INPUT], _INPUT, _integer_attribute("to", _FLOAT16))]
    new_weights = [
        _tensor(_MINUS_ONE, _FLOAT16, [1], np.array([-1], np.float16).tobytes()),
        _tensor(_FIRST_AXIS, _INT64, [1], np.array([0], np.int64).tobytes()),
    ]
    used: set[str] = set()
    for node in nodes:
        operator = node.operator
        inputs = [new_names.get(name, name) for name in node.inputs]
        outputs = [new_names.get(name, name) for name in node.outputs]
        attributes = b"".join(_field(5, attribute) for attribute in node.attributes.values())
        if operator == "Neg":
            operator = "Mul"
            inputs.append(_MINUS_ONE)
        elif operator == "Transpose" and outputs[0] in large:
            order = node.integers("perm")
            if len(order) != _MAX_DIMENSIONS + 1 or order[0] != 0:
                raise ValueError(f"The operator {node.name} moves the first dimension")
            attributes = _integers_attribute("perm", [axis - 1 for axis in order[1:]])
        elif operator == "Reshape" and outputs[0] in large:
            shape = np.frombuffer(_content(weights[inputs[1]]), np.int64)
            if len(shape) != _MAX_DIMENSIONS + 1 or shape[0] != 1 or 0 in shape:
                raise ValueError(f"The operator {node.name} has an unknown shape")
            inputs[1] = f"{outputs[0]}_coreml_shape"
            new_weights.append(_tensor(inputs[1], _INT64, [len(shape) - 1], shape[1:].tobytes()))
        elif operator == "Gather" and outputs[0] in large:
            axis = node.integer("axis")
            if axis < 1:
                raise ValueError(f"The operator {node.name} has an unknown axis")
            smaller = f"{outputs[0]}_coreml_data"
            messages.append(_node("Squeeze", [inputs[0], _FIRST_AXIS], [smaller], smaller))
            inputs[0] = smaller
            attributes = _integer_attribute("axis", axis - 1)
        elif large.intersection(outputs) or (large.intersection(inputs) and operator != "Reshape"):
            raise ValueError(f"The operator {node.name} has more than 5 dimensions")
        used.update(inputs)
        messages.append(_node(operator, inputs, outputs, node.name, attributes))
    messages.append(_node("Cast", [_OUTPUT], [result], _OUTPUT, _integer_attribute("to", _FLOAT)))
    return messages, new_weights, used


def _with_half_precision(name: str, tensor: memoryview) -> list[bytes]:
    """Return the message of a tensor in two parts, with 16 bit instead of 32 bit numbers."""
    kind = _integers(tensor, 2)[0]
    if kind != _FLOAT:
        return [_field(5, tensor)]
    values = np.frombuffer(_content(tensor), np.float32)
    limit = np.finfo(np.float16).max
    halves = np.clip(values, -limit, limit).astype(np.float16)
    # A small divisor must not become 0.
    vanished = (halves == 0) & (values != 0)
    smallest = np.finfo(np.float16).smallest_subnormal
    halves[vanished] = np.copysign(smallest, values[vanished])
    content = halves.tobytes()
    head = _tensor_head(name, _FLOAT16, _integers(tensor, 1)) + _tag(9, len(content))
    return [_tag(5, len(head) + len(content)) + head, content]


def _content(tensor: memoryview) -> memoryview:
    """Return the numbers of a tensor as bytes."""
    content = _messages(tensor, 9)
    if not content:
        raise ValueError(f"The numbers of {_texts(tensor, 8)[0]} are stored in an unknown way")
    return content[0]


def _node(
    operator: str,
    inputs: Iterable[str],
    outputs: Iterable[str],
    name: str,
    attributes: bytes = b"",
) -> bytes:
    values = [_field(1, value) for value in inputs] + [_field(2, value) for value in outputs]
    return _field(1, b"".join([*values, _field(3, name), _field(4, operator), attributes]))


def _integer_attribute(name: str, value: int) -> bytes:
    return _field(5, _field(1, name) + _field(3, value) + _field(20, _INT))


def _integers_attribute(name: str, values: Iterable[int]) -> bytes:
    content = b"".join(_field(8, value) for value in values)
    return _field(5, _field(1, name) + content + _field(20, _INTS))


def _tensor(name: str, kind: int, shape: Iterable[int], content: bytes) -> bytes:
    return _field(5, _tensor_head(name, kind, shape) + _field(9, content))


def _tensor_head(name: str, kind: int, shape: Iterable[int]) -> bytes:
    return b"".join(_field(1, size) for size in shape) + _field(2, kind) + _field(8, name)


def _messages(message: memoryview, number: int) -> list[memoryview]:
    """Return all values of a field that are not numbers."""
    return [
        value for key, value in _fields(message) if key == number and not isinstance(value, int)
    ]


def _texts(message: memoryview, number: int) -> list[str]:
    return [str(value, "utf-8") for value in _messages(message, number)]


def _integers(message: memoryview, number: int) -> list[int]:
    """Return all numbers of a field, which can be stored one by one or packed together."""
    result: list[int] = []
    for key, value in _fields(message):
        if key != number:
            continue
        if isinstance(value, int):
            result.append(value)
            continue
        position = 0
        while position < len(value):
            item, position = _read_number(value, position)
            result.append(item)
    return result


def _fields(message: memoryview) -> Iterator[tuple[int, _Value]]:
    """Yield the number and the value of each field of a protobuf message."""
    position = 0
    while position < len(message):
        tag, position = _read_number(message, position)
        match tag & 7:
            case 0:
                value, position = _read_number(message, position)
                yield tag >> 3, value
            case 2:
                size, position = _read_number(message, position)
                yield tag >> 3, message[position : position + size]
                position += size
            case 5:
                # Only in attributes, which are copied as a whole
                position += 4
            case kind:
                raise ValueError(f"The model has a field of the unknown type {kind}")


def _read_number(data: memoryview, position: int) -> tuple[int, int]:
    """Return the number at a position, and the position after it."""
    result = shift = 0
    while True:
        byte = data[position]
        position += 1
        result |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            # Negative numbers are stored as if they were unsigned.
            return result - 2**64 if result >= 2**63 else result, position


def _field(number: int, value: int | str | bytes | memoryview) -> bytes:
    if isinstance(value, int):
        return _number(number << 3) + _number(value)
    content = value.encode() if isinstance(value, str) else value
    return _tag(number, len(content)) + bytes(content)


def _tag(number: int, size: int) -> bytes:
    """Return what comes before the content of a field."""
    return _number(number << 3 | 2) + _number(size)


def _number(value: int) -> bytes:
    value %= 2**64
    result = bytearray()
    while value > 127:
        result.append(value & 127 | 128)
        value >>= 7
    result.append(value)
    return bytes(result)
