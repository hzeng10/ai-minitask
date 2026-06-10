// AI MiniTask · Go Runner
//
// Single-binary, zero third-party deps (std-only), Go 1.21+.
// Equivalent in behavior to runners/python/runner.py.
// Spec: see ../../docs/runner-design.md and ../../docs/grading.md.
package main

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"time"
)

// KV is a single key-value pair used to build insertion-ordered JSON objects.
type KV struct {
	K string
	V any
}

// OM is an ordered map: a slice of KV pairs whose MarshalJSON preserves
// insertion order. Use this in place of map[string]any wherever the output
// JSON must match the spec field order (see docs/runner-design.md §C).
type OM []KV

// stripBOM returns b without a leading UTF-8 byte-order mark (\xEF\xBB\xBF).
// Windows IDEs often save files with a BOM by default and Go's encoding/json
// does not auto-strip it, leading to "invalid character" errors. Call this
// helper before json.Unmarshal on any file content read from disk.
func stripBOM(b []byte) []byte {
	if len(b) >= 3 && b[0] == 0xEF && b[1] == 0xBB && b[2] == 0xBF {
		return b[3:]
	}
	return b
}

// MarshalJSON emits a JSON object with keys in insertion order.
// Nested values are still passed through json.Marshal, so nested OM values
// also preserve order. json.MarshalIndent re-indents the compact output.
func (o OM) MarshalJSON() ([]byte, error) {
	var buf bytes.Buffer
	buf.WriteByte('{')
	for i, kv := range o {
		if i > 0 {
			buf.WriteByte(',')
		}
		k, err := json.Marshal(kv.K)
		if err != nil {
			return nil, err
		}
		buf.Write(k)
		buf.WriteByte(':')
		v, err := json.Marshal(kv.V)
		if err != nil {
			return nil, err
		}
		buf.Write(v)
	}
	buf.WriteByte('}')
	return buf.Bytes(), nil
}

const (
	runnerVersion        = "1.0.0"
	reportSchemaVersion  = "1.0.0"
	failMessageCN        = "本次考题不通过，请继续加强练习！加油！"
	setupTimeoutSec      = 600
	stdtailBytes         = 4096
)

var gradeOrder = []string{"S", "A", "B", "C", "D", "FAIL"}

func gradeRank(g string) int {
	for i, x := range gradeOrder {
		if x == g {
			return i
		}
	}
	return 99
}

func rankGrade(i int) string {
	if i >= 0 && i < len(gradeOrder) {
		return gradeOrder[i]
	}
	return "FAIL"
}

func baseScore(g string) any {
	switch g {
	case "S":
		return int64(100)
	case "A":
		return int64(90)
	case "B":
		return int64(80)
	case "C":
		return int64(70)
	case "D":
		return int64(60)
	}
	return nil
}

func gradeFromElapsed(seconds float64, thresholds map[string]float64) string {
	for _, letter := range []string{"S", "A", "B", "C", "D"} {
		if t, ok := thresholds[letter]; ok && seconds < t {
			return letter
		}
	}
	return "FAIL"
}

func isWindows() bool { return runtime.GOOS == "windows" }

func buildCmd(language, solutionDir, entrypoint string) ([]string, error) {
	epAbs := filepath.Join(solutionDir, entrypoint)
	switch strings.ToLower(language) {
	case "python", "python3":
		return []string{"python3", epAbs}, nil
	case "node":
		return []string{"node", epAbs}, nil
	case "java-jar":
		return []string{"java", "-jar", epAbs}, nil
	case "java":
		cp := filepath.Join(solutionDir, "build")
		return []string{"java", "-cp", cp, entrypoint}, nil
	case "go", "cpp", "binary", "rust":
		return []string{epAbs}, nil
	case "shell":
		if isWindows() {
			return []string{"cmd", "/c", epAbs}, nil
		}
		return []string{"bash", epAbs}, nil
	}
	return nil, fmt.Errorf("unknown manifest.language: %s", language)
}

