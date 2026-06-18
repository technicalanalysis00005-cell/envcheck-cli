#!/usr/bin/env python3
"""
envcheck-cli — Validate .env files against .env.example templates.

Finds missing, extra, and empty environment variables.
Supports type annotations in comments.
Zero dependencies. Python 3.7+.
"""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

__version__ = "1.0.0"

# ─── ANSI Colors ────────────────────────────────────────────────

class C:
    RED = "\033[91m"
    YELLOW = "\033[93m"
    GREEN = "\033[92m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RESET = "\033[0m"

    @staticmethod
    def disable():
        for attr in ("RED", "YELLOW", "GREEN", "CYAN", "BOLD", "DIM", "RESET"):
            setattr(C, attr, "")


# ─── Data Models ────────────────────────────────────────────────

TYPE_VALIDATORS = {
    "string": lambda v: len(v.strip()) > 0,
    "number": lambda v: re.match(r"^-?\d+(\.\d+)?$", v.strip()) is not None,
    "url": lambda v: re.match(r"^[a-zA-Z][a-zA-Z0-9+\-.]*://", v.strip()) is not None,
    "email": lambda v: "@" in v and "." in v.split("@")[-1],
    "boolean": lambda v: v.strip().lower() in ("true", "false", "1", "0", "yes", "no"),
    "ip": lambda v: re.match(
        r"^(\d{1,3}\.){3}\d{1,3}$", v.strip()
    ) is not None and all(0 <= int(p) <= 255 for p in v.strip().split(".")),
}


@dataclass
class VarSpec:
    """Specification for an environment variable from .env.example."""
    name: str
    default_value: str = ""
    var_type: Optional[str] = None  # string, number, url, email, boolean, ip
    required: bool = False
    comment: str = ""


@dataclass
class ValidationResult:
    """Result of checking one variable."""
    name: str
    status: str  # "ok", "missing", "extra", "empty", "type_mismatch"
    severity: str  # "error", "warning", "info"
    message: str = ""
    expected_type: Optional[str] = None
    actual_value: Optional[str] = None


@dataclass
class Report:
    """Full validation report."""
    results: List[ValidationResult] = field(default_factory=list)
    example_file: str = ""
    env_file: str = ""

    @property
    def errors(self) -> List[ValidationResult]:
        return [r for r in self.results if r.severity == "error"]

    @property
    def warnings(self) -> List[ValidationResult]:
        return [r for r in self.results if r.severity == "warning"]

    @property
    def infos(self) -> List[ValidationResult]:
        return [r for r in self.results if r.severity == "info"]

    @property
    def passed(self) -> bool:
        return len(self.errors) == 0


# ─── Parsing ────────────────────────────────────────────────────

def parse_env_file(path: str) -> Dict[str, str]:
    """Parse a .env file into a dict. Handles comments, quotes, multiline."""
    variables: Dict[str, str] = {}
    if not os.path.isfile(path):
        return variables

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            # Skip empty lines and comments
            if not line or line.startswith("#"):
                continue
            # Skip 'export' prefix
            if line.startswith("export "):
                line = line[7:]
            # Split on first =
            idx = line.find("=")
            if idx == -1:
                continue
            key = line[:idx].strip()
            value = line[idx + 1:].strip()
            # Remove surrounding quotes
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            variables[key] = value
    return variables


def parse_example_file(path: str) -> Dict[str, VarSpec]:
    """Parse .env.example, extracting type hints from comments."""
    specs: Dict[str, VarSpec] = {}
    if not os.path.isfile(path):
        return specs

    pending_type: Optional[str] = None
    pending_required: bool = False
    pending_comment: str = ""

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()

            # Extract type annotations from comments
            type_match = re.search(r"#\s*type:(\w+)", stripped)
            if type_match:
                candidate = type_match.group(1).lower()
                if candidate in TYPE_VALIDATORS:
                    pending_type = candidate
                    continue

            if re.search(r"#\s*required\b", stripped, re.IGNORECASE):
                pending_required = True
                continue

            if re.search(r"#\s*optional\b", stripped, re.IGNORECASE):
                pending_required = False
                continue

            # Capture general comments for context
            if stripped.startswith("#"):
                pending_comment = stripped.lstrip("# ").strip()
                continue

            # Parse variable line
            if not stripped or stripped.startswith("#"):
                continue
            if stripped.startswith("export "):
                stripped = stripped[7:]

            idx = stripped.find("=")
            if idx == -1:
                continue

            key = stripped[:idx].strip()
            value = stripped[idx + 1:].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]

            # A variable with no default but with a type hint is implicitly required
            is_required = pending_required or (pending_type is not None and not value)

            specs[key] = VarSpec(
                name=key,
                default_value=value,
                var_type=pending_type,
                required=is_required,
                comment=pending_comment,
            )

            # Reset pending state
            pending_type = None
            pending_required = False
            pending_comment = ""

    return specs


