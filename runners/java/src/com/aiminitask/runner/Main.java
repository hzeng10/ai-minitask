package com.aiminitask.runner;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * AI MiniTask · Java Runner (JDK 21).
 *
 * Zero third-party dependencies. Behavior equivalent to runners/python/runner.py.
 * Spec: see ../../docs/runner-design.md and ../../docs/grading.md.
 */
public final class Main {
    private static final String RUNNER_VERSION = "1.0.0";
    private static final String REPORT_SCHEMA_VERSION = "1.0.0";
    private static final int SETUP_TIMEOUT_SEC = 600;
    private static final DateTimeFormatter UTC_FMT =
        DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss'Z'").withZone(ZoneOffset.UTC);

    /**
     * Insertion-ordered map builder. Unlike java.util.Map.of(...), the returned
     * LinkedHashMap preserves key order during JSON serialization, matching
     * the spec field order across all 5 runners.
     */
    @SuppressWarnings("unchecked")
    private static Map<String, Object> ordered(Object... kv) {
        LinkedHashMap<String, Object> m = new LinkedHashMap<>();
        for (int i = 0; i + 1 < kv.length; i += 2) {
            m.put((String) kv[i], kv[i + 1]);
        }
        return m;
    }

    public static void main(String[] args) throws Exception {
        // JDK 21+ self-check (backward-compatible to allow newer JDKs).
        int feature = Runtime.version().feature();
        if (feature < 21) {
            System.err.println("error: requires JDK 21 or newer, found " + Runtime.version());
            System.exit(2);
        }

        CliArgs a = parseArgs(args);
        Path solutionDir = a.solution.toAbsolutePath().normalize();
        Path manifestPath = solutionDir.resolve("manifest.json");
        if (!Files.exists(manifestPath)) {
            System.err.println("error: " + manifestPath + " not found");
            System.exit(2);
        }
        Map<String, Object> manifest = Json.asObject(
            Json.parse(Files.readString(manifestPath, StandardCharsets.UTF_8)));
        if (manifest == null) {
            System.err.println("error: manifest.json must be a JSON object");
            System.exit(2);
        }

        Path casesRoot = resolveCasesRoot(a, solutionDir);
        Path repoRoot = casesRoot.getParent().getParent().getParent(); // tasks/<id>/inputs → repo
        ValidatorEngine engine;
        try {
            engine = ValidatorEngine.loadForTask(a.task, repoRoot);
        } catch (Exception e) {
            System.err.println("error: load validator.json: " + e.getMessage());
            System.exit(2);
            return;
        }
        List<Path> caseDirs;
        try (Stream<Path> stream = Files.list(casesRoot)) {
            caseDirs = stream.filter(Files::isDirectory).sorted().toList();
        }
        if (!a.caseFilter.isEmpty()) {
            caseDirs = caseDirs.stream()
                .filter(p -> a.caseFilter.contains(p.getFileName().toString()))
                .toList();
        }
        if (caseDirs.isEmpty()) {
            System.err.println("error: no cases under " + casesRoot);
            System.exit(2);
        }

        Path workRoot = a.workDir != null ? a.workDir
            : Files.createTempDirectory("ai-minitask-java-");
        Files.createDirectories(workRoot);

        String startedAt = UTC_FMT.format(Instant.now());
        long startedMono = System.nanoTime();

        SetupResult setup = runSetup(solutionDir, manifest);
        if (setup.err != null) System.err.println("warning: setup script failed: " + setup.err);

        List<CaseEval> results = new ArrayList<>();
        for (Path caseDir : caseDirs) {
            cleanCaches(casesRoot);
            if (a.verbose) System.err.println("[runner] evaluating case=" + caseDir.getFileName());
            CaseEval r = evaluateCase(solutionDir, manifest, caseDir, workRoot, engine);
            if (a.verbose)
                System.err.printf("[runner]   pass=%s grade=%s elapsed=%.1fs%n",
                    r.pass, r.grade, r.elapsedSeconds);
            results.add(r);
        }

        String finishedAt = UTC_FMT.format(Instant.now());
        double totalElapsed = (System.nanoTime() - startedMono) / 1e9;
        Map<String, Object> summary = aggregate(results, manifest);

        Map<String, Object> report = new LinkedHashMap<>();
        report.put("schemaVersion", REPORT_SCHEMA_VERSION);
        report.put("task", a.task);
        report.put("runner", ordered(
            "language", "java",
            "version", RUNNER_VERSION,
            "implementation", Main.class.getProtectionDomain().getCodeSource()
                .getLocation().toString()
        ));
        Map<String, Object> solInfo = new LinkedHashMap<>();
        solInfo.put("path", solutionDir.toString());
        solInfo.put("language", manifest.get("language"));
        solInfo.put("entrypoint", manifest.get("entrypoint"));
        solInfo.put("entrypointWin", manifest.get("entrypointWin"));
        solInfo.put("manifestRaw", manifest);
        report.put("solution", solInfo);
        report.put("startedAt", startedAt);
        report.put("finishedAt", finishedAt);
        report.put("totalElapsedSeconds", Subprocess.round1(totalElapsed));
        report.put("setupElapsedSeconds", Subprocess.round1(setup.elapsedSeconds));
        report.put("cases", results.stream().map(Main::caseToMap).toList());
        report.put("summary", summary);

        Files.writeString(a.report, Json.pretty(report), StandardCharsets.UTF_8);

        String finalGrade = (String) summary.get("finalGrade");
        Object finalScore = summary.get("finalScore");
        Object failMsg = summary.get("failMessage");
        Object bonus = summary.get("unfamiliarLanguageBonus");

        System.out.println();
        System.out.printf("AI MiniTask · Java Runner v%s%n", RUNNER_VERSION);
        System.out.printf("Task        : %s%n", a.task);
        System.out.printf("Solution    : %s%n", solutionDir);
        System.out.printf("Cases       : %s%n",
            caseDirs.stream().map(p -> p.getFileName().toString()).toList());
        System.out.printf("Final grade : %s%n", finalGrade);
        if (finalScore != null) {
            long b = bonus instanceof Number n ? n.longValue() : 0;
            String note = b > 0 ? " (+" + b + " unfamiliar-language bonus)" : "";
            System.out.printf("Final score : %s%s%n", finalScore, note);
        } else if (failMsg != null) {
            System.out.printf("Result      : %s%n", failMsg);
        }
        System.out.printf("Report      : %s%n", a.report.toAbsolutePath());
        System.out.println();

        if (!a.keepOutput && a.workDir == null) {
            deleteRecursive(workRoot);
        }
        System.exit("FAIL".equals(finalGrade) ? 1 : 0);
    }