func randHex(n int) string {
	b := make([]byte, n)
	rand.Read(b)
	return hex.EncodeToString(b)
}

// ---------- case evaluation ----------

type caseEval struct {
	caseName       string
	caseDir        string
	inputFiles     []string // absolute input fixture paths (validator inputs.files-driven)
	expected       map[string]any // parsed expected.json (for value extraction)
	expectedRaw    json.RawMessage // raw bytes of expected.json (for byte-faithful echo)
	sub            subResult
	outputLayout   any // OM or nil
	checks         any // OM or nil
	pass           bool
	grade          string
	elapsedSeconds float64
	errorJSON      any // OM or nil
}

func failResult(caseName, caseDir string, inputFiles []string, expected map[string]any, expectedRaw json.RawMessage,
	sub subResult, outputLayout any,
	category, message string, context any, elapsed float64) caseEval {
	return caseEval{
		caseName: caseName, caseDir: caseDir, inputFiles: inputFiles,
		expected: expected, expectedRaw: expectedRaw,
		sub: sub, outputLayout: outputLayout, checks: nil,
		pass: false, grade: "FAIL", elapsedSeconds: elapsed,
		errorJSON: OM{
			{"category", category},
			{"message", message},
			{"context", context},
		},
	}
}

func evaluateCase(solutionDir string, manifest map[string]any,
	caseDir, workRoot string, engine *ValidatorEngine) caseEval {

	caseName := filepath.Base(caseDir)
	inputFiles := engine.InputFilePaths(caseDir)
	expectedPath := filepath.Join(caseDir, "expected.json")

	emptySub := subResult{cmd: []string{}, cwd: solutionDir, exitCode: -1}

	// Required fixtures are validator-driven: every declared input file + expected.json.
	requiredNames := append(engine.InputFileNames(), "expected.json")
	var missingFixtures []string
	for _, n := range requiredNames {
		if _, err := os.Stat(filepath.Join(caseDir, n)); err != nil {
			missingFixtures = append(missingFixtures, n)
		}
	}
	if len(missingFixtures) > 0 {
		return failResult(caseName, caseDir, inputFiles, nil, nil, emptySub, nil,
			"RUNNER_INTERNAL_ERROR",
			fmt.Sprintf("missing fixture(s) under %s: %s", caseDir, strings.Join(missingFixtures, ", ")),
			OM{{"caseDir", caseDir}}, 0)
	}

	expectedRaw, err := os.ReadFile(expectedPath)
	if err != nil {
		return failResult(caseName, caseDir, inputFiles, nil, nil, emptySub, nil,
			"RUNNER_INTERNAL_ERROR", err.Error(), nil, 0)
	}
	// Strip BOM at the source so both downstream Unmarshal AND the
	// json.RawMessage echo in report.json are well-formed JSON.
	expectedRaw = stripBOM(expectedRaw)
	var expected map[string]any
	if err := json.Unmarshal(expectedRaw, &expected); err != nil {
		return failResult(caseName, caseDir, inputFiles, nil, nil, emptySub, nil,
			"RUNNER_INTERNAL_ERROR", "parse expected.json: "+err.Error(), nil, 0)
	}

	tObj, ok := expected["gradeThresholds"].(map[string]any)
	if !ok {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, emptySub, nil,
			"RUNNER_INTERNAL_ERROR",
			"expected.json missing 'gradeThresholds' object",
			OM{{"expectedPath", expectedPath}}, 0)
	}
	thresholds := map[string]float64{}
	var missing []string
	for _, k := range []string{"S", "A", "B", "C", "D"} {
		v, present := tObj[k]
		n, isNum := v.(float64)
		if !present || !isNum {
			missing = append(missing, k)
			continue
		}
		thresholds[k] = n
	}
	if len(missing) > 0 {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, emptySub, nil,
			"RUNNER_INTERNAL_ERROR",
			fmt.Sprintf("expected.json gradeThresholds missing keys: %v", missing),
			OM{{"missing", missing}, {"expectedPath", expectedPath}}, 0)
	}
	hardTimeoutSec := 600.0
	if n, ok := expected["hardTimeoutSec"].(float64); ok {
		hardTimeoutSec = n
	}
	expectedW, expectedH := engine.ExpectedDimensions()

	expectedCount, countErr := engine.DeriveExpectedCount(expected, caseDir)
	if countErr != "" {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, emptySub, nil,
			"RUNNER_INTERNAL_ERROR",
			"could not derive expected output count: "+countErr,
			OM{{"caseDir", caseDir}, {"error", countErr}}, 0)
	}

	// command
	entrypointKey := "entrypoint"
	if isWindows() {
		entrypointKey = "entrypointWin"
	}
	var entrypoint string
	if v, ok := manifest[entrypointKey].(string); ok {
		entrypoint = v
	} else if v, ok := manifest["entrypoint"].(string); ok {
		entrypoint = v
	} else {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, emptySub, nil,
			"RUNNER_INTERNAL_ERROR", "manifest.entrypoint required", nil, 0)
	}
	language, _ := manifest["language"].(string)
	if language == "" {
		language = "binary"
	}
	cmd, err := buildCmd(language, solutionDir, entrypoint)
	if err != nil {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, emptySub, nil,
			"RUNNER_INTERNAL_ERROR", err.Error(), nil, 0)
	}

	caseOut := filepath.Join(workRoot, randHex(8))
	os.MkdirAll(caseOut, 0o755)
	caseOutAbs, _ := filepath.Abs(caseOut)
	cmd = append(cmd, engine.BuildInputArgs(caseDir)...)
	cmd = append(cmd, engine.OutputDirFlag(), caseOutAbs)
	if args, ok := manifest["args"].([]any); ok {
		for _, a := range args {
			if s, ok := a.(string); ok {
				cmd = append(cmd, s)
			}
		}
	}

	envExtra := map[string]string{}
	if env, ok := manifest["env"].(map[string]any); ok {
		for k, v := range env {
			if s, ok := v.(string); ok {
				envExtra[k] = s
			}
		}
	}
	envExtra["DXF2PNG_CACHE_DIR"] = caseOutAbs

	sub := runSubprocess(cmd, solutionDir, envExtra,
		time.Duration(hardTimeoutSec*1000)*time.Millisecond)
	elapsed := sub.elapsedSeconds

	if sub.spawnFailed {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, nil,
			"SUBPROCESS_SPAWN_FAILED",
			"failed to spawn subprocess: "+sub.spawnError,
			OM{{"spawnError", sub.spawnError}, {"cmd", sub.cmd}}, elapsed)
	}
	if sub.timedOut {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, nil,
			"SUBPROCESS_TIMEOUT",
			fmt.Sprintf("exceeded %.0fs hard timeout", hardTimeoutSec),
			OM{{"hardTimeoutSec", hardTimeoutSec}}, elapsed)
	}
	if sub.exitCode != 0 {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, nil,
			"SUBPROCESS_NONZERO_EXIT",
			fmt.Sprintf("exit code %d", sub.exitCode),
			OM{{"exitCode", sub.exitCode}}, elapsed)
	}

	// locate timestamp subdir
	var subdirs []string
	caseOutEntries, _ := os.ReadDir(caseOut)
	for _, e := range caseOutEntries {
		if e.IsDir() {
			subdirs = append(subdirs, filepath.Join(caseOut, e.Name()))
		}
	}
	var subdirName any = nil
	if len(subdirs) == 1 {
		subdirName = filepath.Base(subdirs[0])
	}
	outputLayout := OM{
		{"outputDir", caseOutAbs},
		{"subdirCount", len(subdirs)},
		{"timestampSubdir", subdirName},
	}
	if len(subdirs) == 0 {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			"OUTPUT_DIR_MISSING",
			"no subdir was created under --output-dir; expected exactly 1",
			OM{{"subdirCount", 0}}, elapsed)
	}
	if len(subdirs) != 1 {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			"OUTPUT_DIR_TOO_MANY_SUBDIRS",
			fmt.Sprintf("expected exactly 1 subdir under --output-dir, found %d", len(subdirs)),
			OM{{"subdirCount", len(subdirs)}}, elapsed)
	}
	tsDir := subdirs[0]

	// output.json — name driven by engine
	outJSONPath := filepath.Join(tsDir, engine.ManifestFilename())
	if _, err := os.Stat(outJSONPath); err != nil {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			engine.ErrorCode("missing"),
			engine.ManifestFilename()+" not found in timestamp subdir",
			OM{{"timestampSubdir", filepath.Base(tsDir)}}, elapsed)
	}
	outRaw, err := os.ReadFile(outJSONPath)
	if err != nil {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			engine.ErrorCode("parseError"), "read failed: "+err.Error(),
			OM{{"err", err.Error()}}, elapsed)
	}
	var outManifest map[string]any
	if err := json.Unmarshal(stripBOM(outRaw), &outManifest); err != nil {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			engine.ErrorCode("parseError"), "malformed JSON: "+err.Error(),
			OM{{"parseError", err.Error()}}, elapsed)
	}
	violations := engine.ValidateManifestSchema(outManifest)
	if len(violations) > 0 {
		head := violations
		if len(head) > 10 {
			head = head[:10]
		}
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			engine.ErrorCode("schema"),
			fmt.Sprintf("%d field violation(s)", len(violations)),
			OM{{"violations", head}}, elapsed)
	}

	// Output file count
	pngFiles := engine.ListOutputFiles(tsDir)
	if int64(len(pngFiles)) != expectedCount {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			engine.ErrorCode("count"),
			fmt.Sprintf("output file count %d != expected %d", len(pngFiles), expectedCount),
			OM{{"actual", len(pngFiles)}, {"expected", expectedCount}}, elapsed)
	}

	// Per-file format + dimensions
	skipDimCheck := expectedW == 0 && expectedH == 0
	var pngDetails []OM
	for _, p := range pngFiles {
		name := filepath.Base(p)
		w, h, ferr := engine.CheckOutputFile(p)
		if ferr != "" {
			return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
				engine.ErrorCode("format"),
				fmt.Sprintf("%s: %s", name, ferr),
				OM{{"file", name}, {"error", ferr}}, elapsed)
		}
		ok := true
		if !skipDimCheck {
			ok = w == expectedW && h == expectedH
		}
		pngDetails = append(pngDetails, OM{
			{"file", name}, {"width", w}, {"height", h}, {"ok", ok},
		})
		if !ok {
			return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
				engine.ErrorCode("dimensions"),
				fmt.Sprintf("%s is %dx%d, expected %dx%d", name, w, h, expectedW, expectedH),
				OM{{"file", name}, {"actual", []uint32{w, h}}}, elapsed)
		}
	}

	// Manifest counters (engine-driven)
	countersOk, countersMsg, mdSucceeded, mdFailed := engine.ValidateCounters(outManifest, expectedCount)
	if !countersOk {
		return failResult(caseName, caseDir, inputFiles, expected, expectedRaw, sub, outputLayout,
			engine.ErrorCode("counters"), countersMsg,
			OM{
				{"succeeded", mdSucceeded},
				{"failed", mdFailed},
				{"expectedSucceeded", expectedCount},
			}, elapsed)
	}

	grade := gradeFromElapsed(elapsed, thresholds)
	checks := OM{
		{"exitCodeZero",    OM{{"ok", true}, {"actual", 0}, {"expected", 0}}},
		{"hasTimestampDir", OM{{"ok", true}, {"actual", 1}, {"expected", 1}}},
		{"hasOutputJson",   OM{{"ok", true}}},
		{"outputJsonValid", OM{{"ok", true}}},
		{"pngCount", OM{
			{"ok", true}, {"actual", len(pngFiles)}, {"expected", expectedCount},
		}},
		{"pngDimensions", OM{
			{"ok", true},
			{"expectedWidth", expectedW},
			{"expectedHeight", expectedH},
			{"details", pngDetails},
		}},
		{"manifestSucceeded", OM{
			{"ok", true}, {"actual", mdSucceeded}, {"expected", expectedCount},
		}},
		{"manifestFailed", OM{
			{"ok", true}, {"actual", mdFailed}, {"expected", 0},
		}},
	}

	return caseEval{
		caseName: caseName, caseDir: caseDir, inputFiles: inputFiles,
		expected: expected, expectedRaw: expectedRaw,
		sub:          sub,
		outputLayout: outputLayout,
		checks:       checks,
		pass:         true, grade: grade,
		elapsedSeconds: elapsed,
		errorJSON:      nil,
	}
}