# ─── Validation ─────────────────────────────────────────────────

def validate(
    example_path: str,
    env_path: str,
    strict: bool = False,
    errors_only: bool = False,
) -> Report:
    """Run full validation and return a Report."""
    report = Report(example_file=example_path, env_file=env_path)

    example_vars = parse_example_file(example_path)
    env_vars = parse_env_file(env_path)

    if not example_vars:
        report.results.append(ValidationResult(
            name="(file)",
            status="missing",
            severity="error",
            message=f"Example file not found or empty: {example_path}",
        ))
        return report

    # Check each example variable against .env
    for name, spec in example_vars.items():
        if name not in env_vars:
            # Missing
            sev = "error" if spec.required else "warning"
            report.results.append(ValidationResult(
                name=name,
                status="missing",
                severity=sev,
                message=f"{'Required v' if spec.required else 'V'}ariable not found in {env_path}",
            ))
        elif not env_vars[name].strip():
            # Present but empty
            sev = "error" if spec.required else "warning"
            report.results.append(ValidationResult(
                name=name,
                status="empty",
                severity=sev,
                message="Defined but has no value",
                expected_type=spec.var_type,
                actual_value="",
            ))
        elif spec.var_type and spec.var_type in TYPE_VALIDATORS:
            # Type check
            validator = TYPE_VALIDATORS[spec.var_type]
            if not validator(env_vars[name]):
                sev = "warning" if not strict else "error"
                report.results.append(ValidationResult(
                    name=name,
                    status="type_mismatch",
                    severity=sev,
                    message=f"Expected {spec.var_type}, got \"{env_vars[name]}\"",
                    expected_type=spec.var_type,
                    actual_value=env_vars[name],
                ))
            else:
                report.results.append(ValidationResult(
                    name=name, status="ok", severity="info",
                ))
        else:
            report.results.append(ValidationResult(
                name=name, status="ok", severity="info",
            ))

    # Check for extra variables in .env not in .env.example
    for name in env_vars:
        if name not in example_vars:
            report.results.append(ValidationResult(
                name=name,
                status="extra",
                severity="warning" if not errors_only else "info",
                message="Not declared in .env.example",
                actual_value=env_vars[name],
            ))

    return report


# ─── Output Formatters ──────────────────────────────────────────

def format_text(report: Report, errors_only: bool = False) -> str:
    """Pretty-print the report for terminal output."""
    lines: List[str] = []

    status_icons = {
        "ok": f"{C.GREEN}✓{C.RESET}",
        "missing": f"{C.RED}✗{C.RESET}",
        "extra": f"{C.CYAN}+{C.RESET}",
        "empty": f"{C.YELLOW}○{C.RESET}",
        "type_mismatch": f"{C.YELLOW}⚠{C.RESET}",
    }

    for r in report.results:
        if errors_only and r.severity not in ("error",):
            continue
        if r.status == "ok":
            continue

        icon = status_icons.get(r.status, "?")
        name_str = f"{C.BOLD}{r.name}{C.RESET}"

        if r.status == "missing":
            sev = f"{C.RED}MISSING{C.RESET}" if r.severity == "error" else f"{C.YELLOW}MISSING{C.RESET}"
            lines.append(f"{icon} {sev}: {name_str} — {r.message}")
        elif r.status == "empty":
            sev = f"{C.RED}EMPTY{C.RESET}" if r.severity == "error" else f"{C.YELLOW}EMPTY{C.RESET}"
            lines.append(f"{icon} {sev}: {name_str} — {r.message}")
        elif r.status == "extra":
            lines.append(f"{icon} {C.CYAN}EXTRA{C.RESET}: {name_str} — {r.message}")
        elif r.status == "type_mismatch":
            lines.append(f"{icon} {C.YELLOW}TYPE MISMATCH{C.RESET}: {name_str} — {r.message}")

    # Summary
    err_count = len(report.errors)
    warn_count = len(report.warnings)

    lines.append("")
    if err_count == 0 and warn_count == 0:
        lines.append(f"{C.GREEN}{C.BOLD}Result: All checks passed ✓{C.RESET}")
    else:
        parts = []
        if err_count:
            parts.append(f"{C.RED}{err_count} error{'s' if err_count != 1 else ''}{C.RESET}")
        if warn_count:
            parts.append(f"{C.YELLOW}{warn_count} warning{'s' if warn_count != 1 else ''}{C.RESET}")
        lines.append(f"{C.BOLD}Result:{C.RESET} {', '.join(parts)}")

    return "\n".join(lines)


