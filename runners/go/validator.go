// AI MiniTask · Go validator engine
//
// Drives per-task validation from tasks/<task-id>/validator.json.
// validator.json is **required**; if absent/malformed, runner exits with
// RUNNER_INTERNAL_ERROR. No hardcoded PNG/DXF fallback exists after Batch C.
package main

import (
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

// ValidatorEngine wraps the parsed validator.json. A nil config means use
// the parsed validator.json. Required; load fails if file absent.
type ValidatorEngine struct {
	config map[string]any
}

func LoadValidatorEngine(taskID, repoRoot string) (*ValidatorEngine, error) {
	path := filepath.Join(repoRoot, "tasks", taskID, "validator.json")
	if _, err := os.Stat(path); err != nil {
		return nil, fmt.Errorf("validator.json missing for task %q at %s", taskID, path)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("read validator.json: %w", err)
	}
	var cfg map[string]any
	if err := json.Unmarshal(stripBOM(raw), &cfg); err != nil {
		return nil, fmt.Errorf("parse validator.json: %w", err)
	}
	if cfg == nil {
		return nil, fmt.Errorf("validator.json must be a JSON object, got null")
	}
	required := []string{"inputs", "outputFiles", "outputCount", "outputManifest"}
	var missing []string
	for _, k := range required {
		if _, ok := cfg[k]; !ok {
			missing = append(missing, k)
		}
	}
	if len(missing) > 0 {
		return nil, fmt.Errorf("validator.json missing required top-level keys: %v", missing)
	}
	return &ValidatorEngine{config: cfg}, nil
}

// ----- Input args -----

func (e *ValidatorEngine) BuildInputArgs(caseDir string) []string {
	inputs, _ := e.config["inputs"].(map[string]any)
	files, _ := inputs["files"].([]any)
	var out []string
	for _, f := range files {
		m, _ := f.(map[string]any)
		flag, _ := m["flag"].(string)
		name, _ := m["name"].(string)
		out = append(out, flag, filepath.Join(caseDir, name))
	}
	return out
}

// InputFileNames returns the declared input fixture file names
// (per validator.json inputs.files), in declared order.
func (e *ValidatorEngine) InputFileNames() []string {
	inputs, _ := e.config["inputs"].(map[string]any)
	files, _ := inputs["files"].([]any)
	var out []string
	for _, f := range files {
		m, _ := f.(map[string]any)
		name, _ := m["name"].(string)
		out = append(out, name)
	}
	return out
}

// InputFilePaths returns the absolute input fixture paths under caseDir,
// one per declared inputs.files entry, in declared order.
func (e *ValidatorEngine) InputFilePaths(caseDir string) []string {
	names := e.InputFileNames()
	out := make([]string, 0, len(names))
	for _, n := range names {
		out = append(out, filepath.Join(caseDir, n))
	}
	return out
}

func (e *ValidatorEngine) OutputDirFlag() string {
	inputs, _ := e.config["inputs"].(map[string]any)
	if v, ok := inputs["outputDirFlag"].(string); ok {
		return v
	}
	return "--output-dir"
}

// ----- Count -----

// DeriveExpectedCount returns (count, errMessage). count is valid only when errMessage is empty.
func (e *ValidatorEngine) DeriveExpectedCount(expected map[string]any, caseDir string) (int64, string) {
	cc, _ := e.config["outputCount"].(map[string]any)
	fromExpected, _ := cc["fromExpected"].(string)
	if v, ok := expected[fromExpected].(float64); ok {
		return int64(v), ""
	}
	fb, ok := cc["fallbackFromInputFile"].(map[string]any)
	if !ok {
		return 0, fmt.Sprintf("expected.%s is null and no fallback configured", fromExpected)
	}
	fbFile, _ := fb["file"].(string)
	fbPathAny, _ := fb["countPath"].([]any)
	endpointType, _ := fb["endpointType"].(string)
	if endpointType == "" {
		endpointType = "any"
	}

	raw, err := os.ReadFile(filepath.Join(caseDir, fbFile))
	if err != nil {
		return 0, fmt.Sprintf("could not read %s: %v", fbFile, err)
	}
	var data any
	if err := json.Unmarshal(stripBOM(raw), &data); err != nil {
		return 0, fmt.Sprintf("could not parse %s: %v", fbFile, err)
	}

	path := make([]string, 0, len(fbPathAny))
	for i, p := range fbPathAny {
		s, ok := p.(string)
		if !ok {
			return 0, fmt.Sprintf(
				"validator.json fallbackFromInputFile.countPath[%d] must be a string, got %T",
				i, p)
		}
		path = append(path, s)
	}
	return countByJSONPath(data, path, endpointType), ""
}

func countByJSONPath(node any, path []string, endpointType string) int64 {
	nodes := []any{node}
	for _, step := range path {
		var next []any
		if step == "*" {
			for _, n := range nodes {
				if arr, ok := n.([]any); ok {
					next = append(next, arr...)
				}
			}
		} else {
			for _, n := range nodes {
				if m, ok := n.(map[string]any); ok {
					if v, present := m[step]; present {
						next = append(next, v)
					}
				}
			}
		}
		nodes = next
	}
	switch endpointType {
	case "object":
		var c int64
		for _, n := range nodes {
			if _, ok := n.(map[string]any); ok {
				c++
			}
		}
		return c
	case "array":
		var c int64
		for _, n := range nodes {
			if _, ok := n.([]any); ok {
				c++
			}
		}
		return c
	default:
		return int64(len(nodes))
	}
}

// ----- Output files -----

func (e *ValidatorEngine) OutputExtension() string {
	of, _ := e.config["outputFiles"].(map[string]any)
	s, _ := of["extension"].(string)
	return s
}

// ExpectedDimensions reads validator.json outputFiles.fixedDimensions.
// (0, 0) signals "skip dimension check" (parser='fixed' or no fixedDimensions set).
func (e *ValidatorEngine) ExpectedDimensions() (uint32, uint32) {
	of, _ := e.config["outputFiles"].(map[string]any)
	dim, _ := of["fixedDimensions"].([]any)
	if len(dim) >= 2 {
		w, _ := dim[0].(float64)
		h, _ := dim[1].(float64)
		return uint32(w), uint32(h)
	}
	return 0, 0
}

func (e *ValidatorEngine) ListOutputFiles(tsDir string) []string {
	ext := strings.ToLower(e.OutputExtension())
	entries, _ := os.ReadDir(tsDir)
	var files []string
	for _, f := range entries {
		if !f.IsDir() && strings.EqualFold(filepath.Ext(f.Name()), ext) {
			files = append(files, filepath.Join(tsDir, f.Name()))
		}
	}
	sort.Strings(files)
	return files
}

// CheckOutputFile returns (width, height, errMessage). Dimensions (0, 0) mean
// the parser doesn't apply and the caller should skip the dimension comparison.
func (e *ValidatorEngine) CheckOutputFile(path string) (uint32, uint32, string) {
	of, _ := e.config["outputFiles"].(map[string]any)

	// Magic check
	if magicHex, ok := of["magicHex"].(string); ok && magicHex != "" {
		offset := 0
		if v, ok := of["magicOffset"].(float64); ok {
			offset = int(v)
		}
		expectedBytes, err := hex.DecodeString(magicHex)
		if err != nil {
			return 0, 0, fmt.Sprintf("validator magicHex invalid: %v", err)
		}
		f, err := os.Open(path)
		if err != nil {
			return 0, 0, err.Error()
		}
		if _, err := f.Seek(int64(offset), io.SeekStart); err != nil {
			f.Close()
			return 0, 0, err.Error()
		}
		got := make([]byte, len(expectedBytes))
		_, err = io.ReadFull(f, got)
		f.Close()
		if err != nil {
			return 0, 0, fmt.Sprintf("short read for magic: %v", err)
		}
		for i := range got {
			if got[i] != expectedBytes[i] {
				return 0, 0, "bad magic bytes"
			}
		}
	}

	parser, _ := of["dimensionParser"].(string)
	if parser == "" || parser == "fixed" {
		return 0, 0, ""
	}
	if parser == "png-ihdr" {
		w, h, err := readPNGDimensions(path)
		if err != nil {
			return 0, 0, err.Error()
		}
		return w, h, ""
	}
	return 0, 0, fmt.Sprintf("unknown dimensionParser: %q", parser)
}

// ----- Manifest -----

func (e *ValidatorEngine) ManifestFilename() string {
	om, _ := e.config["outputManifest"].(map[string]any)
	if v, ok := om["filename"].(string); ok && v != "" {
		return v
	}
	return "output.json"
}

func (e *ValidatorEngine) ValidateManifestSchema(manifest any) []string {
	om, _ := e.config["outputManifest"].(map[string]any)
	fields, _ := om["requiredFields"].([]any)
	var violations []string
	for _, f := range fields {
		m, _ := f.(map[string]any)
		path, _ := m["path"].(string)
		typeExpr, _ := m["type"].(string)
		optional := false
		if v, ok := m["optional"].(bool); ok {
			optional = v
		}
		checkPath(manifest, path, typeExpr, optional, &violations)
	}
	return violations
}

func manifestAsMap(v any) map[string]any {
	m, _ := v.(map[string]any)
	return m
}

func checkPath(root any, pathExpr, typeExpr string, optional bool, violations *[]string) {
	segs := parsePathSegments(pathExpr)
	visitPath(root, segs, typeExpr, optional, "$", violations)
}

func parsePathSegments(p string) []string {
	parts := strings.Split(p, ".")
	var out []string
	for _, part := range parts {
		cur := part
		for {
			i := strings.Index(cur, "[")
			if i < 0 {
				break
			}
			head := cur[:i]
			if head != "" {
				out = append(out, head)
			}
			j := strings.Index(cur, "]")
			out = append(out, "*")
			cur = cur[j+1:]
		}
		if cur != "" {
			out = append(out, cur)
		}
	}
	return out
}

func visitPath(node any, segs []string, typeExpr string, optional bool,
	crumb string, violations *[]string) {
	if len(segs) == 0 {
		if node == nil && typeOptionIncludes(typeExpr, "null") {
			return
		}
		if !matchesType(node, typeExpr) {
			if !(optional && node == nil) {
				*violations = append(*violations,
					fmt.Sprintf("%s: expected %s, got %s", crumb, typeExpr, jsonType(node)))
			}
		}
		return
	}
	seg, rest := segs[0], segs[1:]
	if seg == "*" {
		arr, ok := node.([]any)
		if !ok {
			if !optional {
				*violations = append(*violations,
					fmt.Sprintf("%s: expected array, got %s", crumb, jsonType(node)))
			}
			return
		}
		for i, item := range arr {
			visitPath(item, rest, typeExpr, optional,
				fmt.Sprintf("%s[%d]", crumb, i), violations)
		}
		return
	}
	m, ok := node.(map[string]any)
	if !ok {
		*violations = append(*violations,
			fmt.Sprintf("%s: expected object, got %s", crumb, jsonType(node)))
		return
	}
	v, present := m[seg]
	if !present {
		if !optional {
			*violations = append(*violations, fmt.Sprintf("%s.%s: missing", crumb, seg))
		}
		return
	}
	visitPath(v, rest, typeExpr, optional, crumb+"."+seg, violations)
}

func typeOptionIncludes(t, target string) bool {
	for _, opt := range strings.Split(t, "|") {
		if strings.TrimSpace(opt) == target {
			return true
		}
	}
	return false
}

func matchesType(v any, t string) bool {
	for _, opt := range strings.Split(t, "|") {
		opt = strings.TrimSpace(opt)
		switch opt {
		case "object":
			if _, ok := v.(map[string]any); ok {
				return true
			}
		case "array":
			if _, ok := v.([]any); ok {
				return true
			}
		case "string":
			if _, ok := v.(string); ok {
				return true
			}
		case "boolean":
			if _, ok := v.(bool); ok {
				return true
			}
		case "null":
			if v == nil {
				return true
			}
		case "integer":
			if n, ok := v.(float64); ok && n == float64(int64(n)) {
				return true
			}
		case "number":
			if _, ok := v.(float64); ok {
				return true
			}
		}
	}
	return false
}

func jsonType(v any) string {
	if v == nil {
		return "null"
	}
	switch v.(type) {
	case bool:
		return "boolean"
	case float64:
		return "number"
	case string:
		return "string"
	case []any:
		return "array"
	case map[string]any:
		return "object"
	}
	return fmt.Sprintf("%T", v)
}

// ----- Counters -----

// ValidateCounters returns (ok, message, actualSucceeded, actualFailed).
func (e *ValidatorEngine) ValidateCounters(manifest any, expectedCount int64) (bool, string, int64, int64) {
	md, _ := manifestAsMap(manifest)["metadata"].(map[string]any)
	actualSucceededF, _ := md["succeeded"].(float64)
	actualFailedF, _ := md["failed"].(float64)
	actualSucceeded := int64(actualSucceededF)
	actualFailed := int64(actualFailedF)

	om, _ := e.config["outputManifest"].(map[string]any)
	rules, _ := om["countersMatch"].([]any)
	for _, r := range rules {
		rm, _ := r.(map[string]any)
		path, _ := rm["path"].(string)
		actual := navigateJSONPath(manifest, path)
		expectedVal := rm["equals"]
		if s, ok := expectedVal.(string); ok && s == "{expectedCount}" {
			expectedVal = float64(expectedCount)
		}
		if !jsonValuesEqual(actual, expectedVal) {
			return false, fmt.Sprintf("output.json %s=%s, expected %s",
				path, fmtJSONValue(actual), fmtJSONValue(expectedVal)),
				actualSucceeded, actualFailed
		}
	}
	return true, "", actualSucceeded, actualFailed
}

// fmtJSONValue renders a JSON value to a stable string for use in error
// messages. Whole-number floats render as integer (so 8.0 → "8") to keep
// the format identical across 5 runners (Go/Java/C++/Rust uniformly use
// float64 for JSON numbers; Python's native int distinction is normalized
// away by the same rule in runner.py).
func fmtJSONValue(v any) string {
	switch x := v.(type) {
	case nil:
		return "null"
	case bool:
		if x {
			return "true"
		}
		return "false"
	case float64:
		if !math.IsNaN(x) && !math.IsInf(x, 0) && x == math.Floor(x) && math.Abs(x) < 1e17 {
			return strconv.FormatInt(int64(x), 10)
		}
		return strconv.FormatFloat(x, 'g', -1, 64)
	case int64:
		return strconv.FormatInt(x, 10)
	case int:
		return strconv.Itoa(x)
	case string:
		return x
	}
	return fmt.Sprintf("%v", v)
}

func navigateJSONPath(root any, path string) any {
	node := root
	for _, seg := range strings.Split(path, ".") {
		m, ok := node.(map[string]any)
		if !ok {
			return nil
		}
		v, present := m[seg]
		if !present {
			return nil
		}
		node = v
	}
	return node
}

func jsonValuesEqual(a, b any) bool {
	// Normalize numeric types (JSON numbers come back as float64 in Go).
	if af, ok := a.(float64); ok {
		if bf, ok := b.(float64); ok {
			return af == bf
		}
		if bi, ok := b.(int); ok {
			return af == float64(bi)
		}
	}
	return a == b
}

// ----- Error code mapping -----

func (e *ValidatorEngine) ErrorCode(kind string) string {
	defaults := map[string]string{
		"format":     "PNG_FILE_UNREADABLE",
		"dimensions": "PNG_DIMENSION_MISMATCH",
		"count":      "PNG_COUNT_MISMATCH",
		"missing":    "OUTPUT_JSON_MISSING",
		"parseError": "OUTPUT_JSON_PARSE_ERROR",
		"schema":     "OUTPUT_JSON_SCHEMA_VIOLATION",
		"counters":   "MANIFEST_COUNTERS_MISMATCH",
	}
	pickStr := func(m map[string]any, key, fallback string) string {
		if v, ok := m[key].(string); ok && v != "" {
			return v
		}
		return fallback
	}
	of, _ := e.config["outputFiles"].(map[string]any)
	oc, _ := e.config["outputCount"].(map[string]any)
	om, _ := e.config["outputManifest"].(map[string]any)
	switch kind {
	case "format":
		return pickStr(of, "errorOnFormat", defaults["format"])
	case "dimensions":
		return pickStr(of, "errorOnDimensions", defaults["dimensions"])
	case "count":
		return pickStr(oc, "errorOnMismatch", defaults["count"])
	case "missing":
		return pickStr(om, "errorOnMissing", defaults["missing"])
	case "parseError":
		return pickStr(om, "errorOnParseError", defaults["parseError"])
	case "schema":
		return pickStr(om, "errorOnSchemaViolation", defaults["schema"])
	case "counters":
		return pickStr(om, "errorOnCounters", defaults["counters"])
	}
	return defaults[kind]
}
