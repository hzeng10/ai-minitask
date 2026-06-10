// AI MiniTask · Rust Runner
//
// Single-binary, zero third-party dependencies (std-only).
// Equivalent in behavior to runners/python/runner.py.
// Spec: see ../../docs/runner-design.md and ../../docs/grading.md.

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const RUNNER_VERSION: &str = "1.0.0";
const REPORT_SCHEMA_VERSION: &str = "1.0.0";
const FAIL_MESSAGE_CN: &str = "本次考题不通过，请继续加强练习！加油！";

// ===========================================================================
// 1. Minimal JSON model + parser + writer
// ===========================================================================

#[derive(Debug, Clone)]
enum Json {
    Null,
    Bool(bool),
    Number(f64),
    String(String),
    Array(Vec<Json>),
    Object(Vec<(String, Json)>),
}

impl Json {
    fn as_object(&self) -> Option<&Vec<(String, Json)>> {
        if let Json::Object(o) = self { Some(o) } else { None }
    }
    fn as_array(&self) -> Option<&Vec<Json>> {
        if let Json::Array(a) = self { Some(a) } else { None }
    }
    fn as_string(&self) -> Option<&str> {
        if let Json::String(s) = self { Some(s) } else { None }
    }
    fn as_number(&self) -> Option<f64> {
        if let Json::Number(n) = self { Some(*n) } else { None }
    }
    fn as_bool(&self) -> Option<bool> {
        if let Json::Bool(b) = self { Some(*b) } else { None }
    }
    fn get<'a>(&'a self, key: &str) -> Option<&'a Json> {
        self.as_object()?.iter().find(|(k, _)| k == key).map(|(_, v)| v)
    }
}

#[derive(Debug)]
struct JsonError(String);
impl std::fmt::Display for JsonError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.0)
    }
}
impl std::error::Error for JsonError {}

struct JsonParser<'a> {
    s: &'a [u8],
    i: usize,
}

impl<'a> JsonParser<'a> {
    fn peek(&self) -> Option<u8> { self.s.get(self.i).copied() }
    fn skip_ws(&mut self) {
        while let Some(c) = self.peek() {
            if matches!(c, b' ' | b'\t' | b'\n' | b'\r') { self.i += 1; } else { break; }
        }
    }
    fn parse_value(&mut self) -> Result<Json, JsonError> {
        self.skip_ws();
        match self.peek() {
            Some(b'{') => self.parse_object(),
            Some(b'[') => self.parse_array(),
            Some(b'"') => Ok(Json::String(self.parse_string()?)),
            Some(b't') | Some(b'f') => self.parse_bool(),
            Some(b'n') => self.parse_null(),
            Some(c) if c == b'-' || c.is_ascii_digit() => self.parse_number(),
            Some(c) => Err(JsonError(format!("unexpected char {:?} at byte {}", c as char, self.i))),
            None => Err(JsonError("unexpected end of input".into())),
        }
    }
    fn parse_object(&mut self) -> Result<Json, JsonError> {
        self.i += 1;
        let mut out: Vec<(String, Json)> = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b'}') { self.i += 1; return Ok(Json::Object(out)); }
        loop {
            self.skip_ws();
            let k = self.parse_string()?;
            self.skip_ws();
            if self.peek() != Some(b':') {
                return Err(JsonError(format!("expected ':' at byte {}", self.i)));
            }
            self.i += 1;
            let v = self.parse_value()?;
            out.push((k, v));
            self.skip_ws();
            match self.peek() {
                Some(b',') => { self.i += 1; }
                Some(b'}') => { self.i += 1; return Ok(Json::Object(out)); }
                _ => return Err(JsonError(format!("expected ',' or '}}' at byte {}", self.i))),
            }
        }
    }
    fn parse_array(&mut self) -> Result<Json, JsonError> {
        self.i += 1;
        let mut out: Vec<Json> = Vec::new();
        self.skip_ws();
        if self.peek() == Some(b']') { self.i += 1; return Ok(Json::Array(out)); }
        loop {
            let v = self.parse_value()?;
            out.push(v);
            self.skip_ws();
            match self.peek() {
                Some(b',') => { self.i += 1; }
                Some(b']') => { self.i += 1; return Ok(Json::Array(out)); }
                _ => return Err(JsonError(format!("expected ',' or ']' at byte {}", self.i))),
            }
        }
    }
    fn parse_string(&mut self) -> Result<String, JsonError> {
        if self.peek() != Some(b'"') {
            return Err(JsonError(format!("expected '\"' at byte {}", self.i)));
        }
        self.i += 1;
        let mut bytes: Vec<u8> = Vec::new();
        while self.i < self.s.len() {
            let c = self.s[self.i];
            self.i += 1;
            if c == b'"' {
                return String::from_utf8(bytes)
                    .map_err(|e| JsonError(format!("bad utf-8 in string: {}", e)));
            }
            if c == b'\\' {
                let esc = self.peek().ok_or_else(|| JsonError("escape at EOF".into()))?;
                self.i += 1;
                match esc {
                    b'"'  => bytes.push(b'"'),
                    b'\\' => bytes.push(b'\\'),
                    b'/'  => bytes.push(b'/'),
                    b'n'  => bytes.push(b'\n'),
                    b'r'  => bytes.push(b'\r'),
                    b't'  => bytes.push(b'\t'),
                    b'b'  => bytes.push(0x08),
                    b'f'  => bytes.push(0x0c),
                    b'u'  => {
                        let mut code: u32 = 0;
                        for _ in 0..4 {
                            let h = self.peek().ok_or_else(|| JsonError("short \\u".into()))?;
                            self.i += 1;
                            let d = match h {
                                b'0'..=b'9' => (h - b'0') as u32,
                                b'a'..=b'f' => (h - b'a' + 10) as u32,
                                b'A'..=b'F' => (h - b'A' + 10) as u32,
                                _ => return Err(JsonError("bad \\u hex".into())),
                            };
                            code = (code << 4) | d;
                        }
                        if let Some(ch) = char::from_u32(code) {
                            let mut buf = [0u8; 4];
                            bytes.extend_from_slice(ch.encode_utf8(&mut buf).as_bytes());
                        }
                    }
                    _ => return Err(JsonError(format!("bad escape \\{}", esc as char))),
                }
            } else {
                bytes.push(c);
            }
        }
        Err(JsonError("unterminated string".into()))
    }
    fn parse_bool(&mut self) -> Result<Json, JsonError> {
        if self.s[self.i..].starts_with(b"true") { self.i += 4; Ok(Json::Bool(true)) }
        else if self.s[self.i..].starts_with(b"false") { self.i += 5; Ok(Json::Bool(false)) }
        else { Err(JsonError(format!("bad bool at byte {}", self.i))) }
    }
    fn parse_null(&mut self) -> Result<Json, JsonError> {
        if self.s[self.i..].starts_with(b"null") { self.i += 4; Ok(Json::Null) }
        else { Err(JsonError(format!("bad null at byte {}", self.i))) }
    }
    fn parse_number(&mut self) -> Result<Json, JsonError> {
        let start = self.i;
        if self.peek() == Some(b'-') { self.i += 1; }
        while let Some(c) = self.peek() {
            if c.is_ascii_digit() || c == b'.' || c == b'e' || c == b'E'
                || c == b'+' || c == b'-' { self.i += 1; }
            else { break; }
        }
        let slice = std::str::from_utf8(&self.s[start..self.i])
            .map_err(|e| JsonError(format!("bad utf8 in number: {}", e)))?;
        slice.parse::<f64>().map(Json::Number)
            .map_err(|e| JsonError(format!("bad number {:?}: {}", slice, e)))
    }
}

fn parse_json(s: &str) -> Result<Json, JsonError> {
    // Strip optional UTF-8 BOM. Windows IDEs often save files with a BOM by
    // default; rejecting them would needlessly break candidate's manifest.json.
    let s = s.strip_prefix('\u{FEFF}').unwrap_or(s);
    let mut p = JsonParser { s: s.as_bytes(), i: 0 };
    let v = p.parse_value()?;
    p.skip_ws();
    if p.i < p.s.len() {
        return Err(JsonError(format!("trailing data at byte {}", p.i)));
    }
    Ok(v)
}