// ---------- aggregate ----------

func aggregate(cases []caseEval, manifest map[string]any) OM {
	anyFail := false
	for _, c := range cases {
		if !c.pass {
			anyFail = true
			break
		}
	}
	var finalGrade string
	var firstFailReason string
	if anyFail {
		finalGrade = "FAIL"
		for _, c := range cases {
			if !c.pass {
				cat := "unknown"
				if om, ok := c.errorJSON.(OM); ok {
					for _, kv := range om {
						if kv.K == "category" {
							if s, ok2 := kv.V.(string); ok2 {
								cat = s
							}
							break
						}
					}
				}
				firstFailReason = c.caseName + " failed: " + cat
				break
			}
		}
	} else {
		worst := 0
		for _, c := range cases {
			if r := gradeRank(c.grade); r > worst {
				worst = r
			}
		}
		finalGrade = rankGrade(worst)
		firstFailReason = "worst grade across all cases"
	}

	unfamiliar := false
	if v, ok := manifest["unfamiliarLanguage"].(bool); ok {
		unfamiliar = v
	}

	var base any = nil
	var bonus int64 = 0
	var finalScore any = nil
	var failMsg any = nil
	if finalGrade == "FAIL" {
		failMsg = failMessageCN
	} else {
		base = baseScore(finalGrade)
		if unfamiliar {
			bonus = 20
		}
		if b, ok := base.(int64); ok {
			finalScore = b + bonus
		}
	}

	perCase := make([]string, len(cases))
	passed, failed := 0, 0
	for i, c := range cases {
		perCase[i] = c.grade
		if c.pass {
			passed++
		} else {
			failed++
		}
	}

	return OM{
		{"totalCases", len(cases)},
		{"passedCases", passed},
		{"failedCases", failed},
		{"perCaseGrades", perCase},
		{"finalGrade", finalGrade},
		{"finalGradeReason", firstFailReason},
		{"baseScore", base},
		{"unfamiliarLanguage", unfamiliar},
		{"unfamiliarLanguageBonus", bonus},
		{"finalScore", finalScore},
		{"failMessage", failMsg},
	}
}

