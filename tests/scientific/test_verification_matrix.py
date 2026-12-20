"""Systematic verification matrix test covering all 131 built-in operations."""

from __future__ import annotations

from ewe.operations.verification_matrix import run_verification_matrix


def test_full_operation_verification_matrix() -> None:
    report = run_verification_matrix()
    assert report.total_operations == 131
    assert report.failed_count == 0, [e for e in report.entries if e.status == "FAILED"]
    assert report.untested_count == 0, [e for e in report.entries if e.status == "UNTESTED"]
    assert report.verified_count == 131
