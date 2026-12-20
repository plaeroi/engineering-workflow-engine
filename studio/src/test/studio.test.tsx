import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { flowToWorkflow, workflowToFlow } from "../utils/workflowMapper";
import { OverviewWorkspace } from "../workspaces/OverviewWorkspace";
import { VisualizationWorkspace } from "../workspaces/VisualizationWorkspace";
import { OperationLabWorkspace } from "../workspaces/OperationLabWorkspace";
import { EweApiClient, resolveInitialToken } from "../api/client";
import type { OperationCatalogItem, WorkflowDefinition } from "../types/ewe";

const SAMPLE_CATALOG: OperationCatalogItem[] = [
  {
    operation_id: "aero.dynamic_pressure",
    version: "1.0.0",
    name: "Dynamic Pressure",
    category: "aerospace",
    description: "Computes incompressible dynamic pressure q = 0.5 * rho * V^2.",
    formula: "q = \\frac{1}{2} \\rho V^2",
    domain_description: "density > 0, velocity >= 0",
    inputs: [
      {
        name: "density",
        port_type: "float",
        required: true,
        allow_null: false,
        has_default: false,
        default_value: null,
        description: "Air density",
        unit_hint: "kg/m^3",
        quantity_kind: "mass_density",
        expected_dimensions: null,
        reference_frame: null,
        shape: null,
        domain_constraint: null,
        tolerance: null,
      },
      {
        name: "velocity",
        port_type: "float",
        required: true,
        allow_null: false,
        has_default: false,
        default_value: null,
        description: "Airspeed",
        unit_hint: "m/s",
        quantity_kind: "speed",
        expected_dimensions: null,
        reference_frame: null,
        shape: null,
        domain_constraint: null,
        tolerance: null,
      },
    ],
    outputs: [
      {
        name: "dynamic_pressure",
        port_type: "float",
        required: true,
        allow_null: false,
        has_default: false,
        default_value: null,
        description: "Dynamic pressure",
        unit_hint: "Pa",
        quantity_kind: "pressure",
        expected_dimensions: null,
        reference_frame: null,
        shape: null,
        domain_constraint: null,
        tolerance: null,
      },
    ],
    config_schema: {},
    determinism: "deterministic",
    side_effect: "pure",
    scientific_assumptions: ["Incompressible continuum flow"],
    numerical_limitations: [],
    references: [],
    optional_dependencies: [],
    dependencies_available: true,
    dependency_status: {},
  },
];

const SAMPLE_WORKFLOW: WorkflowDefinition = {
  workflow_id: "wf_test",
  name: "Test Workflow",
  description: "Test",
  schema_version: "1.0.0",
  revision: 1,
  inputs: [],
  outputs: [{ name: "q", source_node: "q_node", source_port: "dynamic_pressure" }],
  metadata: {},
  tags: [],
  nodes: [
    {
      node_id: "q_node",
      operation_id: "aero.dynamic_pressure",
      operation_version: "1.0.0",
      display_name: "Dynamic Pressure",
      config: {},
      input_bindings: {
        density: { kind: "literal", value: 1.225 },
        velocity: { kind: "literal", value: 100.0 },
      },
      metadata: {},
    },
  ],
  edges: [],
  visual: { node_positions: { q_node: { x: 120, y: 240 } } },
};

describe("EWE Studio Frontend", () => {
  it("round-trips workflowToFlow and flowToWorkflow preserving visual positions", () => {
    const catalogMap = new Map(SAMPLE_CATALOG.map((op) => [`${op.operation_id}@${op.version}`, op]));
    const { nodes, edges } = workflowToFlow(SAMPLE_WORKFLOW, catalogMap);
    expect(nodes).toHaveLength(1);
    expect(nodes[0].id).toBe("q_node");
    expect(nodes[0].position).toEqual({ x: 120, y: 240 });
    expect(edges).toHaveLength(0);

    const roundTripped = flowToWorkflow(SAMPLE_WORKFLOW, nodes, edges);
    expect(roundTripped.workflow_id).toBe("wf_test");
    expect(roundTripped.nodes[0].operation_id).toBe("aero.dynamic_pressure");
    expect(roundTripped.visual?.node_positions?.q_node).toEqual({ x: 120, y: 240 });
  });

  it("renders OverviewWorkspace with accurate catalog count and quick-start examples", () => {
    const onLoad = vi.fn();
    const onNav = vi.fn();
    render(
      <OverviewWorkspace
        operations={SAMPLE_CATALOG}
        runs={[]}
        examples={[{ filename: "aero.json", workflow: SAMPLE_WORKFLOW }]}
        workspaceStatus={{ open: false }}
        systemInfo={{ version: "0.5.0" }}
        onLoadWorkflow={onLoad}
        onNavigate={onNav}
        onSelectRun={vi.fn()}
      />
    );
    expect(screen.getByText("Engineering Workflow Engine Studio")).toBeInTheDocument();
    expect(screen.getByText("Test Workflow")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Load in Designer"));
    expect(onLoad).toHaveBeenCalledWith(SAMPLE_WORKFLOW);
    expect(onNav).toHaveBeenCalledWith("designer");
  });

  it("renders honest empty state in VisualizationWorkspace when no run data exists", () => {
    render(
      <VisualizationWorkspace
        runDetail={null}
        baselineRunDetail={null}
        experimentResult={null}
        theme="dark"
        reducedMotion={false}
      />
    );
    expect(screen.getByText("No plottable run or experiment data loaded yet.")).toBeInTheDocument();
  });

  it("renders OperationLabWorkspace with typed ports, units, and formulation", () => {
    const mockApi = {
      executeOperation: vi.fn(),
    } as unknown as EweApiClient;
    render(<OperationLabWorkspace api={mockApi} catalog={SAMPLE_CATALOG} />);
    expect(screen.getByText("aero.dynamic_pressure")).toBeInTheDocument();
    expect(screen.getByText(/kg\/m\^3/)).toBeInTheDocument();
    expect(screen.getByText(/Incompressible continuum flow/)).toBeInTheDocument();
  });

  it("authenticates session via POST /api/auth/session without URL or browser storage", async () => {
    sessionStorage.clear();
    localStorage.clear();
    expect(resolveInitialToken()).toBe("");

    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ authenticated: true }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const client = new EweApiClient();
    const res = await client.authenticateSession("valid-token");
    expect(res.authenticated).toBe(true);
    expect(client.getToken()).toBe("");
    expect(sessionStorage.getItem("ewe_studio_token")).toBeNull();
    expect(localStorage.getItem("ewe_studio_token")).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/session",
      expect.objectContaining({
        method: "POST",
        credentials: "same-origin",
      })
    );

    vi.unstubAllGlobals();
  });
});