// ---------- cache cleanup ----------

func cleanCaches(root string) {
	filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		if info.IsDir() {
			if info.Name() == "__pycache__" {
				os.RemoveAll(path)
				return filepath.SkipDir
			}
			return nil
		}
		name := info.Name()
		if strings.HasSuffix(name, ".cache") || strings.HasSuffix(name, ".dxf2png-cache-v2") {
			os.Remove(path)
		}
		return nil
	})
}

// ---------- setup ----------

func runSetup(solutionDir string, manifest map[string]any) (float64, string) {
	key := "setup"
	if isWindows() {
		key = "setupWin"
	}
	rel, _ := manifest[key].(string)
	if rel == "" {
		rel, _ = manifest["setup"].(string)
	}
	if rel == "" {
		return 0, ""
	}
	setupPath := filepath.Join(solutionDir, rel)
	if _, err := os.Stat(setupPath); err != nil {
		return 0, fmt.Sprintf("setup script declared but not found: %s", setupPath)
	}
	var cmd []string
	if isWindows() {
		ext := strings.ToLower(filepath.Ext(setupPath))
		switch ext {
		case ".cmd", ".bat":
			cmd = []string{"cmd", "/c", setupPath}
		case ".ps1":
			cmd = []string{"powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", setupPath}
		default:
			cmd = []string{"bash", setupPath}
		}
	} else {
		cmd = []string{"bash", setupPath}
	}
	setupTimeout := float64(setupTimeoutSec)
	if x, ok := manifest["setupTimeoutSec"].(float64); ok && x > 0 {
		setupTimeout = x
	}
	ctx, cancel := context.WithTimeout(context.Background(),
		time.Duration(setupTimeout*1000)*time.Millisecond)
	defer cancel()
	t0 := time.Now()
	c := exec.CommandContext(ctx, cmd[0], cmd[1:]...)
	c.Dir = solutionDir
	combined, err := c.CombinedOutput()
	elapsed := time.Since(t0).Seconds()
	if ctx.Err() == context.DeadlineExceeded {
		return elapsed, fmt.Sprintf("setup timed out (>%.0fs)", setupTimeout)
	}
	if err != nil {
		tail := string(combined)
		if len(tail) > 500 {
			tail = tail[len(tail)-500:]
		}
		return elapsed, fmt.Sprintf("setup failed: %v; output tail: %s", err, tail)
	}
	return elapsed, ""
}

