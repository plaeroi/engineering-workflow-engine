"""Example C — Failure propagation and downstream skipping using the EWE Python SDK."""

from ewe import WorkflowBuilder, WorkflowEngine


def main() -> None:
    builder = WorkflowBuilder(
        workflow_id="example_c_failure_propagation",
        name="Example C - Failure Propagation",
        description="Division by zero -> Dependent operation skipped -> Structured failure.",
    )
    builder.add_node("divide_by_zero", "math.divide")
    builder.bind_literal("divide_by_zero", "numerator", 100.0)
    builder.bind_literal("divide_by_zero", "denominator", 0.0)

    builder.add_node(
        "downstream_scale",
        "math.linear_transform",
        config={"scale": 2.0, "offset": 1.0},
    )
    builder.connect("divide_by_zero", "result", "downstream_scale", "x")
    builder.declare_output("final_value", "downstream_scale", "y")

    workflow = builder.build()
    engine = WorkflowEngine()
    result = engine.run(workflow)
    print(f"Workflow State: {result.state.value}")
    for nid, nres in result.node_results.items():
        print(f"  Node '{nid}': {nres.state.value}")
    for diag in result.diagnostics:
        print(f"  Diagnostic: {diag.format_compact()}")


if __name__ == "__main__":
    main()
