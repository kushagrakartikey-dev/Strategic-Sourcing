"""Shared validation harness.

Every analytical module in src/sourcing/ is handed a single ValidationRegister
instance for the run and adds ERROR gates (correctness invariants that must
hold, e.g. "PVM residual is zero") or WARN findings (business findings worth
surfacing, e.g. "compliance coverage below target") to it. The register is
reset once at the start of each pipeline run so results never accumulate
across runs, then serialised to outputs/reports/validation_report.json.

WARN findings that represent genuine business results (e.g. a category is
non-compliant, coverage is below target) must stay WARN — they are not bugs
to be silenced, they are things a buyer needs to see.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class Finding:
    level: str            # "ERROR" or "WARN"
    gate: str              # short stable identifier, e.g. "PVM_RECONCILIATION"
    module: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


class ValidationRegister:
    """Accumulates ERROR gates and WARN findings for a single pipeline run."""

    def __init__(self) -> None:
        self._findings: list[Finding] = []
        self._run_started_at: str | None = None
        self.reset()

    def reset(self) -> None:
        self._findings = []
        self._run_started_at = datetime.utcnow().isoformat()

    # -- recording -----------------------------------------------------
    def error(self, gate: str, message: str, module: str, **details: Any) -> None:
        self._findings.append(Finding("ERROR", gate, module, message, details))

    def warn(self, gate: str, message: str, module: str, **details: Any) -> None:
        self._findings.append(Finding("WARN", gate, module, message, details))

    def check(
        self,
        condition: bool,
        gate: str,
        message: str,
        module: str,
        level: str = "ERROR",
        **details: Any,
    ) -> bool:
        """Record a finding only if `condition` is False. Returns condition."""
        if not condition:
            if level == "ERROR":
                self.error(gate, message, module, **details)
            else:
                self.warn(gate, message, module, **details)
        return condition

    def assert_close(
        self,
        actual: float,
        expected: float,
        gate: str,
        message: str,
        module: str,
        tolerance: float = 1e-6,
        **details: Any,
    ) -> bool:
        ok = math.isclose(actual, expected, abs_tol=tolerance, rel_tol=tolerance)
        return self.check(
            ok, gate, message, module,
            actual=actual, expected=expected, tolerance=tolerance, **details,
        )

    # -- querying --------------------------------------------------------
    @property
    def findings(self) -> list[Finding]:
        return list(self._findings)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self._findings if f.level == "ERROR"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self._findings if f.level == "WARN"]

    def has_errors(self) -> bool:
        return len(self.errors) > 0

    def summary(self) -> dict[str, Any]:
        return {
            "run_started_at": self._run_started_at,
            "n_errors": len(self.errors),
            "n_warnings": len(self.warnings),
            "status": "FAIL" if self.has_errors() else "PASS",
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary(),
            "findings": [asdict(f) for f in self._findings],
        }

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2, default=str)

    def raise_if_errors(self) -> None:
        if self.has_errors():
            msgs = "; ".join(f"[{f.gate}] {f.message}" for f in self.errors)
            raise ValidationError(f"{len(self.errors)} validation gate(s) failed: {msgs}")


class ValidationError(RuntimeError):
    pass