    // ---------- Case evaluation ----------

    private record CaseEval(
        String caseName, Path caseDir, List<String> inputFiles, Object expected,
        Subprocess.Result sub, Map<String, Object> outputLayout,
        Map<String, Object> checks, boolean pass, String grade,
        double elapsedSeconds, Map<String, Object> error
    ) {}

    private static CaseEval evaluateCase(Path solutionDir, Map<String, Object> manifest,
                                          Path caseDir, Path workRoot,
                                          ValidatorEngine engine) {
        String caseName = caseDir.getFileName().toString();
        Path expectedPath = caseDir.resolve("expected.json");
        List<String> inputFiles = engine.inputFilePaths(caseDir);

        Subprocess.Result emptySub = new Subprocess.Result(
            List.of(), solutionDir.toString(), -1, false, "", "", 0.0, false, "");

        // Required fixtures are validator-driven: every declared input file + expected.json.
        List<String> requiredNames = new ArrayList<>(engine.inputFileNames());
        requiredNames.add("expected.json");
        List<String> missingFixtures = new ArrayList<>();
        for (String n : requiredNames) {
            if (!Files.exists(caseDir.resolve(n))) missingFixtures.add(n);
        }
        if (!missingFixtures.isEmpty()) {
            return new CaseEval(caseName, caseDir, inputFiles, null, emptySub,
                null, null, false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR",
                    "missing fixture(s) under " + caseDir + ": "
                        + String.join(", ", missingFixtures),
                    ordered("caseDir", caseDir.toString())));
        }

