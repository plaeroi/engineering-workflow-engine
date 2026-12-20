"""Example B — Aerospace computation using the EWE Python SDK."""

from ewe import PortType, WorkflowBuilder, WorkflowEngine


def main() -> None:
    builder = WorkflowBuilder(
        workflow_id="example_b_aerospace_forces",
        name="Example B - Aerospace Forces Computation",
        description="Density and velocity -> Dynamic pressure -> Lift and drag forces (SI).",
        tags=["example", "aerospace", "si"],
    )
    builder.declare_input("density", PortType.FLOAT, unit_hint="kg/m^3")
    builder.declare_input("velocity", PortType.FLOAT, unit_hint="m/s")

    builder.add_node("dynamic_pressure", "aero.dynamic_pressure")
    builder.bind_workflow_input("dynamic_pressure", "density", "density")
    builder.bind_workflow_input("dynamic_pressure", "velocity", "velocity")

    builder.add_node("lift_force", "aero.lift_force")
    builder.connect("dynamic_pressure", "dynamic_pressure", "lift_force", "dynamic_pressure")
    builder.bind_literal("lift_force", "reference_area", 20.0)
    builder.bind_literal("lift_force", "lift_coefficient", 0.5)

    builder.add_node("drag_force", "aero.drag_force")
    builder.connect("dynamic_pressure", "dynamic_pressure", "drag_force", "dynamic_pressure")
    builder.bind_literal("drag_force", "reference_area", 20.0)
    builder.bind_literal("drag_force", "drag_coefficient", 0.03)

    builder.declare_output("dynamic_pressure_pa", "dynamic_pressure", "dynamic_pressure")
    builder.declare_output("lift_force_n", "lift_force", "lift_force")
    builder.declare_output("drag_force_n", "drag_force", "drag_force")

    workflow = builder.build()
    engine = WorkflowEngine()
    result = engine.run(workflow, inputs={"density": 1.225, "velocity": 100.0})
    print(f"State:   {result.state.value}")
    print(f"Outputs: {result.outputs}")


if __name__ == "__main__":
    main()
