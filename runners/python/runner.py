#!/usr/bin/env python3
"""AI MiniTask · Python Runner.

Single-file, zero third-party dependencies. Python 3.10+.

Spec: see ../../docs/runner-design.md and ../../docs/grading.md.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


RUNNER_VERSION = "1.0.0"
REPORT_SCHEMA_VERSION = "1.0.0"
IS_WINDOWS = platform.system() == "Windows"


# ---------------------------------------------------------------------------
# 1. Language dispatch
# ---------------------------------------------------------------------------

def build_cmd(language: str, solution_dir: Path, entrypoint: str) -> list[str]:
    """Map manifest.language + entrypoint → argv prefix.

    The runner appends --dxf/--drawing/--output-dir to whatever this returns.
    """
    ep_abs = str((solution_dir / entrypoint).resolve())
    lang = language.lower()

    if lang in ("python", "python3"):
        # Use the same interpreter as the runner itself on both platforms.
        # This is more deterministic than relying on PATH lookup for "python3".
        return [sys.executable, ep_abs]
    if lang == "node":
        return ["node", ep_abs]
    if lang == "java-jar":
        return ["java", "-jar", ep_abs]
    if lang == "java":
        # entrypoint = main-class FQN; classpath = solution/build
        cp = str((solution_dir / "build").resolve())
        return ["java", "-cp", cp, entrypoint]
    if lang in ("go", "cpp", "binary", "rust"):
        return [ep_abs]
    if lang == "shell":
        if IS_WINDOWS:
            return ["cmd", "/c", ep_abs]
        return ["bash", ep_abs]
    raise RuntimeError(f"unknown manifest.language: {language!r}")


# ---------------------------------------------------------------------------
# 2. PNG header parsing (no external deps)
# ---------------------------------------------------------------------------

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class PngHeaderError(Exception):
    """Raised when a file does not have a valid PNG IHDR chunk."""


def read_png_dimensions(path: Path) -> tuple[int, int]:
    """Read the first 24 bytes and decode the IHDR width/height."""
    with open(path, "rb") as f:
        header = f.read(24)
    if len(header) < 24:
        raise PngHeaderError("file too short")
    if header[:8] != PNG_MAGIC:
        raise PngHeaderError("bad PNG magic")
    if header[12:16] != b"IHDR":
        raise PngHeaderError("not IHDR chunk")
    width, height = struct.unpack(">II", header[16:24])
    return width, height


# ---------------------------------------------------------------------------
# 3. Validator engine — drives per-task validation from validator.json
# ---------------------------------------------------------------------------

class ValidatorEngine:
    """Per-task validation driven by tasks/<task-id>/validator.json.

    The validator.json is **required**. If absent / malformed, the engine
    refuses to load and the runner exits with RUNNER_INTERNAL_ERROR. There
    is no hardcoded PNG/DXF fallback after Batch C — all task-specific logic
    must be declared in validator.json.

    Schema: see docs/validator-spec.md.
    """

    __slots__ = ("config",)

    def __init__(self, config: dict[str, Any]):
        self.config = config

    @classmethod
    def load_for_task(cls, task_id: str, repo_root: Path) -> "ValidatorEngine":
        path = repo_root / "tasks" / task_id / "validator.json"
        if not path.exists():
            raise FileNotFoundError(
                f"validator.json missing for task '{task_id}' at {path}"
            )
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(cfg, dict):
            raise ValueError(f"validator.json must be a JSON object, got {type(cfg).__name__}")
        required = ("inputs", "outputFiles", "outputCount", "outputManifest")
        missing = [k for k in required if k not in cfg]
        if missing:
            raise ValueError(
                f"validator.json missing required top-level keys: {missing}"
            )
        return cls(cfg)

    # ----- Input args -----

    def build_input_args(self, case_dir: Path) -> list[str]:
        args: list[str] = []
        for f in self.config["inputs"]["files"]:
            args.append(f["flag"])
            args.append(str((case_dir / f["name"]).resolve()))
        return args

    def input_file_names(self) -> list[str]:
        """Declared input fixture file names (per validator.json inputs.files)."""
        return [f["name"] for f in self.config["inputs"]["files"]]

    def input_file_paths(self, case_dir: Path) -> list[str]:
        return [str((case_dir / n).resolve()) for n in self.input_file_names()]

    def output_dir_flag(self) -> str:
        return self.config["inputs"].get("outputDirFlag", "--output-dir")

    # ----- Count -----

    def derive_expected_count(self, expected: dict[str, Any], case_dir: Path
                              ) -> tuple[Optional[int], Optional[str]]:
        """Return (count, None) or (None, error_message)."""
        cc = self.config["outputCount"]
        v = expected.get(cc["fromExpected"])
        if v is not None:
            return int(v), None
        fb = cc.get("fallbackFromInputFile")
        if fb is None:
            return None, f"expected.{cc['fromExpected']} is null and no fallback configured"
        count_path = fb.get("countPath", [])
        if not isinstance(count_path, list):
            return None, "validator.json fallbackFromInputFile.countPath must be an array"
        for i, seg in enumerate(count_path):
            if not isinstance(seg, str):
                return None, (
                    f"validator.json fallbackFromInputFile.countPath[{i}] "
                    f"must be a string, got {type(seg).__name__}"
                )
        try:
            path = case_dir / fb["file"]
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError as e:
            return None, f"could not read {fb['file']}: {e}"
        except json.JSONDecodeError as e:
            return None, f"could not parse {fb['file']}: {e}"
        except Exception as e:
            return None, f"could not parse {fb['file']}: {e}"
        return self._count_by_json_path(
            data, count_path, fb.get("endpointType", "any")
        ), None

    @staticmethod
    def _count_by_json_path(node: Any, path: list[str], endpoint_type: str) -> int:
        nodes: list[Any] = [node]
        for step in path:
            nxt: list[Any] = []
            if step == "*":
                for n in nodes:
                    if isinstance(n, list):
                        nxt.extend(n)
            else:
                for n in nodes:
                    if isinstance(n, dict) and step in n:
                        nxt.append(n[step])
            nodes = nxt
        if endpoint_type == "object":
            return sum(1 for n in nodes if isinstance(n, dict))
        if endpoint_type == "array":
            return sum(1 for n in nodes if isinstance(n, list))
        return len(nodes)

    # ----- Output files -----

    def output_extension(self) -> str:
        return self.config["outputFiles"]["extension"]

    def expected_dimensions(self) -> tuple[int, int]:
        """Resolve expected (width, height) from validator.json fixedDimensions.
        (0, 0) signals 'skip dimension check' (e.g., parser='fixed')."""
        dim = self.config["outputFiles"].get("fixedDimensions")
        if dim:
            return (int(dim[0]), int(dim[1]))
        return (0, 0)

    def list_output_files(self, ts_dir: Path) -> list[Path]:
        ext = self.output_extension().lower()
        return sorted(f for f in ts_dir.iterdir()
                      if f.is_file() and f.suffix.lower() == ext)

    def check_output_file(self, path: Path
                          ) -> tuple[Optional[tuple[int, int]], Optional[str]]:
        """Return ((w, h), None) or (None, error_msg).

        Width/height may be (0, 0) when the dimension parser doesn't apply
        (e.g., 'fixed' / no parser). Callers should compare to
        expected_dimensions() and skip equality check when both are 0.
        """
        cfg = self.config["outputFiles"]
        # Magic check
        magic_hex = cfg.get("magicHex")
        if magic_hex:
            offset = int(cfg.get("magicOffset", 0))
            try:
                expected_bytes = bytes.fromhex(magic_hex)
            except ValueError as e:
                return None, f"validator.json magicHex invalid: {e}"
            try:
                with open(path, "rb") as f:
                    f.seek(offset)
                    got = f.read(len(expected_bytes))
            except OSError as e:
                return None, str(e)
            if got != expected_bytes:
                return None, "bad magic bytes"

        parser = cfg.get("dimensionParser", "fixed")
        if parser == "fixed":
            return (0, 0), None
        if parser == "png-ihdr":
            try:
                return read_png_dimensions(path), None
            except PngHeaderError as e:
                return None, str(e)
        return None, f"unknown dimensionParser: {parser!r}"

    # ----- Manifest schema -----

    def manifest_filename(self) -> str:
        return self.config["outputManifest"].get("filename", "output.json")

    def validate_manifest_schema(self, manifest: Any) -> list[str]:
        violations: list[str] = []
        for field in self.config["outputManifest"].get("requiredFields", []):
            self._check_path(manifest, field["path"], field["type"],
                             field.get("optional", False), violations)
        return violations

    def _check_path(self, root: Any, path: str, type_expr: str,
                    optional: bool, violations: list[str]) -> None:
        # "metadata.totalSheets" → ["metadata", "totalSheets"]
        # "sheets[].id"          → ["sheets", "*", "id"]
        # "sheets[*].bbox.x1"    → ["sheets", "*", "bbox", "x1"]
        segments: list[str] = []
        for part in path.split("."):
            cur = part
            while "[" in cur:
                idx = cur.index("[")
                head = cur[:idx]
                if head:
                    segments.append(head)
                end = cur.index("]")
                segments.append("*")
                cur = cur[end + 1:]
            if cur:
                segments.append(cur)

        def visit(node: Any, segs: list[str], crumb: str) -> None:
            if not segs:
                if node is None and "null" in type_expr.split("|"):
                    return
                if not self._matches_type(node, type_expr):
                    if not (optional and node is None):
                        violations.append(
                            f"{crumb}: expected {type_expr}, got {self._jtype(node)}")
                return
            seg, rest = segs[0], segs[1:]
            if seg == "*":
                if not isinstance(node, list):
                    if not optional:
                        violations.append(
                            f"{crumb}: expected array, got {self._jtype(node)}")
                    return
                for i, item in enumerate(node):
                    visit(item, rest, f"{crumb}[{i}]")
            else:
                if not isinstance(node, dict):
                    violations.append(
                        f"{crumb}: expected object, got {self._jtype(node)}")
                    return
                if seg not in node:
                    if not optional:
                        violations.append(f"{crumb}.{seg}: missing")
                    return
                visit(node[seg], rest, f"{crumb}.{seg}")

        visit(root, segments, "$")

    @staticmethod
    def _matches_type(v: Any, t: str) -> bool:
        for option in t.split("|"):
            option = option.strip()
            if option == "object" and isinstance(v, dict): return True
            if option == "array"  and isinstance(v, list): return True
            if option == "string" and isinstance(v, str):  return True
            if option == "boolean" and isinstance(v, bool): return True
            if option == "null"   and v is None:           return True
            if option == "integer":
                # Reject bool (Python bool is int subclass)
                if isinstance(v, bool): continue
                if isinstance(v, int):  return True
                if isinstance(v, float) and v == int(v): return True
            if option == "number":
                if isinstance(v, bool): continue
                if isinstance(v, (int, float)): return True
        return False

    @staticmethod
    def _jtype(v: Any) -> str:
        if v is None:               return "null"
        if isinstance(v, bool):     return "boolean"
        if isinstance(v, (int, float)): return "number"
        if isinstance(v, str):      return "string"
        if isinstance(v, list):     return "array"
        if isinstance(v, dict):     return "object"
        return type(v).__name__

    # ----- Counters assertions -----

    def validate_counters(self, manifest: dict[str, Any], expected_count: int
                          ) -> tuple[bool, Optional[str], dict[str, Any]]:
        """Return (ok, message_or_None, details_dict).

        details_dict keys (kept stable for backward compat with v1 report.json):
            actualSucceeded, actualFailed, expectedSucceeded
        """
        md = manifest.get("metadata") if isinstance(manifest, dict) else None
        actual_succeeded = md.get("succeeded") if isinstance(md, dict) else None
        actual_failed = md.get("failed") if isinstance(md, dict) else None

        rules = self.config["outputManifest"].get("countersMatch", [])
        for rule in rules:
            actual = self._navigate(manifest, rule["path"])
            expected_v = rule["equals"]
            if expected_v == "{expectedCount}":
                expected_v = expected_count
            if actual != expected_v:
                return False, (
                    f"output.json {rule['path']}={self._fmt_value(actual)}, "
                    f"expected {self._fmt_value(expected_v)}"
                ), {
                    "actualSucceeded": actual_succeeded,
                    "actualFailed": actual_failed,
                    "expectedSucceeded": expected_count,
                }
        return True, None, {
            "actualSucceeded": actual_succeeded,
            "actualFailed": actual_failed,
            "expectedSucceeded": expected_count,
        }

    @staticmethod
    def _fmt_value(v: Any) -> str:
        """Stable cross-runner string format for JSON values in error messages.
        Whole-number floats render as integer (so 8.0 → "8"); preserves
        equivalence with Go/Java/C++/Rust runners which see all JSON numbers as float64."""
        if v is None: return "null"
        if isinstance(v, bool): return "true" if v else "false"
        if isinstance(v, int): return str(v)
        if isinstance(v, float):
            import math
            if math.isfinite(v) and v == int(v) and abs(v) < 1e17:
                return str(int(v))
            return repr(v)
        if isinstance(v, str): return v
        return str(v)

    @staticmethod
    def _navigate(root: Any, path: str) -> Any:
        node = root
        for part in path.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return None
        return node

    # ----- Error code mapping -----

    def error_code(self, kind: str) -> str:
        """kind ∈ {'format','dimensions','count','missing','parseError','schema','counters'}"""
        defaults = {
            "format":     "PNG_FILE_UNREADABLE",
            "dimensions": "PNG_DIMENSION_MISMATCH",
            "count":      "PNG_COUNT_MISMATCH",
            "missing":    "OUTPUT_JSON_MISSING",
            "parseError": "OUTPUT_JSON_PARSE_ERROR",
            "schema":     "OUTPUT_JSON_SCHEMA_VIOLATION",
            "counters":   "MANIFEST_COUNTERS_MISMATCH",
        }
        of = self.config.get("outputFiles", {})
        oc = self.config.get("outputCount", {})
        om = self.config.get("outputManifest", {})
        mapping = {
            "format":     of.get("errorOnFormat",         defaults["format"]),
            "dimensions": of.get("errorOnDimensions",     defaults["dimensions"]),
            "count":      oc.get("errorOnMismatch",       defaults["count"]),
            "missing":    om.get("errorOnMissing",        defaults["missing"]),
            "parseError": om.get("errorOnParseError",     defaults["parseError"]),
            "schema":     om.get("errorOnSchemaViolation", defaults["schema"]),
            "counters":   om.get("errorOnCounters",       defaults["counters"]),
        }
        return mapping[kind]


# ---------------------------------------------------------------------------
# 5. Grading
# ---------------------------------------------------------------------------

GRADE_RANK = {"S": 0, "A": 1, "B": 2, "C": 3, "D": 4, "FAIL": 5}
RANK_GRADE = {v: k for k, v in GRADE_RANK.items()}
BASE_SCORE = {"S": 100, "A": 90, "B": 80, "C": 70, "D": 60}
FAIL_MESSAGE_CN = "本次考题不通过，请继续加强练习！加油！"


def grade_from_elapsed(seconds: float, thresholds: dict[str, float]) -> str:
    for letter in ("S", "A", "B", "C", "D"):
        if seconds < thresholds[letter]:
            return letter
    return "FAIL"


# ---------------------------------------------------------------------------
# 6. Subprocess execution with hard timeout
# ---------------------------------------------------------------------------

@dataclass
class SubprocessResult:
    cmd: list[str]
    cwd: str
    exit_code: int
    timed_out: bool
    stdout_tail: str
    stderr_tail: str
    elapsed_seconds: float
    spawn_failed: bool = False
    spawn_error: str = ""


def _tail_bytes(buf: bytearray, n: int = 4096) -> str:
    if len(buf) > n:
        buf = buf[-n:]
    return buf.decode("utf-8", errors="replace")


def run_subprocess(cmd: list[str], cwd: Path, env: dict[str, str],
                   timeout_sec: float) -> SubprocessResult:
    stdout_buf = bytearray()
    stderr_buf = bytearray()

    popen_kwargs: dict[str, Any] = dict(
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if IS_WINDOWS:
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True  # new process group

    t0 = time.monotonic()
    try:
        proc = subprocess.Popen(cmd, **popen_kwargs)
    except OSError as e:
        return SubprocessResult(
            cmd=cmd, cwd=str(cwd), exit_code=-1, timed_out=False,
            stdout_tail="", stderr_tail=f"spawn failed: {e!r}",
            elapsed_seconds=0.0,
            spawn_failed=True, spawn_error=f"{e!r}",
        )

    def _drain(pipe, sink: bytearray) -> None:
        try:
            for chunk in iter(lambda: pipe.read(65536), b""):
                if not chunk:
                    break
                sink.extend(chunk)
        except Exception:
            pass

    t_out = threading.Thread(target=_drain, args=(proc.stdout, stdout_buf), daemon=True)
    t_err = threading.Thread(target=_drain, args=(proc.stderr, stderr_buf), daemon=True)
    t_out.start()
    t_err.start()

    timed_out = False
    try:
        exit_code = proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            if IS_WINDOWS:
                proc.send_signal(signal.CTRL_BREAK_EVENT)
                proc.wait(timeout=2)
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                proc.wait(timeout=2)
        except Exception:
            pass
        try:
            proc.kill()
        except Exception:
            pass
        try:
            exit_code = proc.wait(timeout=2)
        except Exception:
            exit_code = -1

    elapsed = time.monotonic() - t0
    # Wait briefly for the drainer threads — caps any stuck pipes at 2s
    t_out.join(timeout=2.0)
    t_err.join(timeout=2.0)
    try:
        proc.stdout and proc.stdout.close()
        proc.stderr and proc.stderr.close()
    except Exception:
        pass

    return SubprocessResult(
        cmd=cmd, cwd=str(cwd), exit_code=exit_code, timed_out=timed_out,
        stdout_tail=_tail_bytes(stdout_buf),
        stderr_tail=_tail_bytes(stderr_buf),
        elapsed_seconds=round(elapsed, 4),
    )


# ---------------------------------------------------------------------------
# 7. Single-case evaluation
# ---------------------------------------------------------------------------

ERROR_CATEGORIES = {
    "SUBPROCESS_TIMEOUT",
    "SUBPROCESS_NONZERO_EXIT",
    "SUBPROCESS_SPAWN_FAILED",
    "OUTPUT_DIR_MISSING",
    "OUTPUT_DIR_TOO_MANY_SUBDIRS",
    "OUTPUT_JSON_MISSING",
    "OUTPUT_JSON_PARSE_ERROR",
    "OUTPUT_JSON_SCHEMA_VIOLATION",
    "PNG_COUNT_MISMATCH",
    "PNG_FILE_UNREADABLE",
    "PNG_DIMENSION_MISMATCH",
    "MANIFEST_COUNTERS_MISMATCH",
    "RUNNER_INTERNAL_ERROR",
}


@dataclass
class CaseResult:
    case_name: str
    case_dir: str
    input_files: list[str]
    expected: dict[str, Any]
    subprocess: dict[str, Any]
    output_layout: dict[str, Any] = field(default_factory=dict)
    checks: dict[str, Any] = field(default_factory=dict)
    pass_: bool = False
    grade: str = "FAIL"
    elapsed_seconds: float = 0.0
    error: Optional[dict[str, Any]] = None

    def to_json(self) -> dict[str, Any]:
        return {
            "caseName": self.case_name,
            "caseDir": self.case_dir,
            "inputFiles": self.input_files,
            "expected": self.expected,
            "subprocess": self.subprocess,
            "outputLayout": self.output_layout,
            "checks": self.checks,
            "pass": self.pass_,
            "grade": self.grade,
            "elapsedSeconds": round(self.elapsed_seconds, 1),
            "error": self.error,
        }


def evaluate_case(solution_dir: Path, manifest: dict[str, Any], case_dir: Path,
                  work_root: Path, engine: ValidatorEngine,
                  verbose: bool = False) -> CaseResult:
    case_name = case_dir.name
    expected_path = case_dir / "expected.json"

    base_result_kwargs = dict(
        case_name=case_name,
        case_dir=str(case_dir.resolve()),
        input_files=engine.input_file_paths(case_dir),
        expected={},
        subprocess={"cmd": [], "cwd": str(solution_dir.resolve()),
                    "exitCode": -1, "timedOut": False,
                    "stdoutTail": "", "stderrTail": "",
                    "elapsedSeconds": 0.0},
    )

    # Required fixtures are validator-driven: every declared input file + expected.json.
    required_names = engine.input_file_names() + ["expected.json"]
    missing = [n for n in required_names if not (case_dir / n).exists()]
    if missing:
        return CaseResult(
            **base_result_kwargs,
            error={
                "category": "RUNNER_INTERNAL_ERROR",
                "message": f"missing fixture(s) under {case_dir}: {', '.join(missing)}",
                "context": {"caseDir": str(case_dir)},
            },
        )

    expected = json.loads(expected_path.read_text(encoding="utf-8-sig"))
    base_result_kwargs["expected"] = expected
    thresholds = expected.get("gradeThresholds")
    if not isinstance(thresholds, dict):
        return CaseResult(
            **base_result_kwargs,
            error={
                "category": "RUNNER_INTERNAL_ERROR",
                "message": "expected.json missing 'gradeThresholds' object",
                "context": {"expectedPath": str(expected_path)},
            },
        )
    missing = [k for k in ("S", "A", "B", "C", "D")
               if not isinstance(thresholds.get(k), (int, float))]
    if missing:
        return CaseResult(
            **base_result_kwargs,
            error={
                "category": "RUNNER_INTERNAL_ERROR",
                "message": f"expected.json gradeThresholds missing keys: {missing}",
                "context": {"missing": missing, "expectedPath": str(expected_path)},
            },
        )
    hard_timeout = float(expected.get("hardTimeoutSec", 600))
    expected_w, expected_h = engine.expected_dimensions()
    expected_count, count_err = engine.derive_expected_count(expected, case_dir)
    if count_err is not None:
        return CaseResult(
            **base_result_kwargs,
            error={
                "category": "RUNNER_INTERNAL_ERROR",
                "message": f"could not derive expected output count: {count_err}",
                "context": {"caseDir": str(case_dir), "error": count_err},
            },
        )

    # 1. Build command
    entrypoint = manifest.get("entrypointWin" if IS_WINDOWS else "entrypoint",
                              manifest["entrypoint"])
    cmd = build_cmd(manifest["language"], solution_dir, entrypoint)
    case_out = work_root / uuid.uuid4().hex
    case_out.mkdir(parents=True, exist_ok=True)
    cmd += engine.build_input_args(case_dir)
    cmd += [engine.output_dir_flag(), str(case_out.resolve())]
    cmd += list(manifest.get("args", []))

    # 2. Env
    env = os.environ.copy()
    for k, v in manifest.get("env", {}).items():
        env[str(k)] = str(v)
    env["DXF2PNG_CACHE_DIR"] = str(case_out.resolve())

    # 3. Run
    if verbose:
        print(f"[runner] case={case_name} cmd={' '.join(cmd)}", file=sys.stderr)
    sub = run_subprocess(cmd, solution_dir, env, hard_timeout)
    sub_json = {
        "cmd": sub.cmd,
        "cwd": sub.cwd,
        "exitCode": sub.exit_code,
        "timedOut": sub.timed_out,
        "stdoutTail": sub.stdout_tail,
        "stderrTail": sub.stderr_tail,
        "elapsedSeconds": round(sub.elapsed_seconds, 1),
    }
    base_result_kwargs["subprocess"] = sub_json

    elapsed = sub.elapsed_seconds

    def fail(category: str, message: str, **context) -> CaseResult:
        return CaseResult(
            **base_result_kwargs,
            checks={},
            pass_=False, grade="FAIL", elapsed_seconds=elapsed,
            error={"category": category, "message": message, "context": context},
        )

    if sub.spawn_failed:
        return fail("SUBPROCESS_SPAWN_FAILED",
                    f"failed to spawn subprocess: {sub.spawn_error}",
                    spawnError=sub.spawn_error, cmd=sub.cmd)
    if sub.timed_out:
        return fail("SUBPROCESS_TIMEOUT",
                    f"exceeded {hard_timeout:.0f}s hard timeout", hardTimeoutSec=hard_timeout)
    if sub.exit_code != 0:
        return fail("SUBPROCESS_NONZERO_EXIT",
                    f"exit code {sub.exit_code}", exitCode=sub.exit_code)

    # 4. Locate timestamp subdir
    subdirs = [d for d in case_out.iterdir() if d.is_dir()]
    output_layout = {
        "outputDir": str(case_out.resolve()),
        "subdirCount": len(subdirs),
        "timestampSubdir": subdirs[0].name if len(subdirs) == 1 else None,
    }
    base_result_kwargs["output_layout"] = output_layout
    if len(subdirs) == 0:
        return fail("OUTPUT_DIR_MISSING",
                    "no subdir was created under --output-dir; expected exactly 1",
                    subdirCount=0)
    if len(subdirs) != 1:
        return fail("OUTPUT_DIR_TOO_MANY_SUBDIRS",
                    f"expected exactly 1 subdir under --output-dir, found {len(subdirs)}",
                    subdirCount=len(subdirs))
    ts_dir = subdirs[0]

    # 5. output.json — name driven by engine
    out_json_path = ts_dir / engine.manifest_filename()
    if not out_json_path.exists():
        return fail(engine.error_code("missing"),
                    f"{out_json_path.name} not found inside {ts_dir.name}",
                    timestampSubdir=ts_dir.name)
    try:
        out_manifest = json.loads(out_json_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        return fail(engine.error_code("parseError"),
                    f"malformed JSON: {e}", parseError=str(e))

    schema_errs = engine.validate_manifest_schema(out_manifest)
    if schema_errs:
        return fail(engine.error_code("schema"),
                    f"{len(schema_errs)} field violation(s)",
                    violations=schema_errs[:10])

    # 6. Output file count
    out_files = engine.list_output_files(ts_dir)
    if len(out_files) != expected_count:
        return fail(engine.error_code("count"),
                    f"output file count {len(out_files)} != expected {expected_count}",
                    actual=len(out_files), expected=expected_count)

    # 7. Per-file format + dimensions
    png_details: list[dict[str, Any]] = []
    skip_dim_check = (expected_w == 0 and expected_h == 0)
    for p in out_files:
        dim, err = engine.check_output_file(p)
        if err is not None:
            return fail(engine.error_code("format"),
                        f"{p.name}: {err}", file=p.name, error=err)
        w, h = dim if dim is not None else (0, 0)
        ok = True if skip_dim_check else (w == expected_w and h == expected_h)
        png_details.append({"file": p.name, "width": w, "height": h, "ok": ok})
        if not ok:
            return fail(engine.error_code("dimensions"),
                        f"{p.name} is {w}x{h}, expected {expected_w}x{expected_h}",
                        file=p.name, actual=[w, h])

    # 8. Manifest counters
    counters_ok, counters_msg, counters_details = \
        engine.validate_counters(out_manifest, expected_count)
    md_succeeded = counters_details["actualSucceeded"]
    md_failed = counters_details["actualFailed"]
    if not counters_ok:
        return fail(engine.error_code("counters"),
                    counters_msg or "manifest counters mismatch",
                    succeeded=md_succeeded, failed=md_failed,
                    expectedSucceeded=expected_count)

    # 9. Grade
    grade = grade_from_elapsed(elapsed, thresholds)
    checks = {
        "exitCodeZero":      {"ok": True, "actual": 0, "expected": 0},
        "hasTimestampDir":   {"ok": True, "actual": 1, "expected": 1},
        "hasOutputJson":     {"ok": True},
        "outputJsonValid":   {"ok": True},
        "pngCount":          {"ok": True, "actual": len(out_files), "expected": expected_count},
        "pngDimensions":     {"ok": True, "expectedWidth": expected_w,
                              "expectedHeight": expected_h, "details": png_details},
        "manifestSucceeded": {"ok": True, "actual": md_succeeded, "expected": expected_count},
        "manifestFailed":    {"ok": True, "actual": md_failed,    "expected": 0},
    }
    return CaseResult(
        **base_result_kwargs,
        checks=checks,
        pass_=True, grade=grade, elapsed_seconds=elapsed,
        error=None,
    )


# ---------------------------------------------------------------------------
# 8. Aggregate
# ---------------------------------------------------------------------------

def aggregate(cases: list[CaseResult], manifest: dict[str, Any]) -> dict[str, Any]:
    per_case = [c.grade for c in cases]
    if any(not c.pass_ for c in cases):
        final_grade = "FAIL"
        first_fail = next(c for c in cases if not c.pass_)
        reason = (f"{first_fail.case_name} failed: "
                  f"{first_fail.error['category'] if first_fail.error else 'unknown'}")
    else:
        worst_rank = max(GRADE_RANK[g] for g in per_case)
        final_grade = RANK_GRADE[worst_rank]
        reason = "worst grade across all cases"

    unfamiliar = bool(manifest.get("unfamiliarLanguage", False))
    if final_grade == "FAIL":
        base_score = None
        bonus = 0
        final_score = None
        fail_msg = FAIL_MESSAGE_CN
    else:
        base_score = BASE_SCORE[final_grade]
        bonus = 20 if unfamiliar else 0
        final_score = base_score + bonus
        fail_msg = None

    return {
        "totalCases": len(cases),
        "passedCases": sum(1 for c in cases if c.pass_),
        "failedCases": sum(1 for c in cases if not c.pass_),
        "perCaseGrades": per_case,
        "finalGrade": final_grade,
        "finalGradeReason": reason,
        "baseScore": base_score,
        "unfamiliarLanguage": unfamiliar,
        "unfamiliarLanguageBonus": bonus,
        "finalScore": final_score,
        "failMessage": fail_msg,
    }


# ---------------------------------------------------------------------------
# 9. Cache cleanup between cases
# ---------------------------------------------------------------------------

CACHE_PATTERNS = ["*.dxf2png-cache-v2", "*.cache"]
CACHE_DIRS = ["__pycache__"]


def clean_caches(cases_root: Path) -> list[str]:
    removed: list[str] = []
    for pat in CACHE_PATTERNS:
        for p in cases_root.rglob(pat):
            try:
                p.unlink()
                removed.append(str(p))
            except OSError:
                pass
    for d in CACHE_DIRS:
        for p in cases_root.rglob(d):
            if p.is_dir():
                try:
                    shutil.rmtree(p, ignore_errors=True)
                    removed.append(str(p))
                except OSError:
                    pass
    return removed


# ---------------------------------------------------------------------------
# 10. setup.sh / setup.cmd
# ---------------------------------------------------------------------------

def run_setup(solution_dir: Path, manifest: dict[str, Any]) -> tuple[float, Optional[str]]:
    """Run the optional setup script. Returns (elapsed_seconds, error_or_None)."""
    setup_key = "setupWin" if IS_WINDOWS else "setup"
    setup_rel = manifest.get(setup_key) or manifest.get("setup")
    if not setup_rel:
        return 0.0, None
    setup_path = (solution_dir / setup_rel).resolve()
    if not setup_path.exists():
        return 0.0, f"setup script declared but not found: {setup_path}"

    if IS_WINDOWS and setup_path.suffix.lower() in (".cmd", ".bat"):
        cmd = ["cmd", "/c", str(setup_path)]
    elif IS_WINDOWS and setup_path.suffix.lower() == ".ps1":
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(setup_path)]
    else:
        cmd = ["bash", str(setup_path)]

    setup_timeout = float(manifest.get("setupTimeoutSec", 600))

    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=str(solution_dir),
                              capture_output=True, timeout=setup_timeout)
    except subprocess.TimeoutExpired:
        return time.monotonic() - t0, f"setup timed out (>{setup_timeout:.0f}s)"
    elapsed = time.monotonic() - t0
    if proc.returncode != 0:
        return elapsed, (f"setup exited {proc.returncode}; "
                         f"stderr tail: {proc.stderr[-500:].decode('utf-8', 'replace')}")
    return elapsed, None


# ---------------------------------------------------------------------------
# 11. CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="AI MiniTask · Python runner. Evaluates a candidate solution.",
    )
    p.add_argument("--solution", required=True, type=Path,
                   help="Candidate solution directory (must contain manifest.json).")
    p.add_argument("--cases", type=Path, default=None,
                   help="Cases root directory (default: <task>/inputs).")
    p.add_argument("--task", default="001-dxf-region-export",
                   help="Task ID (default: 001-dxf-region-export).")
    p.add_argument("--case", action="append", default=[],
                   help="Restrict to a specific case name (repeatable).")
    p.add_argument("--report", type=Path, default=Path("report.json"),
                   help="Output report path (default: ./report.json).")
    p.add_argument("--work-dir", type=Path, default=None,
                   help="Root for isolated --output-dir per case (default: tmp).")
    p.add_argument("--keep-output", action="store_true",
                   help="Don't delete the candidate's PNG/output.json after evaluation.")
    p.add_argument("--verbose", action="store_true",
                   help="Print spawn cmds and subprocess tails to stderr.")
    return p.parse_args()


def resolve_cases_root(args: argparse.Namespace) -> Path:
    if args.cases is not None:
        return args.cases.resolve()
    # default: walk up to find tasks/<task>/inputs starting from solution-dir parent
    here = Path(__file__).resolve().parent
    repo_root_candidates = [here.parent.parent, args.solution.resolve().parent.parent]
    for root in repo_root_candidates:
        cand = root / "tasks" / args.task / "inputs"
        if cand.exists():
            return cand
    raise SystemExit(
        f"could not locate cases root; pass --cases <dir> "
        f"(searched: {[str(c) for c in repo_root_candidates]})"
    )


def main() -> int:
    args = parse_args()
    solution_dir = args.solution.resolve()
    if not (solution_dir / "manifest.json").exists():
        print(f"error: {solution_dir}/manifest.json not found", file=sys.stderr)
        return 2

    manifest = json.loads((solution_dir / "manifest.json").read_text(encoding="utf-8-sig"))
    cases_root = resolve_cases_root(args)

    # Load per-task validator engine. validator.json is required after Batch C.
    # cases_root = <repo>/tasks/<id>/inputs → repo = .parent.parent.parent
    try:
        engine = ValidatorEngine.load_for_task(args.task, cases_root.parent.parent.parent)
    except Exception as e:
        print(f"error: failed to load validator.json for task {args.task}: {e}",
              file=sys.stderr)
        return 2
    case_dirs = sorted(d for d in cases_root.iterdir() if d.is_dir())
    if args.case:
        case_dirs = [d for d in case_dirs if d.name in args.case]
    if not case_dirs:
        print(f"error: no cases found under {cases_root}", file=sys.stderr)
        return 2

    work_root = (args.work_dir.resolve()
                 if args.work_dir else Path(tempfile.mkdtemp(prefix="ai-minitask-py-")))
    work_root.mkdir(parents=True, exist_ok=True)

    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    started_mono = time.monotonic()

    # setup
    setup_elapsed, setup_err = run_setup(solution_dir, manifest)
    if setup_err:
        print(f"warning: setup script failed: {setup_err}", file=sys.stderr)

    case_results: list[CaseResult] = []
    for case_dir in case_dirs:
        clean_caches(cases_root)
        if args.verbose:
            print(f"[runner] evaluating case={case_dir.name}", file=sys.stderr)
        result = evaluate_case(solution_dir, manifest, case_dir, work_root,
                               engine, args.verbose)
        case_results.append(result)
        if args.verbose:
            print(f"[runner]   pass={result.pass_} grade={result.grade} "
                  f"elapsed={result.elapsed_seconds:.1f}s", file=sys.stderr)

    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    total_elapsed = time.monotonic() - started_mono

    summary = aggregate(case_results, manifest)

    report = {
        "schemaVersion": REPORT_SCHEMA_VERSION,
        "task": args.task,
        "runner": {
            "language": "python",
            "version": RUNNER_VERSION,
            "implementation": str(Path(__file__).resolve()),
        },
        "solution": {
            "path": str(solution_dir),
            "language": manifest.get("language"),
            "entrypoint": manifest.get("entrypoint"),
            "entrypointWin": manifest.get("entrypointWin"),
            "manifestRaw": manifest,
        },
        "startedAt": started_at,
        "finishedAt": finished_at,
        "totalElapsedSeconds": round(total_elapsed, 1),
        "setupElapsedSeconds": round(setup_elapsed, 1),
        "cases": [c.to_json() for c in case_results],
        "summary": summary,
    }

    args.report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Console summary (always)
    print()
    print(f"AI MiniTask · Python Runner v{RUNNER_VERSION}")
    print(f"Task        : {args.task}")
    print(f"Solution    : {solution_dir}")
    print(f"Cases       : {[d.name for d in case_dirs]}")
    print(f"Final grade : {summary['finalGrade']} "
          f"({summary['finalGradeReason']})")
    if summary["finalScore"] is None:
        print(f"Result      : {summary['failMessage']}")
    else:
        bonus_note = (f" (+{summary['unfamiliarLanguageBonus']} unfamiliar-language bonus)"
                      if summary["unfamiliarLanguageBonus"] else "")
        print(f"Final score : {summary['finalScore']}{bonus_note}")
    print(f"Report      : {args.report.resolve()}")
    print()

    # Cleanup work_root unless --keep-output
    if not args.keep_output and args.work_dir is None:
        shutil.rmtree(work_root, ignore_errors=True)

    return 0 if summary["finalGrade"] != "FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
