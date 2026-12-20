export type PortType =
  | "boolean"
  | "integer"
  | "float"
  | "string"
  | "json_object"
  | "bounded_array"
  | "quantity"
  | "dataset"
  | "artifact_ref";

export interface PortSpec {
  name: string;
  port_type: PortType;
  required: boolean;
  allow_null: boolean;
  has_default: boolean;
  default_value: unknown;
  description: string;
  unit_hint: string | null;
  quantity_kind: string | null;
  expected_dimensions: string | null;
  reference_frame: string | null;
  shape: string | null;
  domain_constraint: string | null;
  tolerance: number | null;
}

export interface OperationCatalogItem {
  operation_id: string;
  version: string;
  name: string;
  category: string;
  description: string;
  formula: string;
  domain_description: string;
  inputs: PortSpec[];
  outputs: PortSpec[];
  config_schema: Record<string, unknown>;
  determinism: string;
  side_effect: string;
  scientific_assumptions: string[];
  numerical_limitations: string[];
  references: string[];
  optional_dependencies: string[];
  dependencies_available: boolean;
  dependency_status: Record<string, boolean>;
}

export interface LiteralInputBinding {
  kind: "literal";
  value: unknown;
}

export interface WorkflowInputBinding {
  kind: "workflow_input";
  input_name: string;
}

export type InputBinding = LiteralInputBinding | WorkflowInputBinding;

export interface WorkflowNode {
  node_id: string;
  operation_id: string;
  operation_version: string;
  display_name: string;
  config: Record<string, unknown>;
  input_bindings: Record<string, InputBinding>;
  metadata: Record<string, unknown>;
}

export interface WorkflowEdge {
  source_node: string;
  source_port: string;
  target_node: string;
  target_port: string;
}

export interface WorkflowInputDecl {
  name: string;
  port_type: PortType;
  required: boolean;
  allow_null?: boolean;
  has_default?: boolean;
  default_value?: unknown;
  description?: string;
  unit_hint?: string | null;
}

export interface WorkflowOutputDecl {
  name: string;
  source_node: string;
  source_port: string;
  description?: string;
}

export interface WorkflowVisualMetadata {
  node_positions: Record<string, { x: number; y: number }>;
  viewport?: Record<string, number>;
  annotations?: Record<string, unknown>;
}

export interface WorkflowDefinition {
  workflow_id: string;
  name: string;
  description: string;
  schema_version: string;
  revision: number;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  inputs: WorkflowInputDecl[];
  outputs: WorkflowOutputDecl[];
  metadata: Record<string, unknown>;
  tags: string[];
  visual?: WorkflowVisualMetadata | null;
}

export interface Diagnostic {
  code: string;
  message: string;
  severity: "ERROR" | "WARNING" | "INFO";
  workflow_id?: string | null;
  node_id?: string | null;
  field?: string | null;
  port?: string | null;
  details?: Record<string, unknown>;
}

export interface ExecutionEvent {
  event_id: string;
  run_id: string;
  node_id: string | null;
  event_type: string;
  sequence: number;
  timestamp_utc: string;
  payload: Record<string, unknown>;
}

export type NodeState =
  | "PENDING"
  | "READY"
  | "RUNNING"
  | "SUCCEEDED"
  | "FAILED"
  | "SKIPPED"
  | "CANCELLED";

export interface NodeExecutionResult {
  node_id: string;
  state: NodeState;
  outputs: Record<string, unknown>;
  diagnostics: Diagnostic[];
  duration_seconds: number | null;
}

export interface RunDetail {
  run_id: string;
  tracking_id?: string;
  workflow_id: string;
  workflow_revision?: number;
  semantic_digest?: string;
  state: string;
  outputs?: Record<string, unknown>;
  node_results?: Record<string, NodeExecutionResult>;
  diagnostics?: Diagnostic[];
  duration_seconds?: number;
  metrics?: Record<string, number>;
  provenance?: Record<string, unknown>;
  done: boolean;
}