// JSON writer (pretty, 2-space indent)
fn write_json(j: &Json, indent: usize, out: &mut String) {
    match j {
        Json::Null => out.push_str("null"),
        Json::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Json::Number(n) => {
            if n.is_finite() && n.fract() == 0.0 && n.abs() < 1e17 {
                out.push_str(&format!("{}", *n as i64));
            } else {
                out.push_str(&format!("{}", n));
            }
        }
        Json::String(s) => write_json_string(s, out),
        Json::Array(arr) => {
            if arr.is_empty() { out.push_str("[]"); return; }
            out.push('[');
            for (k, v) in arr.iter().enumerate() {
                if k > 0 { out.push(','); }
                out.push('\n');
                for _ in 0..(indent + 1) * 2 { out.push(' '); }
                write_json(v, indent + 1, out);
            }
            out.push('\n');
            for _ in 0..indent * 2 { out.push(' '); }
            out.push(']');
        }
        Json::Object(items) => {
            if items.is_empty() { out.push_str("{}"); return; }
            out.push('{');
            for (k, (key, val)) in items.iter().enumerate() {
                if k > 0 { out.push(','); }
                out.push('\n');
                for _ in 0..(indent + 1) * 2 { out.push(' '); }
                write_json_string(key, out);
                out.push_str(": ");
                write_json(val, indent + 1, out);
            }
            out.push('\n');
            for _ in 0..indent * 2 { out.push(' '); }
            out.push('}');
        }
    }
}

fn write_json_string(s: &str, out: &mut String) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"'  => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{0008}' => out.push_str("\\b"),
            '\u{000c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
}

fn json_to_pretty_string(j: &Json) -> String {
    let mut s = String::new();
    write_json(j, 0, &mut s);
    s.push('\n');
    s
}

// Builders for JSON values
fn jstr(s: &str) -> Json { Json::String(s.to_string()) }
fn jnum_i(n: i64) -> Json { Json::Number(n as f64) }
fn jnum_f(n: f64) -> Json { Json::Number(n) }
fn jbool(b: bool) -> Json { Json::Bool(b) }
fn jarr<I: IntoIterator<Item = Json>>(iter: I) -> Json {
    Json::Array(iter.into_iter().collect())
}
fn jobj<I, K>(iter: I) -> Json
where I: IntoIterator<Item = (K, Json)>, K: Into<String> {
    Json::Object(iter.into_iter().map(|(k, v)| (k.into(), v)).collect())
}

// ===========================================================================
// 2. PNG header parsing
// ===========================================================================

const PNG_MAGIC: [u8; 8] = [0x89, b'P', b'N', b'G', 0x0d, 0x0a, 0x1a, 0x0a];

fn read_png_dimensions(path: &Path) -> Result<(u32, u32), String> {
    let mut f = fs::File::open(path).map_err(|e| format!("open: {}", e))?;
    let mut buf = [0u8; 24];
    f.read_exact(&mut buf).map_err(|e| format!("short read: {}", e))?;
    if buf[..8] != PNG_MAGIC { return Err("bad PNG magic".into()); }
    if &buf[12..16] != b"IHDR" { return Err("not IHDR chunk".into()); }
    let width  = u32::from_be_bytes([buf[16], buf[17], buf[18], buf[19]]);
    let height = u32::from_be_bytes([buf[20], buf[21], buf[22], buf[23]]);
    Ok((width, height))
}

// ===========================================================================
// 3. Validator engine (per-task validation driven by validator.json)
// ===========================================================================
//
// validator.json is **required** after Batch C. If absent / malformed, the
// loader returns Err and the runner exits 2 (RUNNER_INTERNAL_ERROR).

struct ValidatorEngine {
    config: Json,
}

impl ValidatorEngine {
    fn load_for_task(task_id: &str, repo_root: &Path) -> Result<Self, String> {
        let p = repo_root.join("tasks").join(task_id).join("validator.json");
        if !p.exists() {
            return Err(format!(
                "validator.json missing for task '{}' at {:?}", task_id, p
            ));
        }
        let s = fs::read_to_string(&p).map_err(|e| e.to_string())?;
        let cfg = parse_json(&s).map_err(|e| e.to_string())?;
        if !matches!(cfg, Json::Object(_)) {
            return Err("validator.json must be a JSON object".into());
        }
        let required = ["inputs", "outputFiles", "outputCount", "outputManifest"];
        let missing: Vec<&str> = required.iter()
            .filter(|k| cfg.get(k).is_none())
            .copied()
            .collect();
        if !missing.is_empty() {
            return Err(format!(
                "validator.json missing required top-level keys: {:?}", missing
            ));
        }
        Ok(ValidatorEngine { config: cfg })
    }

    // ----- Input args -----

    fn build_input_args(&self, case_dir: &Path) -> Vec<String> {
        let mut out = Vec::new();
        if let Some(files) = self.config.get("inputs").and_then(|i| i.get("files"))
            .and_then(Json::as_array) {
            for f in files {
                let flag = f.get("flag").and_then(Json::as_string).unwrap_or("");
                let name = f.get("name").and_then(Json::as_string).unwrap_or("");
                if flag.is_empty() || name.is_empty() { continue; }
                out.push(flag.to_string());
                out.push(case_dir.join(name).canonicalize()
                    .unwrap_or(case_dir.join(name))
                    .to_string_lossy().to_string());
            }
        }
        out
    }

    fn input_file_names(&self) -> Vec<String> {
        let mut out = Vec::new();
        if let Some(files) = self.config.get("inputs").and_then(|i| i.get("files"))
            .and_then(Json::as_array) {
            for f in files {
                let name = f.get("name").and_then(Json::as_string).unwrap_or("");
                out.push(name.to_string());
            }
        }
        out
    }

    fn input_file_paths(&self, case_dir: &Path) -> Vec<String> {
        self.input_file_names().iter()
            .map(|n| case_dir.join(n).to_string_lossy().to_string())
            .collect()
    }

    fn output_dir_flag(&self) -> String {
        self.config.get("inputs").and_then(|i| i.get("outputDirFlag"))
            .and_then(Json::as_string).unwrap_or("--output-dir").to_string()
    }

    // ----- Count -----

    fn derive_expected_count(&self, expected: &Json, case_dir: &Path) -> Result<i64, String> {
        let cc = self.config.get("outputCount").ok_or("validator.json missing outputCount")?;
        let from_key = cc.get("fromExpected").and_then(Json::as_string).unwrap_or("");
        if !from_key.is_empty() {
            if let Some(n) = expected.get(from_key).and_then(Json::as_number) {
                return Ok(n as i64);
            }
        }
        let fb = cc.get("fallbackFromInputFile");
        let fb = match fb { Some(Json::Object(_)) => fb.unwrap(), _ => {
            return Err(format!("expected.{} is null and no fallback configured", from_key));
        }};
        let file_name = fb.get("file").and_then(Json::as_string).unwrap_or("");
        let path_arr = fb.get("countPath").and_then(Json::as_array)
            .ok_or("fallback.countPath missing")?;
        let endpoint = fb.get("endpointType").and_then(Json::as_string).unwrap_or("any");

        let mut path: Vec<&str> = Vec::with_capacity(path_arr.len());
        for (i, p) in path_arr.iter().enumerate() {
            match p.as_string() {
                Some(s) => path.push(s),
                None => return Err(format!(
                    "validator.json fallbackFromInputFile.countPath[{}] must be a string, got {}",
                    i, json_type_of(p))),
            }
        }
        let s = fs::read_to_string(case_dir.join(file_name))
            .map_err(|e| format!("could not read {}: {}", file_name, e))?;
        let data = parse_json(&s)
            .map_err(|e| format!("could not parse {}: {}", file_name, e))?;
        Ok(Self::count_by_json_path(&data, &path, endpoint))
    }

    fn count_by_json_path(node: &Json, path: &[&str], endpoint: &str) -> i64 {
        let mut nodes: Vec<&Json> = vec![node];
        for step in path {
            let mut next: Vec<&Json> = Vec::new();
            if *step == "*" {
                for n in &nodes {
                    if let Some(arr) = n.as_array() {
                        for item in arr { next.push(item); }
                    }
                }
            } else {
                for n in &nodes {
                    if let Some(obj) = n.as_object() {
                        for (k, v) in obj {
                            if k == step { next.push(v); break; }
                        }
                    }
                }
            }
            nodes = next;
        }
        let mut c = 0i64;
        for n in &nodes {
            match endpoint {
                "object" => if matches!(n, Json::Object(_)) { c += 1; },
                "array"  => if matches!(n, Json::Array(_))  { c += 1; },
                _ => c += 1,
            }
        }
        c
    }

