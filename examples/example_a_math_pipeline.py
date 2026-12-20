"""Example A — Mathematical pipeline using the EWE Python SDK."""

from ewe import WorkflowBuilder, WorkflowEngine


def main() -> None:
    builder = WorkflowBuilder(
        workflow_id="example_a_math_pipeline",
        name="Example A - Mathematical Pipeline",
        description="Input array -> Mean -> Linear Scale -> Output.",
        tags=["example", "mathematics"],
    )
    builder.add_node(
        "source_array",
        "core.constant_array",
        config={"values": [10.0, 20.0, 30.0, 40.0]},
    )
    builder.add_node("compute_mean", "math.mean")
    builder.add_node(
        "scale_result",
        "math.linear_transform",
        config={"scale": 2.5, "offset": 5.0},
    )
    builder.connect("source_array", "values", "compute_mean", "values")
    builder.connect("compute_mean", "mean", "scale_result", "x")
    builder.declare_output("mean_value", "compute_mean", "mean")
    builder.declare_output("scaled_value", "scale_result", "y")

    workflow = builder.build()
    engine = WorkflowEngine()
    result = engine.run(workflow)
    print(f"State:   {result.state.value}")
    print(f"Outputs: {result.outputs}")
    print(f"Digest:  {result.semantic_digest}")


if __name__ == "__main__":
    main()