        Object expected;
        try {
            expected = Json.parse(Files.readString(expectedPath, StandardCharsets.UTF_8));
        } catch (Exception e) {
            return new CaseEval(caseName, caseDir, inputFiles, null, emptySub, null, null,
                false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR", "parse expected.json: " + e.getMessage(), null));
        }
        Map<String, Object> exp = Json.asObject(expected);

        Map<String, Object> tm = Json.asObject(exp.get("gradeThresholds"));
        if (tm == null) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, emptySub, null, null,
                false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR",
                    "expected.json missing 'gradeThresholds' object",
                    ordered("expectedPath", expectedPath.toString())));
        }
        Map<String, Double> thresholds = new LinkedHashMap<>();
        List<String> missing = new ArrayList<>();
        for (String k : new String[]{"S", "A", "B", "C", "D"}) {
            Number n = Json.asNumber(tm.get(k));
            if (n == null) missing.add(k);
            else thresholds.put(k, n.doubleValue());
        }
        if (!missing.isEmpty()) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, emptySub, null, null,
                false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR",
                    "expected.json gradeThresholds missing keys: " + missing,
                    ordered("missing", missing, "expectedPath", expectedPath.toString())));
        }
        double hardTimeout = num(exp.get("hardTimeoutSec"), 600.0);
        int[] dims = engine.expectedDimensions();
        int expectedW = dims[0], expectedH = dims[1];

        ValidatorEngine.CountResult cr = engine.deriveExpectedCount(exp, caseDir);
        if (cr.error() != null) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, emptySub, null, null,
                false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR",
                    "could not derive expected output count: " + cr.error(),
                    ordered("caseDir", caseDir.toString(), "error", cr.error())));
        }
        long expectedCount = cr.count();

        // Build command
        String entryKey = LangDispatch.isWindows() ? "entrypointWin" : "entrypoint";
        String entrypoint = Json.asString(manifest.get(entryKey));
        if (entrypoint == null) entrypoint = Json.asString(manifest.get("entrypoint"));
        if (entrypoint == null) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, emptySub, null, null,
                false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR", "manifest.entrypoint required", null));
        }
        String language = Json.asString(manifest.get("language"));
        if (language == null) language = "binary";
        List<String> cmd;
        try {
            cmd = new ArrayList<>(LangDispatch.buildCmd(language, solutionDir, entrypoint));
        } catch (Exception ex) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, emptySub, null, null,
                false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR", ex.getMessage(), null));
        }

        Path caseOut;
        try {
            caseOut = workRoot.resolve(java.util.UUID.randomUUID().toString().replace("-", ""));
            Files.createDirectories(caseOut);
        } catch (IOException ex) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, emptySub, null, null,
                false, "FAIL", 0.0,
                err("RUNNER_INTERNAL_ERROR", "mkdir caseOut: " + ex, null));
        }
        cmd.addAll(engine.buildInputArgs(caseDir));
        cmd.add(engine.outputDirFlag()); cmd.add(caseOut.toAbsolutePath().toString());
        List<Object> extraArgs = Json.asArray(manifest.get("args"));
        if (extraArgs != null) for (Object o : extraArgs) if (o instanceof String s) cmd.add(s);

        Map<String, String> envExtra = new LinkedHashMap<>();
        Map<String, Object> envObj = Json.asObject(manifest.get("env"));
        if (envObj != null) for (var e : envObj.entrySet()) {
            if (e.getValue() instanceof String s) envExtra.put(e.getKey(), s);
        }
        envExtra.put("DXF2PNG_CACHE_DIR", caseOut.toAbsolutePath().toString());

        Subprocess.Result sub = Subprocess.run(cmd, solutionDir, envExtra,
            Duration.ofMillis((long) (hardTimeout * 1000)));
        double elapsed = sub.elapsedSeconds();

        if (sub.spawnFailed()) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, null, null,
                false, "FAIL", elapsed,
                err("SUBPROCESS_SPAWN_FAILED",
                    "failed to spawn subprocess: " + sub.spawnError(),
                    ordered("spawnError", sub.spawnError(), "cmd", sub.cmd())));
        }
        if (sub.timedOut()) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, null, null,
                false, "FAIL", elapsed,
                err("SUBPROCESS_TIMEOUT",
                    String.format("exceeded %.0fs hard timeout", hardTimeout),
                    ordered("hardTimeoutSec", hardTimeout)));
        }
        if (sub.exitCode() != 0) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, null, null,
                false, "FAIL", elapsed,
                err("SUBPROCESS_NONZERO_EXIT", "exit code " + sub.exitCode(),
                    ordered("exitCode", sub.exitCode())));
        }

        List<Path> subdirs = new ArrayList<>();
        try (Stream<Path> stream = Files.list(caseOut)) {
            stream.filter(Files::isDirectory).forEach(subdirs::add);
        } catch (IOException ignored) {}
        Map<String, Object> outputLayout = new LinkedHashMap<>();
        outputLayout.put("outputDir", caseOut.toAbsolutePath().toString());
        outputLayout.put("subdirCount", subdirs.size());
        outputLayout.put("timestampSubdir",
            subdirs.size() == 1 ? subdirs.get(0).getFileName().toString() : null);
        if (subdirs.isEmpty()) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err("OUTPUT_DIR_MISSING",
                    "no subdir was created under --output-dir; expected exactly 1",
                    ordered("subdirCount", 0)));
        }
        if (subdirs.size() != 1) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err("OUTPUT_DIR_TOO_MANY_SUBDIRS",
                    "expected exactly 1 subdir under --output-dir, found " + subdirs.size(),
                    ordered("subdirCount", subdirs.size())));
        }
        Path tsDir = subdirs.get(0);

        Path outJsonPath = tsDir.resolve(engine.manifestFilename());
        if (!Files.exists(outJsonPath)) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err(engine.errorCode("missing"),
                    engine.manifestFilename() + " not found in timestamp subdir",
                    ordered("timestampSubdir", tsDir.getFileName().toString())));
        }
        Object outManifest;
        try {
            outManifest = Json.parse(Files.readString(outJsonPath, StandardCharsets.UTF_8));
        } catch (Exception ex) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err(engine.errorCode("parseError"),
                    "malformed JSON: " + ex.getMessage(),
                    ordered("parseError", ex.getMessage())));
        }
        List<String> schemaErrs = engine.validateManifestSchema(outManifest);
        if (!schemaErrs.isEmpty()) {
            List<String> head = schemaErrs.size() > 10 ? schemaErrs.subList(0, 10) : schemaErrs;
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err(engine.errorCode("schema"),
                    schemaErrs.size() + " field violation(s)",
                    ordered("violations", head)));
        }

        List<Path> pngFiles;
        try {
            pngFiles = engine.listOutputFiles(tsDir);
        } catch (IOException ex) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err("RUNNER_INTERNAL_ERROR",
                    "could not list output dir: " + ex.getMessage(),
                    ordered("error", ex.getMessage())));
        }
        if (pngFiles.size() != expectedCount) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err(engine.errorCode("count"),
                    "output file count " + pngFiles.size() + " != expected " + expectedCount,
                    ordered("actual", pngFiles.size(), "expected", expectedCount)));
        }

        boolean skipDimCheck = (expectedW == 0 && expectedH == 0);
        List<Map<String, Object>> pngDetails = new ArrayList<>();
        for (Path p : pngFiles) {
            String name = p.getFileName().toString();
            Object[] res = engine.checkOutputFile(p);
            int w = ((Number) res[0]).intValue();
            int h = ((Number) res[1]).intValue();
            String fileErr = (String) res[2];
            if (fileErr != null) {
                return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                    false, "FAIL", elapsed,
                    err(engine.errorCode("format"), name + ": " + fileErr,
                        ordered("file", name, "error", fileErr)));
            }
            boolean ok = skipDimCheck || (w == expectedW && h == expectedH);
            Map<String, Object> d = new LinkedHashMap<>();
            d.put("file", name);
            d.put("width", w);
            d.put("height", h);
            d.put("ok", ok);
            pngDetails.add(d);
            if (!ok) {
                return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                    false, "FAIL", elapsed,
                    err(engine.errorCode("dimensions"),
                        name + " is " + w + "x" + h + ", expected " + expectedW + "x" + expectedH,
                        ordered("file", name, "actual", List.of(w, h))));
            }
        }

        Object[] cntRes = engine.validateCounters(outManifest, expectedCount);
        boolean countersOk = (boolean) cntRes[0];
        String countersMsg = (String) cntRes[1];
        long mdSucceeded = (long) cntRes[2];
        long mdFailed = (long) cntRes[3];
        if (!countersOk) {
            return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, null,
                false, "FAIL", elapsed,
                err(engine.errorCode("counters"),
                    countersMsg != null ? countersMsg : "manifest counters mismatch",
                    ordered("succeeded", mdSucceeded, "failed", mdFailed,
                           "expectedSucceeded", expectedCount)));
        }

        String grade = Grading.gradeFromElapsed(elapsed, thresholds);
        Map<String, Object> checks = new LinkedHashMap<>();
        checks.put("exitCodeZero",    ordered("ok", true, "actual", 0, "expected", 0));
        checks.put("hasTimestampDir", ordered("ok", true, "actual", 1, "expected", 1));
        checks.put("hasOutputJson",   ordered("ok", true));
        checks.put("outputJsonValid", ordered("ok", true));
        checks.put("pngCount",        ordered("ok", true,
            "actual", pngFiles.size(), "expected", expectedCount));
        checks.put("pngDimensions",   ordered("ok", true,
            "expectedWidth", expectedW, "expectedHeight", expectedH,
            "details", pngDetails));
        checks.put("manifestSucceeded", ordered("ok", true,
            "actual", mdSucceeded, "expected", expectedCount));
        checks.put("manifestFailed",    ordered("ok", true,
            "actual", mdFailed, "expected", 0));

        return new CaseEval(caseName, caseDir, inputFiles, expected, sub, outputLayout, checks,
            true, grade, elapsed, null);
    }

    private static Map<String, Object> err(String category, String message,
                                            Map<String, Object> context) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("category", category);
        m.put("message", message);
        m.put("context", context);
        return m;
    }

    private static double num(Object v, double def) {
        Number n = Json.asNumber(v);
        return n != null ? n.doubleValue() : def;
    }

    // ---------- Aggregate ----------

    private static Map<String, Object> aggregate(List<CaseEval> cases,
                                                  Map<String, Object> manifest) {
        boolean anyFail = cases.stream().anyMatch(c -> !c.pass);
        String finalGrade;
        String reason;
        if (anyFail) {
            finalGrade = "FAIL";
            CaseEval first = cases.stream().filter(c -> !c.pass).findFirst().orElse(null);
            reason = first == null ? "unknown"
                : first.caseName + " failed: "
                    + (first.error == null ? "unknown" : first.error.get("category"));
        } else {
            int worst = cases.stream().mapToInt(c -> Grading.rank(c.grade)).max().orElse(5);
            finalGrade = Grading.fromRank(worst);
            reason = "worst grade across all cases";
        }

        boolean unfamiliar = Boolean.TRUE.equals(Json.asBool(manifest.get("unfamiliarLanguage")));

        Long base = Grading.baseScore(finalGrade);
        long bonus = 0L;
        Long finalScore = null;
        String failMsg = null;
        if (finalGrade.equals("FAIL")) {
            failMsg = Grading.FAIL_MESSAGE_CN;
        } else {
            bonus = unfamiliar ? 20L : 0L;
            finalScore = base + bonus;
        }

        Map<String, Object> s = new LinkedHashMap<>();
        s.put("totalCases", cases.size());
        s.put("passedCases", cases.stream().filter(c -> c.pass).count());
        s.put("failedCases", cases.stream().filter(c -> !c.pass).count());
        s.put("perCaseGrades", cases.stream().map(c -> c.grade).toList());
        s.put("finalGrade", finalGrade);
        s.put("finalGradeReason", reason);
        s.put("baseScore", base);
        s.put("unfamiliarLanguage", unfamiliar);
        s.put("unfamiliarLanguageBonus", bonus);
        s.put("finalScore", finalScore);
        s.put("failMessage", failMsg);
        return s;
    }

    private static Map<String, Object> caseToMap(CaseEval c) {
        Subprocess.Result sub = c.sub;
        Map<String, Object> subMap = new LinkedHashMap<>();
        subMap.put("cmd", sub.cmd());
        subMap.put("cwd", sub.cwd());
        subMap.put("exitCode", sub.exitCode());
        subMap.put("timedOut", sub.timedOut());
        subMap.put("stdoutTail", sub.stdoutTail());
        subMap.put("stderrTail", sub.stderrTail());
        subMap.put("elapsedSeconds", Subprocess.round1(sub.elapsedSeconds()));

        Map<String, Object> m = new LinkedHashMap<>();
        m.put("caseName", c.caseName);
        m.put("caseDir", c.caseDir.toString());
        m.put("inputFiles", c.inputFiles);
        m.put("expected", c.expected != null ? c.expected : new LinkedHashMap<String, Object>());
        m.put("subprocess", subMap);
        m.put("outputLayout",
            c.outputLayout != null ? c.outputLayout : new LinkedHashMap<String, Object>());
        m.put("checks", c.checks != null ? c.checks : new LinkedHashMap<String, Object>());
        m.put("pass", c.pass);
        m.put("grade", c.grade);
        m.put("elapsedSeconds", Subprocess.round1(c.elapsedSeconds));
        m.put("error", c.error);
        return m;
    }

    // ---------- Cache cleanup ----------

    private static void cleanCaches(Path root) {
        try (Stream<Path> stream = Files.walk(root)) {
            stream.forEach(p -> {
                String n = p.getFileName().toString();
                if (Files.isDirectory(p) && n.equals("__pycache__")) {
                    deleteRecursive(p);
                } else if (Files.isRegularFile(p)
                    && (n.endsWith(".cache") || n.endsWith(".dxf2png-cache-v2"))) {
                    try { Files.deleteIfExists(p); } catch (IOException ignored) {}
                }
            });
        } catch (IOException ignored) {}
    }

    private static void deleteRecursive(Path p) {
        if (!Files.exists(p)) return;
        try (Stream<Path> walk = Files.walk(p)) {
            walk.sorted(Comparator.reverseOrder()).forEach(x -> {
                try { Files.deleteIfExists(x); } catch (IOException ignored) {}
            });
        } catch (IOException ignored) {}
    }

    // ---------- Setup ----------

    private record SetupResult(double elapsedSeconds, String err) {}

    private static SetupResult runSetup(Path solutionDir, Map<String, Object> manifest) {
        String key = LangDispatch.isWindows() ? "setupWin" : "setup";
        String rel = Json.asString(manifest.get(key));
        if (rel == null) rel = Json.asString(manifest.get("setup"));
        if (rel == null) return new SetupResult(0.0, null);
        Path setupPath = solutionDir.resolve(rel);
        if (!Files.exists(setupPath)) {
            return new SetupResult(0.0,
                "setup script declared but not found: " + setupPath);
        }
        List<String> cmd;
        if (LangDispatch.isWindows()) {
            String name = setupPath.getFileName().toString().toLowerCase(Locale.ROOT);
            if (name.endsWith(".cmd") || name.endsWith(".bat")) {
                cmd = List.of("cmd", "/c", setupPath.toString());
            } else if (name.endsWith(".ps1")) {
                cmd = List.of("powershell", "-NoProfile", "-ExecutionPolicy",
                              "Bypass", "-File", setupPath.toString());
            } else {
                cmd = List.of("bash", setupPath.toString());
            }
        } else {
            cmd = List.of("bash", setupPath.toString());
        }
        long setupTimeout = (long) num(manifest.get("setupTimeoutSec"),
            (double) SETUP_TIMEOUT_SEC);
        Subprocess.Result r = Subprocess.run(cmd, solutionDir, java.util.Collections.emptyMap(),
            Duration.ofSeconds(setupTimeout));
        if (r.exitCode() != 0) {
            return new SetupResult(r.elapsedSeconds(),
                "setup exited " + r.exitCode() + "; stderr tail: " + r.stderrTail());
        }
        return new SetupResult(r.elapsedSeconds(), null);
    }

    // ---------- CLI ----------

    private record CliArgs(Path solution, Path cases, String task, List<String> caseFilter,
                           Path report, Path workDir, boolean keepOutput, boolean verbose) {}

    private static CliArgs parseArgs(String[] args) {
        Path solution = null;
        Path cases = null;
        String task = "001-dxf-region-export";
        List<String> caseFilter = new ArrayList<>();
        Path report = Path.of("report.json");
        Path workDir = null;
        boolean keepOutput = false;
        boolean verbose = false;
        for (int i = 0; i < args.length; i++) {
            String a = args[i];
            switch (a) {
                case "--solution" -> solution = Path.of(args[++i]);
                case "--cases"    -> cases    = Path.of(args[++i]);
                case "--task"     -> task     = args[++i];
                case "--case"     -> caseFilter.add(args[++i]);
                case "--report"   -> report   = Path.of(args[++i]);
                case "--work-dir" -> workDir  = Path.of(args[++i]);
                case "--keep-output" -> keepOutput = true;
                case "--verbose", "-v" -> verbose = true;
                case "--help", "-h" -> {
                    System.out.println("AI MiniTask · Java runner v" + RUNNER_VERSION);
                    System.out.println("Usage: java -cp build com.aiminitask.runner.Main "
                        + "--solution PATH [--cases DIR] [--task ID] [--case NAME ...] "
                        + "[--report PATH] [--work-dir DIR] [--keep-output] [--verbose]");
                    System.exit(0);
                }
                default -> {
                    System.err.println("error: unknown arg: " + a);
                    System.exit(2);
                }
            }
        }
        if (solution == null) {
            System.err.println("error: --solution required");
            System.exit(2);
        }
        return new CliArgs(solution, cases, task, caseFilter, report,
            workDir, keepOutput, verbose);
    }

    private static Path resolveCasesRoot(CliArgs a, Path solutionDir) {
        if (a.cases != null) return a.cases.toAbsolutePath().normalize();
        Path here = Path.of("").toAbsolutePath();
        for (Path root : List.of(
            here,
            here.resolve(".."),
            solutionDir.getParent() == null ? here : solutionDir.getParent().resolve(".."))) {
            Path cand = root.resolve("tasks").resolve(a.task).resolve("inputs");
            if (Files.exists(cand)) return cand.toAbsolutePath().normalize();
        }
        System.err.println("error: cannot locate cases root for task " + a.task
            + "; pass --cases");
        System.exit(2);
        return null; // unreachable
    }
}