    // ----- Output files -----

    fn output_extension(&self) -> String {
        self.config.get("outputFiles").and_then(|o| o.get("extension"))
            .and_then(Json::as_string).unwrap_or(".png").to_string()
    }

    fn expected_dimensions(&self) -> (u32, u32) {
        if let Some(dim) = self.config.get("outputFiles")
            .and_then(|o| o.get("fixedDimensions"))
            .and_then(Json::as_array) {
            if dim.len() >= 2 {
                let w = dim[0].as_number().map(|n| n as u32).unwrap_or(0);
                let h = dim[1].as_number().map(|n| n as u32).unwrap_or(0);
                return (w, h);
            }
        }
        (0, 0)
    }

    fn list_output_files(&self, ts_dir: &Path) -> Vec<PathBuf> {
        let ext = self.output_extension().to_lowercase();
        let mut out: Vec<PathBuf> = Vec::new();
        if let Ok(rd) = fs::read_dir(ts_dir) {
            for entry in rd.flatten() {
                let p = entry.path();
                if let Some(e) = p.extension().and_then(|s| s.to_str()) {
                    if e.eq_ignore_ascii_case(&ext[1..]) {
                        out.push(p);
                    }
                }
            }
        }
        out.sort();
        out
    }

    /// Returns (width, height, err). When err is None the dimensions are valid;
    /// (0, 0) means parser doesn't apply and caller should skip dim check.
    fn check_output_file(&self, path: &Path) -> (u32, u32, Option<String>) {
        let of = match self.config.get("outputFiles") { Some(v) => v, None => return (0, 0, None) };

        if let Some(magic_hex) = of.get("magicHex").and_then(Json::as_string) {
            if !magic_hex.is_empty() {
                let offset = of.get("magicOffset").and_then(Json::as_number)
                    .map(|n| n as u64).unwrap_or(0);
                let expected_bytes = match hex_decode(magic_hex) {
                    Ok(b) => b,
                    Err(e) => return (0, 0, Some(format!("validator magicHex invalid: {}", e))),
                };
                match fs::File::open(path) {
                    Err(e) => return (0, 0, Some(e.to_string())),
                    Ok(mut f) => {
                        use std::io::{Seek, SeekFrom};
                        if let Err(e) = f.seek(SeekFrom::Start(offset)) {
                            return (0, 0, Some(e.to_string()));
                        }
                        let mut got = vec![0u8; expected_bytes.len()];
                        if let Err(e) = f.read_exact(&mut got) {
                            return (0, 0, Some(format!("short read for magic: {}", e)));
                        }
                        if got != expected_bytes {
                            return (0, 0, Some("bad magic bytes".to_string()));
                        }
                    }
                }
            }
        }

        let parser = of.get("dimensionParser").and_then(Json::as_string).unwrap_or("fixed");
        if parser == "fixed" { return (0, 0, None); }
        if parser == "png-ihdr" {
            return match read_png_dimensions(path) {
                Ok((w, h)) => (w, h, None),
                Err(e) => (0, 0, Some(e)),
            };
        }
        (0, 0, Some(format!("unknown dimensionParser: {}", parser)))
    }

    // ----- Manifest -----

    fn manifest_filename(&self) -> String {
        self.config.get("outputManifest").and_then(|o| o.get("filename"))
            .and_then(Json::as_string).unwrap_or("output.json").to_string()
    }

    fn validate_manifest_schema(&self, manifest: &Json) -> Vec<String> {
        let mut violations = Vec::new();
        if let Some(fields) = self.config.get("outputManifest")
            .and_then(|o| o.get("requiredFields"))
            .and_then(Json::as_array) {
            for f in fields {
                let path = f.get("path").and_then(Json::as_string).unwrap_or("");
                let type_expr = f.get("type").and_then(Json::as_string).unwrap_or("");
                let optional = f.get("optional").and_then(Json::as_bool).unwrap_or(false);
                check_path(manifest, path, type_expr, optional, &mut violations);
            }
        }
        violations
    }

    // ----- Counters -----

    /// Returns (ok, message, succeeded, failed).
    fn validate_counters(&self, manifest: &Json, expected_count: i64) -> (bool, String, i64, i64) {
        let md = manifest.get("metadata");
        let succeeded = md.and_then(|m| m.get("succeeded")).and_then(Json::as_number)
            .map(|n| n as i64).unwrap_or(-1);
        let failed = md.and_then(|m| m.get("failed")).and_then(Json::as_number)
            .map(|n| n as i64).unwrap_or(-1);

        let rules = self.config.get("outputManifest").and_then(|o| o.get("countersMatch"))
            .and_then(Json::as_array);
        if let Some(rules) = rules {
            for r in rules {
                let path = r.get("path").and_then(Json::as_string).unwrap_or("");
                let actual = navigate_path(manifest, path);
                let exp_v = r.get("equals");
                let matches = match exp_v {
                    Some(Json::String(s)) if s == "{expectedCount}" => {
                        actual.and_then(Json::as_number).map(|n| n as i64) == Some(expected_count)
                    }
                    Some(Json::Number(n)) => {
                        actual.and_then(Json::as_number) == Some(*n)
                    }
                    Some(Json::String(s)) => {
                        actual.and_then(Json::as_string) == Some(s.as_str())
                    }
                    Some(Json::Bool(b)) => {
                        actual.and_then(Json::as_bool) == Some(*b)
                    }
                    _ => true,
                };
                if !matches {
                    let expected_repr = match exp_v {
                        Some(Json::String(s)) if s == "{expectedCount}" => expected_count.to_string(),
                        Some(v) => fmt_json_value(Some(v)),
                        None => "?".to_string(),
                    };
                    let actual_repr = fmt_json_value(actual);
                    return (false,
                        format!("output.json {}={}, expected {}", path, actual_repr, expected_repr),
                        succeeded, failed);
                }
            }
        }
        (true, String::new(), succeeded, failed)
    }

    // ----- Error codes -----

    fn error_code(&self, kind: &str) -> String {
        let default = match kind {
            "format"     => "PNG_FILE_UNREADABLE",
            "dimensions" => "PNG_DIMENSION_MISMATCH",
            "count"      => "PNG_COUNT_MISMATCH",
            "missing"    => "OUTPUT_JSON_MISSING",
            "parseError" => "OUTPUT_JSON_PARSE_ERROR",
            "schema"     => "OUTPUT_JSON_SCHEMA_VIOLATION",
            "counters"   => "MANIFEST_COUNTERS_MISMATCH",
            _ => "RUNNER_INTERNAL_ERROR",
        };
        let cfg = &self.config;
        let lookup = |section: &str, key: &str, dflt: &str| -> String {
            cfg.get(section).and_then(|s| s.get(key))
                .and_then(Json::as_string)
                .filter(|s| !s.is_empty())
                .map(|s| s.to_string())
                .unwrap_or_else(|| dflt.to_string())
        };
        match kind {
            "format"     => lookup("outputFiles", "errorOnFormat",         default),
            "dimensions" => lookup("outputFiles", "errorOnDimensions",     default),
            "count"      => lookup("outputCount", "errorOnMismatch",       default),
            "missing"    => lookup("outputManifest", "errorOnMissing",     default),
            "parseError" => lookup("outputManifest", "errorOnParseError",  default),
            "schema"     => lookup("outputManifest", "errorOnSchemaViolation", default),
            "counters"   => lookup("outputManifest", "errorOnCounters",    default),
            _ => default.to_string(),
        }
    }
}

fn hex_decode(s: &str) -> Result<Vec<u8>, String> {
    if s.len() % 2 != 0 { return Err("odd hex length".into()); }
    let mut out = Vec::with_capacity(s.len() / 2);
    let bytes = s.as_bytes();
    for i in (0..bytes.len()).step_by(2) {
        let h = |c: u8| -> Result<u8, String> {
            match c {
                b'0'..=b'9' => Ok(c - b'0'),
                b'a'..=b'f' => Ok(c - b'a' + 10),
                b'A'..=b'F' => Ok(c - b'A' + 10),
                _ => Err("non-hex char".into()),
            }
        };
        out.push((h(bytes[i])? << 4) | h(bytes[i + 1])?);
    }
    Ok(out)
}