def format_json(report: Report) -> str:
    """JSON output for CI pipelines."""
    data = {
        "passed": report.passed,
        "example_file": report.example_file,
        "env_file": report.env_file,
        "errors": len(report.errors),
        "warnings": len(report.warnings),
        "results": [
            {
                "name": r.name,
                "status": r.status,
                "severity": r.severity,
                "message": r.message,
                "expected_type": r.expected_type,
                "actual_value": r.actual_value,
            }
            for r in report.results
            if r.status != "ok"
        ],
    }
    return json.dumps(data, indent=2)


# ─── File Discovery ─────────────────────────────────────────────

def find_example_file() -> Optional[str]:
    """Auto-discover .env.example in current directory."""
    candidates = [
        ".env.example",
        ".env.template",
        ".env.sample",
        "env.example",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def find_env_file() -> Optional[str]:
    """Auto-discover .env in current directory."""
    candidates = [".env", "env"]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


# ─── CLI Entry Point ────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="envcheck",
        description="Validate .env files against .env.example templates.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
examples:
  envcheck                          Auto-detect .env.example and .env
  envcheck -e .env.prod.example -n .env.prod
  envcheck --strict                 Treat type mismatches as errors
  envcheck --json                   Machine-readable output
  envcheck --errors-only            Show only errors, suppress warnings
""",
    )
    parser.add_argument(
        "-e", "--example",
        help="Path to .env.example file (auto-detected if omitted)",
    )
    parser.add_argument(
        "-n", "--env",
        help="Path to .env file (auto-detected if omitted)",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Treat type mismatches as errors instead of warnings",
    )
    parser.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output results as JSON (for CI pipelines)",
    )
    parser.add_argument(
        "--errors-only", action="store_true",
        help="Only show errors, suppress warnings and info",
    )
    parser.add_argument(
        "--no-color", action="store_true",
        help="Disable colored output",
    )
    parser.add_argument(
        "-v", "--version", action="version",
        version=f"envcheck {__version__}",
    )

    args = parser.parse_args()

    # Disable colors if requested or not a TTY
    if args.no_color or not sys.stdout.isatty():
        C.disable()

    # Resolve files
    example_path = args.example or find_example_file()
    env_path = args.env or find_env_file()

    if not example_path:
        print(f"{C.RED}Error:{C.RESET} No .env.example file found. Specify with -e/--example.", file=sys.stderr)
        sys.exit(2)

    if not env_path:
        print(f"{C.RED}Error:{C.RESET} No .env file found. Specify with -n/--env.", file=sys.stderr)
        sys.exit(2)

    if not os.path.isfile(example_path):
        print(f"{C.RED}Error:{C.RESET} File not found: {example_path}", file=sys.stderr)
        sys.exit(2)

    if not os.path.isfile(env_path):
        print(f"{C.RED}Error:{C.RESET} File not found: {env_path}", file=sys.stderr)
        sys.exit(2)

    # Run validation
    report = validate(example_path, env_path, strict=args.strict, errors_only=args.errors_only)

    # Output
    if args.json_output:
        print(format_json(report))
    else:
        print(format_text(report, errors_only=args.errors_only))

    # Exit code
    sys.exit(1 if report.errors else 0)


if __name__ == "__main__":
    main()
