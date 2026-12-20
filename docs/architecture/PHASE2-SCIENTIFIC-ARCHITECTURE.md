# EWE Phase 02 — Scientific Computation Intelligence Architecture

**Version:** `0.2.0`

## 1. Modular Scientific Operation Library (`src/ewe/operations/`)

Phase 02 expands the built-in pure-computation registry into modular domain packages while preserving all Phase 01 operation IDs and versions:

- `builtin.py` — Phase 01 core inputs (`core.*`), basic arithmetic/statistics (`math.*`), and baseline aerodynamic/Reynolds ops (`aero.dynamic_pressure`, `aero.lift_force`, `aero.drag_force`, `fluid.reynolds_number`).
- `mathematics/` — Scalar (`abs`, `power`, `sqrt`, `exp`, `ln`, `log10`, `sin`, `cos`, `tan`, `angle_convert`, `bounded_normalize`), vector (`vector_add`, `vector_subtract`, `vector_dot`, `vector_cross`, `vector_magnitude`, `vector_normalize`, `vector_angle`, `vector_projection`, `point_distance`), and matrix (`matrix_add`, `matrix_multiply`, `matrix_transpose`, `matrix_determinant`, `matrix_rank`, `matrix_norm`, `linear_solve`, `least_squares`, `svd`, `qr`, `eigenvalues`, `condition_number`).
- `numerical/` — `finite_difference_derivative`, `gradient`, `trapezoidal_integral`, `simpson_integral`, `linear_interp`, `cubic_spline_interp`, `pchip_interp`, `tabulated_root`, `residual_eval`, `sensitivity_fd`.
- `statistics/` — `weighted_mean`, `summary`, `quantile`, `covariance`, `pearson_correlation`, `spearman_correlation`, `linear_regression`, `polynomial_regression`, `error_metrics`, `histogram`, `outlier_flags`.
- `aerospace/` — `standard_atmosphere` (ISA 0–47,000 m geopotential), aerodynamic performance (`mach_number`, `lift_coefficient`, `drag_coefficient`, `lift_to_drag_ratio`, `wing_aspect_ratio`, `wing_loading`, `induced_drag_coefficient`, `parabolic_drag_polar`, `max_lift_to_drag`, `stall_speed`, `power_required`), and isentropic compressible flow (`isentropic_ratios`, `isentropic_stagnation`, `isentropic_area_ratio`).
- `fluid_mechanics/` — Flow rates, continuity, hydraulic diameter, kinematic viscosity, Froude/Weber/Strouhal/Prandtl/Nusselt/Peclet numbers, Bernoulli pressure, laminar circular-pipe friction (`0 < Re <= 2300`), and Darcy-Weisbach pressure loss.
- `thermodynamics/` — Ideal gas pressure, specific gas constant, sensible heat, heat capacity, closed-system first law, Fourier conduction, Newton cooling, Stefan-Boltzmann radiation, thermal resistance, thermal diffusivity, Biot number, and Fourier number.
- `data_processing/` — Array slicing, concatenation, explicit filtering, sorting, normalization, absolute/relative difference, exact coordinate alignment, and tabular diagnostics/column extraction.
- `verification/` — Scalar error, error norms, residual norms, observed convergence order + Richardson extrapolation + Roache GCI, and standalone linear/covariance-aware uncertainty propagation.
- `visualization/` — Structured visualization data descriptors (`series_descriptor`, `histogram_descriptor`, `matrix_heatmap_descriptor`, `uncertainty_interval_descriptor`) without fabricating missing values or simulation fields.

## 2. Optional Dependencies (`[scientific]`)

Core EWE (`pydantic` only) runs without NumPy or SciPy. Operations requiring `numpy` or `scipy` declare `optional_dependencies` on `OperationSpec`, import them lazily inside handlers, and report live availability via `OperationRegistry.export_catalog()` and `ewe operations describe`.

## 3. Physics-Aware Contracts & ESL Integration Boundary

`PortSpec` includes `expected_dimensions`, `reference_frame`, `shape`, `domain_constraint`, and `tolerance`.
`ewe.contracts.semantic` defines the transport-neutral `SemanticValidationProvider` protocol with explicit outcomes (`PASS`, `FAIL`, `INSUFFICIENT_CONTEXT`, `NOT_APPLICABLE`) and `StandaloneStructuralSemanticProvider` (the default).
Engineering Semantic Layer (ESL) is not bundled or imported; without an ESL provider, unit strings are structurally checked and return `INSUFFICIENT_CONTEXT` rather than `PASS`.

## 4. Deferred Capabilities

- Generic expression-string root finding (deferred until a restricted AST/symbolic expression evaluator is justified; Phase 02 provides `num.tabulated_root`).
- Turbulent pipe friction correlations (Colebrook-White / Moody), normal/oblique shock solvers, and nonlinear/Monte Carlo uncertainty propagation (deferred to Phase 02+/ESL).
- Bounded parallel execution, process-isolated workers, caching, and artifact store (Phases 03–04).
- Visual Engineering Studio (Phase 05) and external solver adapters via Open Engineering MCP (Phase 06).

EWE does not claim formal engineering certification or safety-critical qualification.