fn parse_path_segments(p: &str) -> Vec<String> {
    let mut out = Vec::new();
    for part in p.split('.') {
        let mut cur = part.to_string();
        while let Some(i) = cur.find('[') {
            let head = cur[..i].to_string();
            if !head.is_empty() { out.push(head); }
            if let Some(j) = cur.find(']') {
                out.push("*".to_string());
                cur = cur[j + 1..].to_string();
            } else { break; }
        }
        if !cur.is_empty() { out.push(cur); }
    }
    out
}

fn check_path(root: &Json, path: &str, type_expr: &str, optional: bool, violations: &mut Vec<String>) {
    let segs = parse_path_segments(path);
    visit_path(root, &segs, 0, type_expr, optional, "$", violations);
}

fn visit_path(node: &Json, segs: &[String], idx: usize, type_expr: &str,
              optional: bool, crumb: &str, violations: &mut Vec<String>) {
    if idx == segs.len() {
        if matches!(node, Json::Null) && type_option_includes(type_expr, "null") { return; }
        if !matches_type(node, type_expr) {
            if !(optional && matches!(node, Json::Null)) {
                violations.push(format!("{}: expected {}, got {}", crumb, type_expr, json_type_of(node)));
            }
        }
        return;
    }
    let seg = &segs[idx];
    if seg == "*" {
        let arr = match node.as_array() { Some(a) => a, None => {
            if !optional {
                violations.push(format!("{}: expected array, got {}", crumb, json_type_of(node)));
            }
            return;
        }};
        for (i, item) in arr.iter().enumerate() {
            visit_path(item, segs, idx + 1, type_expr, optional,
                       &format!("{}[{}]", crumb, i), violations);
        }
        return;
    }
    let obj = match node.as_object() { Some(o) => o, None => {
        violations.push(format!("{}: expected object, got {}", crumb, json_type_of(node)));
        return;
    }};
    let mut found: Option<&Json> = None;
    for (k, v) in obj {
        if k == seg { found = Some(v); break; }
    }
    match found {
        None => {
            if !optional {
                violations.push(format!("{}.{}: missing", crumb, seg));
            }
        }
        Some(child) => {
            visit_path(child, segs, idx + 1, type_expr, optional,
                       &format!("{}.{}", crumb, seg), violations);
        }
    }
}

fn type_option_includes(t: &str, target: &str) -> bool {
    t.split('|').any(|opt| opt.trim() == target)
}

fn matches_type(v: &Json, t: &str) -> bool {
    for opt in t.split('|') {
        let opt = opt.trim();
        match opt {
            "object"  => if matches!(v, Json::Object(_)) { return true; },
            "array"   => if matches!(v, Json::Array(_))  { return true; },
            "string"  => if matches!(v, Json::String(_)) { return true; },
            "boolean" => if matches!(v, Json::Bool(_))   { return true; },
            "null"    => if matches!(v, Json::Null)      { return true; },
            "integer" => if let Some(n) = v.as_number() {
                if n == n.floor() { return true; }
            },
            "number"  => if matches!(v, Json::Number(_)) { return true; },
            _ => {}
        }
    }
    false
}

fn json_type_of(v: &Json) -> &'static str {
    match v {
        Json::Null      => "null",
        Json::Bool(_)   => "boolean",
        Json::Number(_) => "number",
        Json::String(_) => "string",
        Json::Array(_)  => "array",
        Json::Object(_) => "object",
    }
}

/// Stable cross-runner formatting for JSON values in error messages.
/// Whole-number floats render as integer (so 8.0 → "8"); matches the
/// same rule applied in Python / Go / Java / C++ runners.
fn fmt_json_value(v: Option<&Json>) -> String {
    match v {
        None => "(missing)".to_string(),
        Some(Json::Null) => "null".to_string(),
        Some(Json::Bool(b)) => b.to_string(),
        Some(Json::Number(n)) => {
            if n.is_finite() && *n == n.floor() && n.abs() < 1e17 {
                format!("{}", *n as i64)
            } else {
                format!("{}", n)
            }
        }
        Some(Json::String(s)) => s.clone(),
        Some(Json::Array(_)) => "[array]".to_string(),
        Some(Json::Object(_)) => "[object]".to_string(),
    }
}

fn navigate_path<'a>(root: &'a Json, path: &str) -> Option<&'a Json> {
    let mut node = root;
    for seg in path.split('.') {
        let obj = node.as_object()?;
        let mut found: Option<&'a Json> = None;
        for (k, v) in obj {
            if k == seg { found = Some(v); break; }
        }
        node = found?;
    }
    Some(node)
}

// ===========================================================================
// 5. Grading
// ===========================================================================

const GRADE_ORDER: [&str; 6] = ["S", "A", "B", "C", "D", "FAIL"];

fn grade_rank(g: &str) -> usize { GRADE_ORDER.iter().position(|x| *x == g).unwrap_or(99) }
fn rank_grade(r: usize) -> &'static str { GRADE_ORDER[r] }

fn base_score(g: &str) -> Option<i64> {
    match g {
        "S" => Some(100), "A" => Some(90), "B" => Some(80),
        "C" => Some(70),  "D" => Some(60), _ => None,
    }
}

fn grade_from_elapsed(seconds: f64, thresholds: &BTreeMap<String, f64>) -> &'static str {
    for letter in &["S", "A", "B", "C", "D"] {
        if let Some(t) = thresholds.get(*letter) {
            if seconds < *t { return letter; }
        }
    }
    "FAIL"
}

// ===========================================================================
// 6. Language dispatch
// ===========================================================================

fn is_windows() -> bool { cfg!(target_os = "windows") }

fn build_cmd(language: &str, solution_dir: &Path, entrypoint: &str)
    -> Result<Vec<String>, String> {
    let ep_abs = solution_dir.join(entrypoint).to_string_lossy().to_string();
    match language.to_lowercase().as_str() {
        "python" | "python3" => Ok(vec!["python3".into(), ep_abs]),
        "node" => Ok(vec!["node".into(), ep_abs]),
        "java-jar" => Ok(vec!["java".into(), "-jar".into(), ep_abs]),
        "java" => {
            let cp = solution_dir.join("build").to_string_lossy().to_string();
            Ok(vec!["java".into(), "-cp".into(), cp, entrypoint.to_string()])
        }
        "go" | "cpp" | "binary" | "rust" => Ok(vec![ep_abs]),
        "shell" => {
            if is_windows() { Ok(vec!["cmd".into(), "/c".into(), ep_abs]) }
            else { Ok(vec!["bash".into(), ep_abs]) }
        }
        other => Err(format!("unknown manifest.language: {}", other)),
    }
}

// ===========================================================================
// 7. Subprocess execution with hard timeout
// ===========================================================================

struct SubResult {
    cmd: Vec<String>,
    cwd: String,
    exit_code: i32,
    timed_out: bool,
    stdout_tail: String,
    stderr_tail: String,
    elapsed_seconds: f64,
    spawn_failed: bool,
    spawn_error: String,
}

fn tail_bytes(buf: &[u8], n: usize) -> String {
    let start = if buf.len() > n { buf.len() - n } else { 0 };
    String::from_utf8_lossy(&buf[start..]).into_owned()
}

fn run_subprocess(
    cmd: Vec<String>, cwd: &Path, env_extra: &BTreeMap<String, String>,
    timeout: Duration,
) -> SubResult {
    let cwd_str = cwd.to_string_lossy().to_string();
    let mut command = Command::new(&cmd[0]);
    command.args(&cmd[1..])
        .current_dir(cwd)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    for (k, v) in env_extra { command.env(k, v); }

    let t0 = Instant::now();
    let mut child: Child = match command.spawn() {
        Ok(c) => c,
        Err(e) => {
            let msg = e.to_string();
            return SubResult {
                cmd, cwd: cwd_str,
                exit_code: -1, timed_out: false,
                stdout_tail: String::new(),
                stderr_tail: format!("spawn failed: {}", msg),
                elapsed_seconds: 0.0,
                spawn_failed: true, spawn_error: msg,
            };
        }
    };

    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    let (out_tx, out_rx) = mpsc::channel::<Vec<u8>>();
    let (err_tx, err_rx) = mpsc::channel::<Vec<u8>>();
    thread::spawn(move || {
        let mut buf = Vec::new();
        if let Some(mut s) = stdout { let _ = s.read_to_end(&mut buf); }
        let _ = out_tx.send(buf);
    });
    thread::spawn(move || {
        let mut buf = Vec::new();
        if let Some(mut s) = stderr { let _ = s.read_to_end(&mut buf); }
        let _ = err_tx.send(buf);
    });

    let deadline = t0 + timeout;
    let mut timed_out = false;
    let exit_code: i32;

    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                exit_code = status.code().unwrap_or(-1);
                break;
            }
            Ok(None) => {
                if Instant::now() >= deadline {
                    timed_out = true;
                    let _ = child.kill();
                    let _ = child.wait();
                    exit_code = -1;
                    break;
                }
                thread::sleep(Duration::from_millis(50));
            }
            Err(_) => {
                exit_code = -1;
                break;
            }
        }
    }

    let elapsed = t0.elapsed().as_secs_f64();
    let stdout_bytes = out_rx.recv_timeout(Duration::from_secs(2)).unwrap_or_default();
    let stderr_bytes = err_rx.recv_timeout(Duration::from_secs(2)).unwrap_or_default();

    SubResult {
        cmd, cwd: cwd_str,
        exit_code, timed_out,
        stdout_tail: tail_bytes(&stdout_bytes, 4096),
        stderr_tail: tail_bytes(&stderr_bytes, 4096),
        elapsed_seconds: (elapsed * 10000.0).round() / 10000.0,
        spawn_failed: false, spawn_error: String::new(),
    }
}

