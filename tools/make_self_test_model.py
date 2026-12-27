"""Create the small ONNX model that the self-test runs.

Only needed again when the model in cutout.core.self_test changes.
"""

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

from cutout.core.self_test import DATA_DIR, MODEL_INPUT_SIZE, MODEL_NAME, MODEL_WEIGHTS

# Older than the newest versions, which onnxruntime may not support yet
OPSET = 21
IR_VERSION = 10


def main() -> None:
    """Write the model to the package."""
    height, width = MODEL_WEIGHTS.shape
    output_shape = [1, 1, MODEL_INPUT_SIZE - height + 1, MODEL_INPUT_SIZE - width + 1]
    graph = helper.make_graph(
        [
            # CoreML does not load the model without explicit pads.
            helper.make_node("Conv", ["input", "weights"], ["sums"], pads=[0, 0, 0, 0]),
            helper.make_node("Sigmoid", ["sums"], ["output"]),
        ],
        "self-test",
        [
            helper.make_tensor_value_info(
                "input", TensorProto.FLOAT, [1, 1, MODEL_INPUT_SIZE, MODEL_INPUT_SIZE]
            )
        ],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, output_shape)],
        [numpy_helper.from_array(MODEL_WEIGHTS[np.newaxis, np.newaxis], "weights")],
    )
    model = helper.make_model(
        graph, opset_imports=[helper.make_opsetid("", OPSET)], ir_version=IR_VERSION
    )
    onnx.checker.check_model(model, full_check=True)
    onnx.save_model(model, DATA_DIR / MODEL_NAME)


if __name__ == "__main__":
    main()