// ---------- CLI + main ----------

type cliArgs struct {
	solution    string
	cases       string
	task        string
	caseFilter  []string
	report      string
	workDir     string
	keepOutput  bool
	verbose     bool
}

type stringSliceFlag []string

func (s *stringSliceFlag) String() string { return strings.Join(*s, ",") }
func (s *stringSliceFlag) Set(v string) error {
	*s = append(*s, v)
	return nil
}

func parseArgs() cliArgs {
	var a cliArgs
	var caseFilter stringSliceFlag
	flag.StringVar(&a.solution, "solution", "", "Candidate solution directory (required)")
	flag.StringVar(&a.cases, "cases", "", "Cases root dir (default: <repo>/tasks/<task>/inputs)")
	flag.StringVar(&a.task, "task", "001-dxf-region-export", "Task ID")
	flag.Var(&caseFilter, "case", "Restrict to a specific case name (repeatable)")
	flag.StringVar(&a.report, "report", "report.json", "Output report path")
	flag.StringVar(&a.workDir, "work-dir", "", "Root for isolated --output-dir per case")
	flag.BoolVar(&a.keepOutput, "keep-output", false, "Keep candidate output after evaluation")
	flag.BoolVar(&a.verbose, "verbose", false, "Verbose logging")
	flag.Parse()
	a.caseFilter = caseFilter
	if a.solution == "" {
		fmt.Fprintln(os.Stderr, "error: --solution required")
		os.Exit(2)
	}
	return a
}