// ===========================================================================
// 8. Case evaluation
// ===========================================================================

struct CaseEval {
    case_name: String,
    case_dir: PathBuf,
    input_files: Vec<String>,
    expected: Json,
    sub: SubResult,
    output_layout: Json,
    checks: Json,
    pass_: bool,
    grade: String,
    elapsed_seconds: f64,
    error: Option<Json>,
}

fn evaluate_case(solution_dir: &Path, manifest: &Json, case_dir: &Path,
                 work_root: &Path, engine: &ValidatorEngine) -> CaseEval {
    let case_name = case_dir.file_name().map(|s| s.to_string_lossy().to_string())
        .unwrap_or_else(|| "unknown".to_string());
    let expected_path = case_dir.join("expected.json");
    let input_files = engine.input_file_paths(case_dir);

    let empty_sub = || SubResult {
        cmd: vec![], cwd: solution_dir.to_string_lossy().to_string(),
        exit_code: -1, timed_out: false,
        stdout_tail: String::new(), stderr_tail: String::new(),
        elapsed_seconds: 0.0,
        spawn_failed: false, spawn_error: String::new(),
    };

    // Required fixtures are validator-driven: every declared input file + expected.json.
    let mut required_names = engine.input_file_names();
    required_names.push("expected.json".to_string());
    let missing: Vec<String> = required_names.iter()
        .filter(|n| !case_dir.join(n).exists())
        .cloned()
        .collect();
    if !missing.is_empty() {
        return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: Json::Null,
            sub: empty_sub(),
            output_layout: Json::Null,
            checks: Json::Null,
            pass_: false, grade: "FAIL".into(),
            elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr(&format!("missing fixture(s) under {}: {}",
                                          case_dir.to_string_lossy(), missing.join(", ")))),
                ("context", jobj([("caseDir", jstr(&case_dir.to_string_lossy()))])),
            ])),
        };
    }

    let expected_str = match fs::read_to_string(&expected_path) {
        Ok(s) => s,
        Err(e) => return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: Json::Null, sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(),
            elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr(&format!("read expected.json failed: {}", e))),
                ("context", Json::Null),
            ])),
        },
    };
    let expected = match parse_json(&expected_str) {
        Ok(j) => j,
        Err(e) => return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: Json::Null, sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(),
            elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr(&format!("parse expected.json: {}", e))),
                ("context", Json::Null),
            ])),
        },
    };

    let t_obj = match expected.get("gradeThresholds").and_then(Json::as_object) {
        Some(o) => o,
        None => return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: expected.clone(), sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(), elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr("expected.json missing 'gradeThresholds' object")),
                ("context", jobj([("expectedPath", jstr(&expected_path.to_string_lossy()))])),
            ])),
        },
    };
    let mut thresholds: BTreeMap<String, f64> = BTreeMap::new();
    let mut missing: Vec<&'static str> = Vec::new();
    for key in &["S", "A", "B", "C", "D"] {
        let pair = t_obj.iter().find(|(k, _)| k == key);
        match pair.and_then(|(_, v)| v.as_number()) {
            Some(n) => { thresholds.insert((*key).to_string(), n); }
            None => missing.push(key),
        }
    }
    if !missing.is_empty() {
        let arr: Vec<Json> = missing.iter().map(|s| jstr(s)).collect();
        let msg = format!("expected.json gradeThresholds missing keys: {:?}", missing);
        return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: expected.clone(), sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(), elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr(&msg)),
                ("context", jobj([
                    ("missing", Json::Array(arr)),
                    ("expectedPath", jstr(&expected_path.to_string_lossy())),
                ])),
            ])),
        };
    }
    let hard_timeout = expected.get("hardTimeoutSec").and_then(Json::as_number).unwrap_or(600.0);
    let (expected_w, expected_h) = engine.expected_dimensions();

    let expected_count = match engine.derive_expected_count(&expected, case_dir) {
        Ok(n) => n,
        Err(e) => return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: expected.clone(), sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(), elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr(&format!("could not derive expected output count: {}", e))),
                ("context", jobj([
                    ("caseDir", jstr(&case_dir.to_string_lossy())),
                    ("error", jstr(&e)),
                ])),
            ])),
        },
    };

    // Build command
    let entrypoint_key = if is_windows() { "entrypointWin" } else { "entrypoint" };
    let entrypoint = manifest.get(entrypoint_key).and_then(Json::as_string)
        .or_else(|| manifest.get("entrypoint").and_then(Json::as_string));
    let entrypoint = match entrypoint {
        Some(s) => s,
        None => return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: expected.clone(), sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(),
            elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr("manifest.entrypoint required")),
                ("context", Json::Null),
            ])),
        },
    };
    let language = manifest.get("language").and_then(Json::as_string).unwrap_or("binary");
    let mut cmd = match build_cmd(language, solution_dir, entrypoint) {
        Ok(c) => c,
        Err(e) => return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: expected.clone(), sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(),
            elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr(&e)),
                ("context", Json::Null),
            ])),
        },
    };

    let case_out = work_root.join(uuid_hex());
    if let Err(e) = fs::create_dir_all(&case_out) {
        return CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: expected.clone(), sub: empty_sub(),
            output_layout: Json::Null, checks: Json::Null,
            pass_: false, grade: "FAIL".into(),
            elapsed_seconds: 0.0,
            error: Some(jobj([
                ("category", jstr("RUNNER_INTERNAL_ERROR")),
                ("message", jstr(&format!("create work dir failed: {}", e))),
                ("context", jobj([("path", jstr(&case_out.to_string_lossy()))])),
            ])),
        };
    }
    let case_out_canonical = case_out.canonicalize().unwrap_or_else(|_| case_out.clone());

    for arg in engine.build_input_args(case_dir) { cmd.push(arg); }
    cmd.push(engine.output_dir_flag());
    cmd.push(case_out_canonical.to_string_lossy().to_string());
    if let Some(args) = manifest.get("args").and_then(Json::as_array) {
        for a in args {
            if let Some(s) = a.as_string() { cmd.push(s.to_string()); }
        }
    }

    let mut env_extra: BTreeMap<String, String> = BTreeMap::new();
    if let Some(env) = manifest.get("env").and_then(Json::as_object) {
        for (k, v) in env {
            if let Some(s) = v.as_string() { env_extra.insert(k.clone(), s.to_string()); }
        }
    }
    env_extra.insert("DXF2PNG_CACHE_DIR".into(),
                     case_out_canonical.to_string_lossy().to_string());

    let sub = run_subprocess(cmd, solution_dir, &env_extra,
                             Duration::from_millis((hard_timeout * 1000.0) as u64));
    let elapsed = sub.elapsed_seconds;

    let fail_with = |sub: SubResult, output_layout: Json,
                     category: &str, message: &str, context: Json| -> CaseEval {
        CaseEval {
            case_name: case_name.clone(),
            case_dir: case_dir.to_path_buf(),
            input_files: input_files.clone(),
            expected: expected.clone(),
            sub,
            output_layout,
            checks: Json::Null,
            pass_: false, grade: "FAIL".into(),
            elapsed_seconds: elapsed,
            error: Some(jobj([
                ("category", jstr(category)),
                ("message",  jstr(message)),
                ("context",  context),
            ])),
        }
    };

    if sub.spawn_failed {
        let spawn_error = sub.spawn_error.clone();
        let cmd_arr: Vec<Json> = sub.cmd.iter().map(|s| jstr(s)).collect();
        let m = format!("failed to spawn subprocess: {}", spawn_error);
        return fail_with(sub, Json::Null, "SUBPROCESS_SPAWN_FAILED", &m,
                         jobj([
                             ("spawnError", jstr(&spawn_error)),
                             ("cmd", Json::Array(cmd_arr)),
                         ]));
    }
    if sub.timed_out {
        let m = format!("exceeded {:.0}s hard timeout", hard_timeout);
        return fail_with(sub, Json::Null, "SUBPROCESS_TIMEOUT", &m,
                         jobj([("hardTimeoutSec", jnum_f(hard_timeout))]));
    }
    if sub.exit_code != 0 {
        let exit_code = sub.exit_code;
        let m = format!("exit code {}", exit_code);
        return fail_with(sub, Json::Null, "SUBPROCESS_NONZERO_EXIT", &m,
                         jobj([("exitCode", jnum_i(exit_code as i64))]));
    }

    let mut subdirs: Vec<PathBuf> = Vec::new();
    if let Ok(rd) = fs::read_dir(&case_out) {
        for entry in rd.flatten() {
            if entry.file_type().map(|t| t.is_dir()).unwrap_or(false) {
                subdirs.push(entry.path());
            }
        }
    }
    let output_layout = jobj([
        ("outputDir", jstr(&case_out_canonical.to_string_lossy())),
        ("subdirCount", jnum_i(subdirs.len() as i64)),
        ("timestampSubdir",
         if subdirs.len() == 1 {
             jstr(&subdirs[0].file_name().unwrap().to_string_lossy())
         } else { Json::Null }),
    ]);
    if subdirs.is_empty() {
        return fail_with(sub, output_layout, "OUTPUT_DIR_MISSING",
                         "no subdir was created under --output-dir; expected exactly 1",
                         jobj([("subdirCount", jnum_i(0))]));
    }
    if subdirs.len() != 1 {
        let m = format!("expected exactly 1 subdir under --output-dir, found {}", subdirs.len());
        return fail_with(sub, output_layout, "OUTPUT_DIR_TOO_MANY_SUBDIRS", &m,
                         jobj([("subdirCount", jnum_i(subdirs.len() as i64))]));
    }
    let ts_dir = &subdirs[0];

    let out_json_path = ts_dir.join(engine.manifest_filename());
    if !out_json_path.exists() {
        let manifest_name = engine.manifest_filename();
        return fail_with(sub, output_layout, &engine.error_code("missing"),
                         &format!("{} not found in timestamp subdir", manifest_name),
                         jobj([("timestampSubdir",
                                jstr(&ts_dir.file_name().unwrap().to_string_lossy()))]));
    }
    let out_str = match fs::read_to_string(&out_json_path) {
        Ok(s) => s,
        Err(e) => return fail_with(sub, output_layout, &engine.error_code("parseError"),
                                   &format!("read failed: {}", e),
                                   jobj([("err", jstr(&e.to_string()))])),
    };
    let out_manifest = match parse_json(&out_str) {
        Ok(j) => j,
        Err(e) => return fail_with(sub, output_layout, &engine.error_code("parseError"),
                                   &format!("malformed JSON: {}", e),
                                   jobj([("parseError", jstr(&e.to_string()))])),
    };
    let schema_errs = engine.validate_manifest_schema(&out_manifest);
    if !schema_errs.is_empty() {
        let len = schema_errs.len();
        let m = format!("{} field violation(s)", len);
        let violations: Vec<Json> = schema_errs.iter().take(10).map(|s| jstr(s)).collect();
        return fail_with(sub, output_layout, &engine.error_code("schema"), &m,
                         jobj([("violations", Json::Array(violations))]));
    }

    let png_files = engine.list_output_files(ts_dir);
    if png_files.len() as i64 != expected_count {
        let m = format!("output file count {} != expected {}", png_files.len(), expected_count);
        return fail_with(sub, output_layout, &engine.error_code("count"), &m,
                         jobj([("actual", jnum_i(png_files.len() as i64)),
                               ("expected", jnum_i(expected_count))]));
    }

    let skip_dim_check = expected_w == 0 && expected_h == 0;
    let mut png_details: Vec<Json> = Vec::new();
    for p in &png_files {
        let name = p.file_name().unwrap().to_string_lossy().to_string();
        let (w, h, ferr) = engine.check_output_file(p);
        if let Some(e) = ferr {
            return fail_with(sub, output_layout, &engine.error_code("format"),
                             &format!("{}: {}", name, e),
                             jobj([("file", jstr(&name)), ("error", jstr(&e))]));
        }
        let ok = skip_dim_check || (w == expected_w && h == expected_h);
        png_details.push(jobj([
            ("file", jstr(&name)),
            ("width", jnum_i(w as i64)),
            ("height", jnum_i(h as i64)),
            ("ok", jbool(ok)),
        ]));
        if !ok {
            let m = format!("{} is {}x{}, expected {}x{}",
                            name, w, h, expected_w, expected_h);
            return fail_with(sub, output_layout, &engine.error_code("dimensions"), &m,
                             jobj([("file", jstr(&name)),
                                   ("actual", jarr([jnum_i(w as i64), jnum_i(h as i64)]))]));
        }
    }

    let (counters_ok, counters_msg, md_succeeded, md_failed) =
        engine.validate_counters(&out_manifest, expected_count);
    if !counters_ok {
        return fail_with(sub, output_layout, &engine.error_code("counters"),
                         &counters_msg,
                         jobj([("succeeded", jnum_i(md_succeeded)),
                               ("failed", jnum_i(md_failed)),
                               ("expectedSucceeded", jnum_i(expected_count))]));
    }

    let grade = grade_from_elapsed(elapsed, &thresholds).to_string();
    let checks = jobj([
        ("exitCodeZero",
         jobj([("ok", jbool(true)), ("actual", jnum_i(0)), ("expected", jnum_i(0))])),
        ("hasTimestampDir",
         jobj([("ok", jbool(true)), ("actual", jnum_i(1)), ("expected", jnum_i(1))])),
        ("hasOutputJson",     jobj([("ok", jbool(true))])),
        ("outputJsonValid",   jobj([("ok", jbool(true))])),
        ("pngCount",          jobj([
            ("ok", jbool(true)),
            ("actual",   jnum_i(png_files.len() as i64)),
            ("expected", jnum_i(expected_count))])),
        ("pngDimensions",     jobj([
            ("ok", jbool(true)),
            ("expectedWidth",  jnum_i(expected_w as i64)),
            ("expectedHeight", jnum_i(expected_h as i64)),
            ("details", Json::Array(png_details))])),
        ("manifestSucceeded", jobj([
            ("ok", jbool(true)),
            ("actual",   jnum_i(md_succeeded)),
            ("expected", jnum_i(expected_count))])),
        ("manifestFailed",    jobj([
            ("ok", jbool(true)),
            ("actual", jnum_i(md_failed)),
            ("expected", jnum_i(0))])),
    ]);

    CaseEval {
        case_name: case_name.clone(),
        case_dir: case_dir.to_path_buf(),
        input_files,
        expected,
        sub,
        output_layout, checks,
        pass_: true, grade,
        elapsed_seconds: elapsed,
        error: None,
    }
}

