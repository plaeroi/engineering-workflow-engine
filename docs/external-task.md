# Host-bound external tasks

The ordinary registry still rejects non-pure operations during workflow validation. Trusted Python applications can construct an isolated ewe.registry.external.BoundExternalRegistry with a workflow, operation specification and handler. The binding accepts only that exact workflow object and operation instance. A JSON round trip or a second object with the same identifiers has no grant.

Use one node categorized as EXTERNAL_INTEGRATION with EXTERNAL_INTERACTION and NON_DETERMINISTIC. Do not supply workflow inputs, node bindings, edges, configuration or operation inputs. The application owns the captured arguments and must perform its normal authorization checks before effects. Compile with compile_execution_plan and use execute_plan. The resulting plan contains trusted code and must stay inside the trusted process.

The binding does not grant OS permissions or make an operation idempotent. The application must enforce replay, cancellation, resource limits and recovery. This API is unavailable from workflow JSON and Studio. Install this revision before upgrading the paired UESO integration.