func resolveCasesRoot(a cliArgs) (string, error) {
	if a.cases != "" {
		return a.cases, nil
	}
	exe, _ := os.Executable()
	here := filepath.Dir(exe)
	solutionParent := filepath.Dir(a.solution)
	candidates := []string{
		filepath.Join(here, "..", "..", "tasks", a.task, "inputs"),
		filepath.Join(here, "..", "..", "..", "tasks", a.task, "inputs"),
		filepath.Join(solutionParent, "..", "..", "tasks", a.task, "inputs"),
	}
	for _, c := range candidates {
		if _, err := os.Stat(c); err == nil {
			return c, nil
		}
	}
	return "", fmt.Errorf("cannot locate cases root for task %s; pass --cases", a.task)
}

func main() {
	a := parseArgs()
	solutionDir, err := filepath.Abs(a.solution)
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: bad --solution: %v\n", err)
		os.Exit(2)
	}
	manifestPath := filepath.Join(solutionDir, "manifest.json")
	manifestRaw, err := os.ReadFile(manifestPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: %v\n", err)
		os.Exit(2)
	}
	// Strip BOM at the source so both downstream Unmarshal AND the
	// json.RawMessage echo in report.json are well-formed JSON.
	manifestRaw = stripBOM(manifestRaw)
	var manifest map[string]any
	if err := json.Unmarshal(manifestRaw, &manifest); err != nil {
		fmt.Fprintf(os.Stderr, "error: parse manifest.json: %v\n", err)
		os.Exit(2)
	}

	casesRoot, err := resolveCasesRoot(a)
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(2)
	}
	allEntries, _ := os.ReadDir(casesRoot)
	var caseDirs []string
	for _, e := range allEntries {
		if e.IsDir() {
			caseDirs = append(caseDirs, filepath.Join(casesRoot, e.Name()))
		}
	}
	sort.Strings(caseDirs)
	if len(a.caseFilter) > 0 {
		filtered := caseDirs[:0]
		for _, p := range caseDirs {
			for _, f := range a.caseFilter {
				if filepath.Base(p) == f {
					filtered = append(filtered, p)
					break
				}
			}
		}
		caseDirs = filtered
	}
	if len(caseDirs) == 0 {
		fmt.Fprintln(os.Stderr, "error: no cases under", casesRoot)
		os.Exit(2)
	}

	workRoot := a.workDir
	if workRoot == "" {
		workRoot = filepath.Join(os.TempDir(), "ai-minitask-go-"+randHex(6))
	}
	os.MkdirAll(workRoot, 0o755)

	startedAt := time.Now().UTC().Format("2006-01-02T15:04:05Z")
	startedMono := time.Now()

	setupElapsed, setupErr := runSetup(solutionDir, manifest)
	if setupErr != "" {
		fmt.Fprintln(os.Stderr, "warning:", setupErr)
	}

	// Load validator engine for this task. Required: validator.json must exist.
	repoRoot := filepath.Dir(filepath.Dir(filepath.Dir(casesRoot))) // tasks/<id>/inputs → repo root
	engine, err := LoadValidatorEngine(a.task, repoRoot)
	if err != nil {
		fmt.Fprintln(os.Stderr, "error: load validator.json:", err)
		os.Exit(2)
	}

	var results []caseEval
	for _, cd := range caseDirs {
		cleanCaches(casesRoot)
		if a.verbose {
			fmt.Fprintf(os.Stderr, "[runner] evaluating case=%s\n", filepath.Base(cd))
		}
		r := evaluateCase(solutionDir, manifest, cd, workRoot, engine)
		if a.verbose {
			fmt.Fprintf(os.Stderr, "[runner]   pass=%v grade=%s elapsed=%.1fs\n",
				r.pass, r.grade, r.elapsedSeconds)
		}
		results = append(results, r)
	}

	finishedAt := time.Now().UTC().Format("2006-01-02T15:04:05Z")
	totalElapsed := time.Since(startedMono).Seconds()
	summary := aggregate(results, manifest)

	exePath, _ := os.Executable()
	report := OM{
		{"schemaVersion", reportSchemaVersion},
		{"task", a.task},
		{"runner", OM{
			{"language", "go"},
			{"version", runnerVersion},
			{"implementation", exePath},
		}},
		{"solution", OM{
			{"path", solutionDir},
			{"language", manifest["language"]},
			{"entrypoint", manifest["entrypoint"]},
			{"entrypointWin", manifest["entrypointWin"]},
			{"manifestRaw", json.RawMessage(manifestRaw)},
		}},
		{"startedAt", startedAt},
		{"finishedAt", finishedAt},
		{"totalElapsedSeconds", round1(totalElapsed)},
		{"setupElapsedSeconds", round1(setupElapsed)},
		{"cases", buildCases(results)},
		{"summary", summary},
	}

	reportBytes, err := json.MarshalIndent(report, "", "  ")
	if err != nil {
		fmt.Fprintln(os.Stderr, "error: marshal report:", err)
		os.Exit(1)
	}
	if err := os.WriteFile(a.report, append(reportBytes, '\n'), 0o644); err != nil {
		fmt.Fprintln(os.Stderr, "error: write report:", err)
		os.Exit(1)
	}

	// Helper to read a key from an OM (summary) without map type
	omGet := func(o OM, key string) any {
		for _, kv := range o {
			if kv.K == key {
				return kv.V
			}
		}
		return nil
	}

	// console summary
	fmt.Println()
	fmt.Printf("AI MiniTask · Go Runner v%s\n", runnerVersion)
	fmt.Printf("Task        : %s\n", a.task)
	fmt.Printf("Solution    : %s\n", solutionDir)
	caseNames := make([]string, len(caseDirs))
	for i, c := range caseDirs {
		caseNames[i] = filepath.Base(c)
	}
	fmt.Printf("Cases       : %v\n", caseNames)
	finalGrade, _ := omGet(summary, "finalGrade").(string)
	fmt.Printf("Final grade : %s\n", finalGrade)
	if score, ok := omGet(summary, "finalScore").(int64); ok {
		bonus, _ := omGet(summary, "unfamiliarLanguageBonus").(int64)
		note := ""
		if bonus > 0 {
			note = fmt.Sprintf(" (+%d unfamiliar-language bonus)", bonus)
		}
		fmt.Printf("Final score : %d%s\n", score, note)
	} else if msg, ok := omGet(summary, "failMessage").(string); ok && msg != "" {
		fmt.Printf("Result      : %s\n", msg)
	}
	absReport, _ := filepath.Abs(a.report)
	fmt.Printf("Report      : %s\n", absReport)
	fmt.Println()

	if !a.keepOutput && a.workDir == "" {
		os.RemoveAll(workRoot)
	}
	if finalGrade == "FAIL" {
		os.Exit(1)
	}
}