// ===========================================================================
// 9. UUID-ish hex (no third-party deps)
// ===========================================================================

fn uuid_hex() -> String {
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
    let pid = std::process::id();
    format!("{:x}-{:x}", nanos, pid)
}

// ===========================================================================
// 10. Aggregate + report
// ===========================================================================

fn round1(n: f64) -> f64 { (n * 10.0).round() / 10.0 }

fn obj_or_empty(v: &Json) -> Json {
    if matches!(v, Json::Null) { Json::Object(Vec::new()) } else { v.clone() }
}

fn case_to_json(c: &CaseEval) -> Json {
    let sub = &c.sub;
    let sub_json = jobj([
        ("cmd", jarr(sub.cmd.iter().map(|s| jstr(s)))),
        ("cwd", jstr(&sub.cwd)),
        ("exitCode", jnum_i(sub.exit_code as i64)),
        ("timedOut", jbool(sub.timed_out)),
        ("stdoutTail", jstr(&sub.stdout_tail)),
        ("stderrTail", jstr(&sub.stderr_tail)),
        ("elapsedSeconds", jnum_f(round1(sub.elapsed_seconds))),
    ]);
    jobj([
        ("caseName", jstr(&c.case_name)),
        ("caseDir", jstr(&c.case_dir.to_string_lossy())),
        ("inputFiles", jarr(c.input_files.iter().map(|s| jstr(s)))),
        ("expected", obj_or_empty(&c.expected)),
        ("subprocess", sub_json),
        ("outputLayout", obj_or_empty(&c.output_layout)),
        ("checks", obj_or_empty(&c.checks)),
        ("pass", jbool(c.pass_)),
        ("grade", jstr(&c.grade)),
        ("elapsedSeconds", jnum_f(round1(c.elapsed_seconds))),
        ("error", c.error.clone().unwrap_or(Json::Null)),
    ])
}

