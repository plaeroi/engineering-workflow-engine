# Optional length checks

With engineering-semantic-layer 0.8.0 available in the same environment, import ESLLengthProvider from ewe.contracts.esl_length. Instantiate it in trusted application code. Call validate_quantity or validate_port_connection before submission and require PASS. Then call convert_unit(value, from_unit, to_unit) and use the returned scalar only on PASS.

Both sides must declare length, compatible units and matching frame identifiers. Dimension expressions return INSUFFICIENT_CONTEXT. The provider does not transform coordinates or run automatically during execution. Existing standalone workflows keep their structural checks.