func buildCases(rs []caseEval) []OM {
	out := make([]OM, len(rs))
	for i, c := range rs {
		sub := OM{
			{"cmd", c.sub.cmd},
			{"cwd", c.sub.cwd},
			{"exitCode", c.sub.exitCode},
			{"timedOut", c.sub.timedOut},
			{"stdoutTail", c.sub.stdoutTail},
			{"stderrTail", c.sub.stderrTail},
			{"elapsedSeconds", round1(c.sub.elapsedSeconds)},
		}
		var expectedVal any = OM{} // empty object when expected.json was not read (matches Python {})
		if c.expectedRaw != nil {
			expectedVal = json.RawMessage(c.expectedRaw)
		} else if c.expected != nil {
			expectedVal = c.expected
		}
		outputLayoutVal := c.outputLayout
		if outputLayoutVal == nil {
			outputLayoutVal = OM{} // empty object before output validation runs (matches Python {})
		}
		checksVal := c.checks
		if checksVal == nil {
			checksVal = OM{} // empty object before checks run (matches Python {})
		}
		out[i] = OM{
			{"caseName", c.caseName},
			{"caseDir", c.caseDir},
			{"inputFiles", c.inputFiles},
			{"expected", expectedVal},
			{"subprocess", sub},
			{"outputLayout", outputLayoutVal},
			{"checks", checksVal},
			{"pass", c.pass},
			{"grade", c.grade},
			{"elapsedSeconds", round1(c.elapsedSeconds)},
			{"error", c.errorJSON},
		}
	}
	return out
}