fn aggregate(cases: &[CaseEval], manifest: &Json) -> Json {
    let any_fail = cases.iter().any(|c| !c.pass_);
    let final_grade = if any_fail {
        "FAIL"
    } else {
        let worst = cases.iter().map(|c| grade_rank(&c.grade)).max().unwrap_or(5);
        rank_grade(worst)
    }.to_string();

    let unfamiliar = manifest.get("unfamiliarLanguage")
        .and_then(Json::as_bool).unwrap_or(false);

    let (base, bonus, final_score, fail_msg) = if final_grade == "FAIL" {
        (None, 0i64, None, Some(FAIL_MESSAGE_CN.to_string()))
    } else {
        let b = base_score(&final_grade).unwrap();
        let bn = if unfamiliar { 20 } else { 0 };
        (Some(b), bn, Some(b + bn), None)
    };

    let first_fail_reason = cases.iter().find(|c| !c.pass_).map(|c| {
        format!("{} failed: {}", c.case_name,
                c.error.as_ref()
                       .and_then(|e| e.get("category"))
                       .and_then(Json::as_string).unwrap_or("unknown"))
    });

    jobj([
        ("totalCases", jnum_i(cases.len() as i64)),
        ("passedCases", jnum_i(cases.iter().filter(|c| c.pass_).count() as i64)),
        ("failedCases", jnum_i(cases.iter().filter(|c| !c.pass_).count() as i64)),
        ("perCaseGrades", jarr(cases.iter().map(|c| jstr(&c.grade)))),
        ("finalGrade", jstr(&final_grade)),
        ("finalGradeReason",
         jstr(&first_fail_reason
            .unwrap_or_else(|| "worst grade across all cases".into()))),
        ("baseScore", base.map(jnum_i).unwrap_or(Json::Null)),
        ("unfamiliarLanguage", jbool(unfamiliar)),
        ("unfamiliarLanguageBonus", jnum_i(bonus)),
        ("finalScore", final_score.map(jnum_i).unwrap_or(Json::Null)),
        ("failMessage", fail_msg.map(|s| jstr(&s)).unwrap_or(Json::Null)),
    ])
}

// ===========================================================================
// 11. Cache cleanup
// ===========================================================================

fn clean_caches(root: &Path) {
    let _ = walk_remove(root, &["dxf2png-cache-v2", "cache"], &["__pycache__"]);
}

fn walk_remove(root: &Path, file_suffixes: &[&str], dir_names: &[&str]) -> std::io::Result<()> {
    let rd = fs::read_dir(root)?;
    for entry in rd.flatten() {
        let p = entry.path();
        let ft = match entry.file_type() { Ok(t) => t, Err(_) => continue };
        if ft.is_dir() {
            let name = p.file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_default();
            if dir_names.iter().any(|n| *n == name) {
                let _ = fs::remove_dir_all(&p);
                continue;
            }
            let _ = walk_remove(&p, file_suffixes, dir_names);
        } else if ft.is_file() {
            let name = p.file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_default();
            if file_suffixes.iter().any(|s| name.ends_with(*s)) {
                let _ = fs::remove_file(&p);
            }
        }
    }
    Ok(())
}

// ===========================================================================
// 12. setup
// ===========================================================================

fn run_setup(solution_dir: &Path, manifest: &Json) -> (f64, Option<String>) {
    let key = if is_windows() { "setupWin" } else { "setup" };
    let rel = manifest.get(key).and_then(Json::as_string)
        .or_else(|| manifest.get("setup").and_then(Json::as_string));
    let rel = match rel { Some(s) => s, None => return (0.0, None) };
    let setup_path = solution_dir.join(rel);
    if !setup_path.exists() {
        return (0.0, Some(format!("setup script declared but not found: {:?}", setup_path)));
    }

    let cmd: Vec<String> = if is_windows() {
        match setup_path.extension().and_then(|e| e.to_str()).map(str::to_lowercase).as_deref() {
            Some("cmd") | Some("bat") => vec!["cmd".into(), "/c".into(),
                                              setup_path.to_string_lossy().to_string()],
            Some("ps1") => vec!["powershell".into(), "-NoProfile".into(),
                                "-ExecutionPolicy".into(), "Bypass".into(),
                                "-File".into(), setup_path.to_string_lossy().to_string()],
            _ => vec!["bash".into(), setup_path.to_string_lossy().to_string()],
        }
    } else {
        vec!["bash".into(), setup_path.to_string_lossy().to_string()]
    };

    let setup_timeout = manifest.get("setupTimeoutSec")
        .and_then(Json::as_number)
        .filter(|n| *n > 0.0)
        .unwrap_or(600.0);
    let r = run_subprocess(cmd, solution_dir, &BTreeMap::new(),
        Duration::from_millis((setup_timeout * 1000.0) as u64));
    if r.timed_out {
        return (r.elapsed_seconds,
                Some(format!("setup timed out (>{:.0}s)", setup_timeout)));
    }
    if r.exit_code != 0 {
        let tail_start = r.stderr_tail.len().saturating_sub(500);
        return (r.elapsed_seconds, Some(format!(
            "setup exited {}; stderr tail: {}",
            r.exit_code, &r.stderr_tail[tail_start..])));
    }
    (r.elapsed_seconds, None)
}

// ===========================================================================
// 13. CLI + main
// ===========================================================================

struct Args {
    solution: PathBuf,
    cases: Option<PathBuf>,
    task: String,
    cases_filter: Vec<String>,
    report: PathBuf,
    work_dir: Option<PathBuf>,
    keep_output: bool,
    verbose: bool,
}

fn parse_args() -> Result<Args, String> {
    let argv: Vec<String> = env::args().collect();
    let mut a = Args {
        solution: PathBuf::new(),
        cases: None,
        task: "001-dxf-region-export".to_string(),
        cases_filter: vec![],
        report: PathBuf::from("report.json"),
        work_dir: None,
        keep_output: false,
        verbose: false,
    };
    let mut i = 1;
    while i < argv.len() {
        let arg = &argv[i];
        match arg.as_str() {
            "--solution" => { i += 1; a.solution = PathBuf::from(&argv[i]); }
            "--cases"    => { i += 1; a.cases = Some(PathBuf::from(&argv[i])); }
            "--task"     => { i += 1; a.task = argv[i].clone(); }
            "--case"     => { i += 1; a.cases_filter.push(argv[i].clone()); }
            "--report"   => { i += 1; a.report = PathBuf::from(&argv[i]); }
            "--work-dir" => { i += 1; a.work_dir = Some(PathBuf::from(&argv[i])); }
            "--keep-output" => { a.keep_output = true; }
            "--verbose" | "-v" => { a.verbose = true; }
            "--help" | "-h" => {
                println!("AI MiniTask · Rust runner v{}", RUNNER_VERSION);
                println!("Usage: runner --solution PATH [--cases DIR] [--task ID] [--case NAME ...]");
                println!("              [--report PATH] [--work-dir DIR] [--keep-output] [--verbose]");
                std::process::exit(0);
            }
            other => return Err(format!("unknown arg: {}", other)),
        }
        i += 1;
    }
    if a.solution.as_os_str().is_empty() { return Err("--solution required".into()); }
    Ok(a)
}

