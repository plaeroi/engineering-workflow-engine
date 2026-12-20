"""Statistical intelligence operations with explicit ddof and constant-dataset handling."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ewe.contracts.limits import DEFAULT_RESOURCE_LIMITS
from ewe.contracts.ports import PortSpec, PortType
from ewe.operations._helpers import domain_error, require_finite, require_numpy
from ewe.registry.contracts import OperationCategory, OperationSpec
from ewe.registry.registry import OperationRegistry


class DdofConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ddof: Literal[0, 1] = 1


class QuantileConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    q: float = Field(ge=0.0, le=1.0)


class PolyRegressionConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    degree: int = Field(default=2, ge=1, le=DEFAULT_RESOURCE_LIMITS.max_regression_degree)


class HistogramConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bins: int = Field(default=10, ge=1, le=1000)


class OutlierConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    method: Literal["mad", "zscore"] = "mad"
    threshold: float = Field(default=3.5, gt=0.0)


def _handle_weighted_mean(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    vals: list[float] = inputs["values"]
    weights: list[float] = inputs["weights"]
    if len(vals) != len(weights):
        raise domain_error("values and weights must have equal length.", port="weights")
    if any(w < 0.0 for w in weights):
        raise domain_error("Weights must be non-negative.", port="weights")
    w_sum = math.fsum(weights)
    if w_sum <= 0.0:
        raise domain_error("Sum of weights must be strictly positive.", port="weights")
    num = math.fsum(v * w for v, w in zip(vals, weights, strict=True))
    return {"weighted_mean": require_finite(num / w_sum, "weighted_mean")}


def _handle_summary(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    arr = np.asarray(inputs["values"], dtype=float)
    n = int(arr.size)
    mean_v = float(np.mean(arr))
    med_v = float(np.median(arr))
    pop_var = float(np.var(arr, ddof=0))
    pop_std = math.sqrt(pop_var)
    sample_var = float(np.var(arr, ddof=1)) if n >= 2 else None
    sample_std = math.sqrt(sample_var) if sample_var is not None else None
    q25 = float(np.percentile(arr, 25.0))
    q75 = float(np.percentile(arr, 75.0))
    iqr = q75 - q25
    mad = float(np.median(np.abs(arr - med_v)))
    return {
        "summary": {
            "count": n,
            "mean": require_finite(mean_v, "mean"),
            "median": require_finite(med_v, "median"),
            "population_variance": require_finite(pop_var, "population_variance"),
            "population_std": require_finite(pop_std, "population_std"),
            "sample_variance": (
                require_finite(sample_var, "sample_variance") if sample_var is not None else None
            ),
            "sample_std": (
                require_finite(sample_std, "sample_std") if sample_std is not None else None
            ),
            "q25": require_finite(q25, "q25"),
            "q75": require_finite(q75, "q75"),
            "iqr": require_finite(iqr, "iqr"),
            "mad": require_finite(mad, "mad"),
        }
    }


def _handle_quantile(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    arr = np.asarray(inputs["values"], dtype=float)
    val = float(np.quantile(arr, float(cfg["q"])))
    return {"quantile": require_finite(val, "quantile")}


def _handle_covariance(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    x = np.asarray(inputs["x"], dtype=float)
    y = np.asarray(inputs["y"], dtype=float)
    if x.size != y.size:
        raise domain_error("x and y must have equal length.", port="y")
    ddof = int(cfg["ddof"])
    if x.size <= ddof:
        raise domain_error(f"At least {ddof + 1} samples required for ddof={ddof}.", port="x")
    cov_mat = np.cov(x, y, ddof=ddof)
    return {"covariance": require_finite(float(cov_mat[0, 1]), "covariance")}


def _handle_pearson(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    x = np.asarray(inputs["x"], dtype=float)
    y = np.asarray(inputs["y"], dtype=float)
    if x.size != y.size:
        raise domain_error("x and y must have equal length.", port="y")
    if x.size < 2:
        raise domain_error("At least 2 samples required for Pearson correlation.", port="x")
    if float(np.std(x)) == 0.0 or float(np.std(y)) == 0.0:
        raise domain_error("Pearson correlation is undefined for constant datasets.", port="x")
    r = float(np.corrcoef(x, y)[0, 1])
    return {"r": require_finite(r, "r")}


def _handle_spearman(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    try:
        from scipy import stats
    except ImportError as exc:
        raise domain_error("Spearman correlation requires optional 'scipy' dependency.") from exc
    x = np.asarray(inputs["x"], dtype=float)
    y = np.asarray(inputs["y"], dtype=float)
    if x.size != y.size:
        raise domain_error("x and y must have equal length.", port="y")
    if x.size < 2:
        raise domain_error("At least 2 samples required for Spearman correlation.", port="x")
    if float(np.std(x)) == 0.0 or float(np.std(y)) == 0.0:
        raise domain_error("Spearman correlation is undefined for constant datasets.", port="x")
    res = stats.spearmanr(x, y)
    rho = float(res.statistic)
    if not math.isfinite(rho):
        raise domain_error("Spearman correlation produced nonfinite result.")
    return {"rho": rho}


def _compute_fit_metrics(y_true: Any, y_pred: Any, np: Any) -> tuple[float, float, float]:
    diff = y_true - y_pred
    rmse = float(np.sqrt(np.mean(diff * diff)))
    mae = float(np.mean(np.abs(diff)))
    ss_res = float(np.sum(diff * diff))
    ss_tot = float(np.sum((y_true - np.mean(y_true)) ** 2))
    if ss_tot == 0.0:
        raise domain_error("R-squared is undefined when y_true has zero variance.")
    r2 = 1.0 - (ss_res / ss_tot)
    return (
        require_finite(rmse, "rmse"),
        require_finite(mae, "mae"),
        require_finite(r2, "r_squared"),
    )


def _handle_linear_regression(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    x = np.asarray(inputs["x"], dtype=float)
    y = np.asarray(inputs["y"], dtype=float)
    if x.size != y.size:
        raise domain_error("x and y must have equal length.", port="y")
    if x.size < 2:
        raise domain_error("At least 2 samples required for linear regression.", port="x")
    if float(np.std(x)) == 0.0:
        raise domain_error("Linear regression requires non-constant x values.", port="x")
    slope, intercept = np.polyfit(x, y, 1)
    y_pred = slope * x + intercept
    rmse, mae, r2 = _compute_fit_metrics(y, y_pred, np)
    return {
        "slope": require_finite(float(slope), "slope"),
        "intercept": require_finite(float(intercept), "intercept"),
        "r_squared": r2,
        "rmse": rmse,
        "mae": mae,
        "predictions": [require_finite(float(v), "predictions") for v in y_pred.tolist()],
    }


def _handle_poly_regression(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    x = np.asarray(inputs["x"], dtype=float)
    y = np.asarray(inputs["y"], dtype=float)
    deg = int(cfg["degree"])
    if x.size != y.size:
        raise domain_error("x and y must have equal length.", port="y")
    if x.size <= deg:
        raise domain_error(
            f"At least degree + 1 ({deg + 1}) samples required, got {x.size}.",
            port="x",
        )
    coeffs = np.polyfit(x, y, deg)
    y_pred = np.polyval(coeffs, x)
    rmse, mae, r2 = _compute_fit_metrics(y, y_pred, np)
    return {
        "coefficients": [require_finite(float(c), "coefficients") for c in coeffs.tolist()],
        "r_squared": r2,
        "rmse": rmse,
        "mae": mae,
        "predictions": [require_finite(float(v), "predictions") for v in y_pred.tolist()],
    }


def _handle_error_metrics(inputs: dict[str, Any], _cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    yt = np.asarray(inputs["y_true"], dtype=float)
    yp = np.asarray(inputs["y_pred"], dtype=float)
    if yt.size != yp.size:
        raise domain_error("y_true and y_pred must have equal length.", port="y_pred")
    rmse, mae, r2 = _compute_fit_metrics(yt, yp, np)
    return {"rmse": rmse, "mae": mae, "r_squared": r2}


def _handle_histogram(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    arr = np.asarray(inputs["values"], dtype=float)
    counts, edges = np.histogram(arr, bins=int(cfg["bins"]))
    return {
        "counts": [int(c) for c in counts.tolist()],
        "bin_edges": [require_finite(float(e), "bin_edges") for e in edges.tolist()],
    }


def _handle_outlier_flags(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    np = require_numpy()
    arr = np.asarray(inputs["values"], dtype=float)
    thresh = float(cfg["threshold"])
    if cfg["method"] == "mad":
        med = float(np.median(arr))
        mad = float(np.median(np.abs(arr - med)))
        if mad == 0.0:
            flags = [False] * int(arr.size)
        else:
            mod_z = 0.6744897501960817 * np.abs(arr - med) / mad
            flags = [bool(v > thresh) for v in mod_z.tolist()]
    else:
        mean_v = float(np.mean(arr))
        std_v = float(np.std(arr, ddof=1)) if arr.size >= 2 else 0.0
        if std_v == 0.0:
            flags = [False] * int(arr.size)
        else:
            z = np.abs(arr - mean_v) / std_v
            flags = [bool(v > thresh) for v in z.tolist()]
    indices = [idx for idx, flag in enumerate(flags) if flag]
    return {
        "flags": {"mask": flags},
        "outlier_indices": indices,
        "outlier_count": len(indices),
    }


def register_statistics_operations(registry: OperationRegistry) -> None:
    """Register statistical analysis operations."""
    vals_in = PortSpec(
        name="values", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector"
    )
    x_in = PortSpec(name="x", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector")
    y_in = PortSpec(name="y", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector")

    registry.register(
        OperationSpec(
            operation_id="stats.weighted_mean",
            version="1.0.0",
            name="Weighted Arithmetic Mean",
            description="Computes sum(w_i * x_i) / sum(w_i).",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(
                vals_in,
                PortSpec(
                    name="weights", port_type=PortType.BOUNDED_ARRAY, min_length=1, shape="vector"
                ),
            ),
            outputs=(PortSpec(name="weighted_mean", port_type=PortType.FLOAT, shape="scalar"),),
            formula="sum(w_i * x_i) / sum(w_i)",
        ),
        _handle_weighted_mean,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.summary",
            version="1.0.0",
            name="Descriptive Statistical Summary",
            description="Computes mean, median, population & sample variance/std, quartiles, IQR, and MAD.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(vals_in,),
            outputs=(PortSpec(name="summary", port_type=PortType.JSON_OBJECT),),
            scientific_assumptions=(
                "Explicitly distinguishes population (ddof=0) and sample (ddof=1) variance/std.",
            ),
            optional_dependencies=("numpy",),
        ),
        _handle_summary,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.quantile",
            version="1.0.0",
            name="Quantile",
            description="Computes sample quantile at probability q in [0, 1].",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(vals_in,),
            outputs=(PortSpec(name="quantile", port_type=PortType.FLOAT, shape="scalar"),),
            optional_dependencies=("numpy",),
        ),
        _handle_quantile,
        config_model=QuantileConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.covariance",
            version="1.0.0",
            name="Covariance",
            description="Computes sample (ddof=1) or population (ddof=0) covariance between x and y.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(x_in, y_in),
            outputs=(PortSpec(name="covariance", port_type=PortType.FLOAT, shape="scalar"),),
            optional_dependencies=("numpy",),
        ),
        _handle_covariance,
        config_model=DdofConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.pearson_correlation",
            version="1.0.0",
            name="Pearson Correlation",
            description="Computes Pearson correlation coefficient r (rejects constant datasets).",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(x_in, y_in),
            outputs=(PortSpec(name="r", port_type=PortType.FLOAT, shape="scalar"),),
            optional_dependencies=("numpy",),
        ),
        _handle_pearson,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.spearman_correlation",
            version="1.0.0",
            name="Spearman Rank Correlation",
            description="Computes Spearman rank correlation rho (rejects constant datasets).",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(x_in, y_in),
            outputs=(PortSpec(name="rho", port_type=PortType.FLOAT, shape="scalar"),),
            optional_dependencies=("numpy", "scipy"),
        ),
        _handle_spearman,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.linear_regression",
            version="1.0.0",
            name="Ordinary Least-Squares Linear Regression",
            description="Fits y = slope * x + intercept and reports R^2, RMSE, MAE, and predictions.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(x_in, y_in),
            outputs=(
                PortSpec(name="slope", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="intercept", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="r_squared", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="rmse", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="mae", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="predictions", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
            ),
            scientific_assumptions=(
                "In-sample R^2 and RMSE measure descriptive fit only, not out-of-sample predictive validity.",
            ),
            optional_dependencies=("numpy",),
        ),
        _handle_linear_regression,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.polynomial_regression",
            version="1.0.0",
            name="Bounded Polynomial Regression",
            description="Fits a bounded-degree polynomial (descending powers) and reports fit metrics.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(x_in, y_in),
            outputs=(
                PortSpec(name="coefficients", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
                PortSpec(name="r_squared", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="rmse", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="mae", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="predictions", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
            ),
            optional_dependencies=("numpy",),
        ),
        _handle_poly_regression,
        config_model=PolyRegressionConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.error_metrics",
            version="1.0.0",
            name="Regression Error Metrics",
            description="Computes RMSE, MAE, and R-squared between y_true and y_pred.",
            category=OperationCategory.VALIDATION,
            inputs=(
                PortSpec(name="y_true", port_type=PortType.BOUNDED_ARRAY, min_length=1),
                PortSpec(name="y_pred", port_type=PortType.BOUNDED_ARRAY, min_length=1),
            ),
            outputs=(
                PortSpec(name="rmse", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="mae", port_type=PortType.FLOAT, shape="scalar"),
                PortSpec(name="r_squared", port_type=PortType.FLOAT, shape="scalar"),
            ),
            optional_dependencies=("numpy",),
        ),
        _handle_error_metrics,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.histogram",
            version="1.0.0",
            name="Histogram",
            description="Computes histogram bin counts and bin edges.",
            category=OperationCategory.ENGINEERING_ANALYSIS,
            inputs=(vals_in,),
            outputs=(
                PortSpec(name="counts", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
                PortSpec(name="bin_edges", port_type=PortType.BOUNDED_ARRAY, shape="vector"),
            ),
            optional_dependencies=("numpy",),
        ),
        _handle_histogram,
        config_model=HistogramConfig,
    )

    registry.register(
        OperationSpec(
            operation_id="stats.outlier_flags",
            version="1.0.0",
            name="Outlier Flagging",
            description="Identifies potential outliers using modified Z-score (MAD) or Z-score without deleting observations.",
            category=OperationCategory.VALIDATION,
            inputs=(vals_in,),
            outputs=(
                PortSpec(name="flags", port_type=PortType.JSON_OBJECT),
                PortSpec(name="outlier_indices", port_type=PortType.BOUNDED_ARRAY),
                PortSpec(name="outlier_count", port_type=PortType.INTEGER, shape="scalar"),
            ),
            scientific_assumptions=("Flags observations only; never deletes data automatically.",),
            optional_dependencies=("numpy",),
        ),
        _handle_outlier_flags,
        config_model=OutlierConfig,
    )
