import sys
from pathlib import Path

import numpy as np
import onnx
import pytest
from onnx import NodeProto, TensorProto, helper, numpy_helper

from cutout.core.coreml_model import convert_for_coreml
from cutout.core.onnx_session import Processor, load_session

PROCESSORS = list(Processor) if sys.platform == "darwin" else [Processor.CPU]
SHAPE = [1, 4, 8, 8]
WEIGHTS = {
    "factors": np.linspace(-2, 2, 4, dtype=np.float32).reshape(1, 4, 1, 1),
    "windows": np.array([1, 4, 2, 4, 2, 4]),
    "joined": np.array([1, 16, 4, 4]),
    "columns": np.array([1, 4, 4, 2, 8]),
    "patches": np.array([[0, 1, 2], [1, 2, 3]]),
    "flat": np.array([1, 4, 2 * 3 * 2 * 8]),
}

NEG = [helper.make_node("Neg", ["scaled"], ["result"])]
WINDOWS = [
    helper.make_node("Reshape", ["scaled", "windows"], ["split"]),
    helper.make_node("Transpose", ["split"], ["swapped"], perm=[0, 1, 3, 5, 2, 4]),
    helper.make_node("Reshape", ["swapped", "joined"], ["result"]),
]
PATCHES = [
    helper.make_node("Reshape", ["scaled", "columns"], ["five"]),
    helper.make_node("Gather", ["five", "patches"], ["six"], axis=2),
    helper.make_node("Transpose", ["six"], ["swapped"], perm=[0, 1, 5, 4, 2, 3]),
    helper.make_node("Reshape", ["swapped", "flat"], ["result"]),
]


def make_model(nodes: list[NodeProto], **weights: np.ndarray) -> onnx.ModelProto:
    """Return a model that scales its input and then runs the nodes."""
    used = {name for node in nodes for name in node.input} | {"factors"}
    graph = helper.make_graph(
        [helper.make_node("Mul", ["input", "factors"], ["scaled"]), *nodes],
        "test",
        [helper.make_tensor_value_info("input", TensorProto.FLOAT, SHAPE)],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, None)],
        [
            numpy_helper.from_array(value, name)
            for name, value in (WEIGHTS | weights).items()
            if name in used
        ],
    )
    # Something after the nodes, so that the output is never one of their values
    graph.node.append(helper.make_node("Sigmoid", ["result"], ["output"]))
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 18)], ir_version=10)
    # Stores the shapes between the operators, as in the real model
    return onnx.shape_inference.infer_shapes(model, strict_mode=True)


def convert(model: onnx.ModelProto) -> bytes:
    return convert_for_coreml(memoryview(model.SerializeToString()), "test1")


@pytest.mark.parametrize("processor", PROCESSORS)
@pytest.mark.parametrize("nodes", [NEG, WINDOWS, PATCHES], ids=["neg", "windows", "patches"])
def test_converted_model_is_supported_and_gives_the_same_result(
    nodes: list[NodeProto], processor: Processor, tmp_path: Path
) -> None:
    original = make_model(nodes)
    content = convert(original)
    converted = onnx.load_from_string(content)

    onnx.checker.check_model(converted, full_check=True)
    assert "Neg" not in {node.op_type for node in converted.graph.node}
    shapes = onnx.shape_inference.infer_shapes(converted, strict_mode=True).graph.value_info
    assert len(shapes) >= len(nodes)
    assert all(len(value.type.tensor_type.shape.dim) <= 5 for value in shapes)

    values = np.random.default_rng(0).normal(size=SHAPE).astype(np.float32)
    # Loading fails on CoreML if it does not support an operator.
    session = load_session(content, processor, tmp_path)
    result = np.asarray(session.run(["output"], {"input": values})[0])
    reference = load_session(original.SerializeToString(), Processor.CPU, tmp_path)
    expected = np.asarray(reference.run(["output"], {"input": values})[0])
    assert result.dtype == np.float32
    assert result.shape == expected.shape
    assert result == pytest.approx(expected, abs=2e-3)


def test_weights_have_half_precision_and_never_become_zero_or_infinite() -> None:
    factors = np.array([0, 1e-12, -1e-12, 1e9], np.float32).reshape(1, 4, 1, 1)
    model = onnx.load_from_string(convert(make_model(NEG, factors=factors)))
    weights = {item.name: numpy_helper.to_array(item) for item in model.graph.initializer}
    assert weights["factors"].dtype == np.float16
    assert weights["factors"].shape == factors.shape
    smallest = 2.0**-24
    assert weights["factors"].flatten().tolist() == [0, smallest, -smallest, 65504]


def test_unused_shapes_are_left_out() -> None:
    model = onnx.load_from_string(convert(make_model(WINDOWS)))
    used = {name for node in model.graph.node for name in node.input}
    assert "windows" not in {item.name for item in model.graph.initializer}
    assert "joined" in {item.name for item in model.graph.initializer} & used


def test_the_cache_key_is_stored() -> None:
    model = onnx.load_from_string(convert(make_model(NEG)))
    assert {item.key: item.value for item in model.metadata_props} == {"COREML_CACHE_KEY": "test1"}


@pytest.mark.parametrize(
    "nodes",
    [
        [helper.make_node("Cast", ["scaled"], ["result"], to=TensorProto.FLOAT)],
        [
            helper.make_node("Constant", [], ["one"], value=numpy_helper.from_array(np.ones(1))),
            helper.make_node("Mul", ["scaled", "one"], ["result"]),
        ],
        [
            WINDOWS[0],
            helper.make_node("Transpose", ["split"], ["swapped"], perm=[1, 0, 3, 5, 2, 4]),
            WINDOWS[2],
        ],
        [
            *WINDOWS[:2],
            helper.make_node("Relu", ["swapped"], ["positive"]),
            helper.make_node("Reshape", ["positive", "joined"], ["result"]),
        ],
    ],
    ids=["cast", "constant", "first dimension", "large value"],
)
def test_unknown_operators_are_refused(nodes: list[NodeProto]) -> None:
    model = make_model(nodes)
    with pytest.raises(ValueError, match="operator"):
        convert(model)