fn resolve_cases_root(a: &Args) -> Result<PathBuf, String> {
    if let Some(c) = &a.cases { return Ok(c.clone()); }
    let cwd = env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let here = env::current_exe().ok()
        .and_then(|p| p.parent().map(|p| p.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));
    let solution_parent = a.solution.parent()
        .map(|p| p.to_path_buf()).unwrap_or_else(|| PathBuf::from("."));
    let candidates: Vec<PathBuf> = vec![
        cwd.clone(),                                        // running from repo root
        cwd.join(".."),
        here.join("..").join(".."),                         // runners/<lang>/<binary>
        here.join("..").join("..").join(".."),              // runners/<lang>/target/release/runner
        here.join("..").join("..").join("..").join(".."),   // runners/rust/target/release/runner
        solution_parent.join("..").join(".."),              // tasks/001-.../solution
    ];
    for root in candidates {
        let cand = root.join("tasks").join(&a.task).join("inputs");
        if cand.exists() { return Ok(cand); }
    }
    Err(format!("cannot locate cases root for task {}; pass --cases", a.task))
}

fn iso_utc_now() -> String {
    let now = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default();
    let secs = now.as_secs() as i64;
    let (y, mo, d, h, mi, s) = secs_to_ymdhms(secs);
    format!("{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z", y, mo, d, h, mi, s)
}

fn secs_to_ymdhms(secs: i64) -> (i32, u32, u32, u32, u32, u32) {
    let mut days = secs.div_euclid(86_400);
    let time = secs.rem_euclid(86_400);
    let h = (time / 3600) as u32;
    let mi = ((time % 3600) / 60) as u32;
    let s = (time % 60) as u32;
    let mut y: i32 = 1970;
    loop {
        let leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
        let dy = if leap { 366 } else { 365 };
        if days >= dy { days -= dy; y += 1; } else { break; }
    }
    let leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
    let mlen: [i64; 12] = [31, if leap {29} else {28}, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    let mut mo = 0u32;
    while (mo as usize) < 12 && days >= mlen[mo as usize] {
        days -= mlen[mo as usize]; mo += 1;
    }
    let mo = mo + 1;
    let d = (days + 1) as u32;
    (y, mo, d, h, mi, s)
}

fn main() {
    let args = match parse_args() {
        Ok(a) => a,
        Err(e) => { eprintln!("error: {}", e); std::process::exit(2); }
    };

    let solution_dir = match args.solution.canonicalize() {
        Ok(p) => p,
        Err(_) => { eprintln!("error: --solution path does not exist"); std::process::exit(2); }
    };
    let manifest_path = solution_dir.join("manifest.json");
    if !manifest_path.exists() {
        eprintln!("error: {:?} not found", manifest_path); std::process::exit(2);
    }
    let manifest_str = match fs::read_to_string(&manifest_path) {
        Ok(s) => s,
        Err(e) => { eprintln!("error: read manifest.json: {}", e); std::process::exit(2); }
    };
    let manifest = match parse_json(&manifest_str) {
        Ok(j) => j,
        Err(e) => { eprintln!("error: parse manifest.json: {}", e); std::process::exit(2); }
    };

    let cases_root = match resolve_cases_root(&args) {
        Ok(p) => p, Err(e) => { eprintln!("error: {}", e); std::process::exit(2); }
    };
    let repo_root = cases_root.parent().and_then(|p| p.parent())
        .and_then(|p| p.parent())
        .map(|p| p.to_path_buf())
        .unwrap_or_else(|| PathBuf::from("."));
    let engine = match ValidatorEngine::load_for_task(&args.task, &repo_root) {
        Ok(e) => e,
        Err(e) => { eprintln!("error: load validator.json: {}", e); std::process::exit(2); }
    };
    let mut case_dirs: Vec<PathBuf> = Vec::new();
    if let Ok(rd) = fs::read_dir(&cases_root) {
        for entry in rd.flatten() {
            if entry.file_type().map(|t| t.is_dir()).unwrap_or(false) {
                case_dirs.push(entry.path());
            }
        }
    }
    case_dirs.sort();
    if !args.cases_filter.is_empty() {
        case_dirs.retain(|p| {
            args.cases_filter.iter().any(|f|
                p.file_name().map(|n| n.to_string_lossy() == *f.as_str()).unwrap_or(false))
        });
    }
    if case_dirs.is_empty() {
        eprintln!("error: no cases under {:?}", cases_root);
        std::process::exit(2);
    }

    let work_root = args.work_dir.clone()
        .unwrap_or_else(|| env::temp_dir().join(format!("ai-minitask-rs-{}", uuid_hex())));
    if let Err(e) = fs::create_dir_all(&work_root) {
        eprintln!("error: mkdir work-dir {:?}: {}", work_root, e);
        std::process::exit(2);
    }

    let started_at = iso_utc_now();
    let started_mono = Instant::now();

    let (setup_elapsed, setup_err) = run_setup(&solution_dir, &manifest);
    if let Some(e) = &setup_err {
        eprintln!("warning: setup script failed: {}", e);
    }

    let mut results: Vec<CaseEval> = Vec::new();
    for case_dir in &case_dirs {
        clean_caches(&cases_root);
        if args.verbose {
            eprintln!("[runner] evaluating case={}",
                      case_dir.file_name().unwrap().to_string_lossy());
        }
        let r = evaluate_case(&solution_dir, &manifest, case_dir, &work_root, &engine);
        if args.verbose {
            eprintln!("[runner]   pass={} grade={} elapsed={:.1}s",
                      r.pass_, r.grade, r.elapsed_seconds);
        }
        results.push(r);
    }

    let finished_at = iso_utc_now();
    let total_elapsed = started_mono.elapsed().as_secs_f64();
    let summary = aggregate(&results, &manifest);

    let report = jobj([
        ("schemaVersion", jstr(REPORT_SCHEMA_VERSION)),
        ("task", jstr(&args.task)),
        ("runner", jobj([
            ("language", jstr("rust")),
            ("version", jstr(RUNNER_VERSION)),
            ("implementation",
             jstr(&env::current_exe().map(|p| p.to_string_lossy().to_string())
                  .unwrap_or_else(|_| "runner".to_string()))),
        ])),
        ("solution", jobj([
            ("path", jstr(&solution_dir.to_string_lossy())),
            ("language", manifest.get("language").cloned().unwrap_or(Json::Null)),
            ("entrypoint", manifest.get("entrypoint").cloned().unwrap_or(Json::Null)),
            ("entrypointWin", manifest.get("entrypointWin").cloned().unwrap_or(Json::Null)),
            ("manifestRaw", manifest.clone()),
        ])),
        ("startedAt", jstr(&started_at)),
        ("finishedAt", jstr(&finished_at)),
        ("totalElapsedSeconds", jnum_f(round1(total_elapsed))),
        ("setupElapsedSeconds", jnum_f(round1(setup_elapsed))),
        ("cases", jarr(results.iter().map(case_to_json))),
        ("summary", summary.clone()),
    ]);

    let report_str = json_to_pretty_string(&report);
    let mut f = match fs::File::create(&args.report) {
        Ok(f) => f,
        Err(e) => { eprintln!("error: create report {:?}: {}", args.report, e); std::process::exit(1); }
    };
    if let Err(e) = f.write_all(report_str.as_bytes()) {
        eprintln!("error: write report: {}", e); std::process::exit(1);
    }

    let final_grade = summary.get("finalGrade").and_then(Json::as_string)
        .unwrap_or("?").to_string();
    let final_score = summary.get("finalScore").and_then(Json::as_number);
    let fail_msg = summary.get("failMessage").and_then(Json::as_string).unwrap_or("").to_string();
    let bonus = summary.get("unfamiliarLanguageBonus")
        .and_then(Json::as_number).unwrap_or(0.0) as i64;

    println!();
    println!("AI MiniTask · Rust Runner v{}", RUNNER_VERSION);
    println!("Task        : {}", args.task);
    println!("Solution    : {}", solution_dir.to_string_lossy());
    let case_names: Vec<String> = case_dirs.iter()
        .map(|p| p.file_name().unwrap().to_string_lossy().to_string())
        .collect();
    println!("Cases       : {:?}", case_names);
    println!("Final grade : {}", final_grade);
    if let Some(score) = final_score {
        let note = if bonus > 0 {
            format!(" (+{} unfamiliar-language bonus)", bonus)
        } else { String::new() };
        println!("Final score : {}{}", score as i64, note);
    } else {
        println!("Result      : {}", fail_msg);
    }
    println!("Report      : {}",
             args.report.canonicalize().unwrap_or(args.report.clone()).to_string_lossy());
    println!();

    if !args.keep_output && args.work_dir.is_none() {
        let _ = fs::remove_dir_all(&work_root);
    }

    std::process::exit(if final_grade == "FAIL" { 1 } else { 0 });
}
