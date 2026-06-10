package com.aiminitask.runner;

import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Per-task validation engine driven by tasks/{taskId}/validator.json.
 * <p>
 * validator.json is <b>required</b>. If absent / malformed, the loader
 * throws and the runner exits with RUNNER_INTERNAL_ERROR. No hardcoded
 * PNG/DXF fallback exists after Batch C.
 */
public final class ValidatorEngine {

    private final Map<String, Object> config;

    private ValidatorEngine(Map<String, Object> config) {
        this.config = config;
    }

    public static ValidatorEngine loadForTask(String taskId, Path repoRoot) throws Exception {
        Path path = repoRoot.resolve("tasks").resolve(taskId).resolve("validator.json");
        if (!Files.exists(path)) {
            throw new RuntimeException(
                "validator.json missing for task '" + taskId + "' at " + path);
        }
        Object parsed = Json.parse(Files.readString(path, StandardCharsets.UTF_8));
        Map<String, Object> cfg = Json.asObject(parsed);
        if (cfg == null) {
            throw new RuntimeException("validator.json must be a JSON object");
        }
        String[] required = {"inputs", "outputFiles", "outputCount", "outputManifest"};
        List<String> missing = new ArrayList<>();
        for (String k : required) {
            if (!cfg.containsKey(k)) missing.add(k);
        }
        if (!missing.isEmpty()) {
            throw new RuntimeException(
                "validator.json missing required top-level keys: " + missing);
        }
        return new ValidatorEngine(cfg);
    }

    // ---------- Input args ----------

    public List<String> buildInputArgs(Path caseDir) {
        List<String> out = new ArrayList<>();
        Map<String, Object> inputs = Json.asObject(config.get("inputs"));
        List<Object> files = inputs == null ? List.of() : Json.asArray(inputs.get("files"));
        if (files == null) files = List.of();
        for (Object f : files) {
            Map<String, Object> fm = Json.asObject(f);
            if (fm == null) continue;
            String flag = Json.asString(fm.get("flag"));
            String name = Json.asString(fm.get("name"));
            if (flag == null || name == null) continue;
            out.add(flag);
            out.add(caseDir.resolve(name).toAbsolutePath().toString());
        }
        return out;
    }

    /** Declared input fixture file names (per validator.json inputs.files), in order. */
    public List<String> inputFileNames() {
        List<String> out = new ArrayList<>();
        Map<String, Object> inputs = Json.asObject(config.get("inputs"));
        List<Object> files = inputs == null ? List.of() : Json.asArray(inputs.get("files"));
        if (files == null) files = List.of();
        for (Object f : files) {
            Map<String, Object> fm = Json.asObject(f);
            if (fm == null) continue;
            String name = Json.asString(fm.get("name"));
            if (name == null) continue;
            out.add(name);
        }
        return out;
    }

    /** Absolute input fixture file paths for a case, in declared order. */
    public List<String> inputFilePaths(Path caseDir) {
        List<String> out = new ArrayList<>();
        for (String name : inputFileNames()) {
            out.add(caseDir.resolve(name).toAbsolutePath().toString());
        }
        return out;
    }

    public String outputDirFlag() {
        Map<String, Object> inputs = Json.asObject(config.get("inputs"));
        if (inputs == null) return "--output-dir";
        String s = Json.asString(inputs.get("outputDirFlag"));
        return s != null && !s.isEmpty() ? s : "--output-dir";
    }

    // ---------- Count ----------

    /** Result tuple: count is meaningful only when error is null. */
    public record CountResult(long count, String error) {}

    public CountResult deriveExpectedCount(Map<String, Object> expected, Path caseDir) {
        Map<String, Object> cc = Json.asObject(config.get("outputCount"));
        if (cc == null) return new CountResult(0, "validator.json missing 'outputCount'");
        String fromExpected = Json.asString(cc.get("fromExpected"));
        if (fromExpected != null) {
            Number v = Json.asNumber(expected.get(fromExpected));
            if (v != null) return new CountResult(v.longValue(), null);
        }
        Map<String, Object> fb = Json.asObject(cc.get("fallbackFromInputFile"));
        if (fb == null) {
            return new CountResult(0,
                "expected." + fromExpected + " is null and no fallback configured");
        }
        String fbFile = Json.asString(fb.get("file"));
        List<Object> pathArr = Json.asArray(fb.get("countPath"));
        String endpointType = Json.asString(fb.get("endpointType"));
        if (endpointType == null) endpointType = "any";

        List<String> path = new ArrayList<>();
        if (pathArr != null) {
            for (int i = 0; i < pathArr.size(); i++) {
                Object p = pathArr.get(i);
                if (!(p instanceof String s)) {
                    return new CountResult(0,
                        "validator.json fallbackFromInputFile.countPath[" + i
                        + "] must be a string, got " + (p == null ? "null" : p.getClass().getSimpleName()));
                }
                path.add(s);
            }
        }
        try {
            String txt = Files.readString(caseDir.resolve(fbFile), StandardCharsets.UTF_8);
            Object data = Json.parse(txt);
            return new CountResult(countByJsonPath(data, path, endpointType), null);
        } catch (Exception e) {
            return new CountResult(0,
                "could not parse " + fbFile + " to derive count: " + e.getMessage());
        }
    }

    @SuppressWarnings("unchecked")
    private static long countByJsonPath(Object node, List<String> path, String endpointType) {
        List<Object> nodes = new ArrayList<>();
        nodes.add(node);
        for (String step : path) {
            List<Object> next = new ArrayList<>();
            if ("*".equals(step)) {
                for (Object n : nodes) {
                    if (n instanceof List<?> arr) next.addAll((List<Object>) arr);
                }
            } else {
                for (Object n : nodes) {
                    if (n instanceof Map<?, ?> m) {
                        Object v = m.get(step);
                        if (v != null || m.containsKey(step)) next.add(v);
                    }
                }
            }
            nodes = next;
        }
        long c = 0;
        for (Object n : nodes) {
            switch (endpointType) {
                case "object" -> { if (n instanceof Map<?, ?>) c++; }
                case "array" -> { if (n instanceof List<?>) c++; }
                default -> c++;
            }
        }
        return c;
    }

    // ---------- Output files ----------

    public String outputExtension() {
        Map<String, Object> of = Json.asObject(config.get("outputFiles"));
        if (of == null) return ".png";
        String s = Json.asString(of.get("extension"));
        return s != null ? s : ".png";
    }

    /** Returns [width, height]. (0, 0) signals "skip dimension check". */
    public int[] expectedDimensions() {
        Map<String, Object> of = Json.asObject(config.get("outputFiles"));
        if (of == null) return new int[]{0, 0};
        List<Object> dim = Json.asArray(of.get("fixedDimensions"));
        if (dim == null || dim.size() < 2) return new int[]{0, 0};
        return new int[]{
            (int) numOr(dim.get(0), 0),
            (int) numOr(dim.get(1), 0),
        };
    }

    public List<Path> listOutputFiles(Path tsDir) throws IOException {
        String ext = outputExtension().toLowerCase(Locale.ROOT);
        List<Path> out = new ArrayList<>();
        try (var stream = Files.list(tsDir)) {
            stream.filter(p -> p.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(ext))
                .forEach(out::add);
        }
        out.sort(Comparator.naturalOrder());
        return out;
    }

    /** Returns [width, height, error_message_or_null]. (0, 0, null) = parser N/A. */
    public Object[] checkOutputFile(Path path) {
        Map<String, Object> of = Json.asObject(config.get("outputFiles"));
        if (of == null) return new Object[]{0, 0, null};

        // Magic
        String magicHex = Json.asString(of.get("magicHex"));
        if (magicHex != null && !magicHex.isEmpty()) {
            int offset = (int) numOr(of.get("magicOffset"), 0);
            byte[] expectedBytes;
            try {
                expectedBytes = hexToBytes(magicHex);
            } catch (IllegalArgumentException e) {
                return new Object[]{0, 0, "validator magicHex invalid: " + e.getMessage()};
            }
            try (RandomAccessFile raf = new RandomAccessFile(path.toFile(), "r")) {
                raf.seek(offset);
                byte[] got = new byte[expectedBytes.length];
                int read = raf.read(got);
                if (read < got.length) return new Object[]{0, 0, "short read for magic"};
                for (int i = 0; i < got.length; i++) {
                    if (got[i] != expectedBytes[i]) return new Object[]{0, 0, "bad magic bytes"};
                }
            } catch (IOException e) {
                return new Object[]{0, 0, e.getMessage()};
            }
        }

        String parser = Json.asString(of.get("dimensionParser"));
        if (parser == null || "fixed".equals(parser)) return new Object[]{0, 0, null};
        if ("png-ihdr".equals(parser)) {
            try {
                Png.Dimensions d = Png.read(path);
                return new Object[]{d.width(), d.height(), null};
            } catch (IOException e) {
                return new Object[]{0, 0, e.getMessage()};
            }
        }
        return new Object[]{0, 0, "unknown dimensionParser: " + parser};
    }

    // ---------- Manifest schema ----------

    public String manifestFilename() {
        Map<String, Object> om = Json.asObject(config.get("outputManifest"));
        if (om == null) return "output.json";
        String s = Json.asString(om.get("filename"));
        return s != null && !s.isEmpty() ? s : "output.json";
    }

    public List<String> validateManifestSchema(Object manifest) {
        Map<String, Object> om = Json.asObject(config.get("outputManifest"));
        if (om == null) return List.of();
        List<Object> fields = Json.asArray(om.get("requiredFields"));
        if (fields == null) return List.of();
        List<String> violations = new ArrayList<>();
        for (Object f : fields) {
            Map<String, Object> fm = Json.asObject(f);
            if (fm == null) continue;
            String path = Json.asString(fm.get("path"));
            String type = Json.asString(fm.get("type"));
            Object optional = fm.get("optional");
            boolean opt = optional instanceof Boolean b && b;
            checkPath(manifest, path, type, opt, violations);
        }
        return violations;
    }

    private static void checkPath(Object root, String pathExpr, String typeExpr,
                                  boolean optional, List<String> violations) {
        List<String> segs = parsePathSegments(pathExpr);
        visitPath(root, segs, typeExpr, optional, "$", violations);
    }

    private static List<String> parsePathSegments(String p) {
        List<String> out = new ArrayList<>();
        for (String part : p.split("\\.")) {
            String cur = part;
            while (cur.indexOf('[') >= 0) {
                int i = cur.indexOf('[');
                String head = cur.substring(0, i);
                if (!head.isEmpty()) out.add(head);
                int j = cur.indexOf(']');
                out.add("*");
                cur = cur.substring(j + 1);
            }
            if (!cur.isEmpty()) out.add(cur);
        }
        return out;
    }

    private static void visitPath(Object node, List<String> segs, String typeExpr,
                                  boolean optional, String crumb, List<String> violations) {
        if (segs.isEmpty()) {
            if (node == null && typeOptionIncludes(typeExpr, "null")) return;
            if (!matchesType(node, typeExpr)) {
                if (!(optional && node == null)) {
                    violations.add(crumb + ": expected " + typeExpr + ", got " + jsonTypeOf(node));
                }
            }
            return;
        }
        String seg = segs.get(0);
        List<String> rest = segs.subList(1, segs.size());
        if ("*".equals(seg)) {
            if (!(node instanceof List<?> arr)) {
                if (!optional) {
                    violations.add(crumb + ": expected array, got " + jsonTypeOf(node));
                }
                return;
            }
            int i = 0;
            for (Object item : arr) {
                visitPath(item, rest, typeExpr, optional, crumb + "[" + i + "]", violations);
                i++;
            }
            return;
        }
        if (!(node instanceof Map<?, ?> map)) {
            violations.add(crumb + ": expected object, got " + jsonTypeOf(node));
            return;
        }
        if (!map.containsKey(seg)) {
            if (!optional) violations.add(crumb + "." + seg + ": missing");
            return;
        }
        visitPath(map.get(seg), rest, typeExpr, optional, crumb + "." + seg, violations);
    }

    private static boolean typeOptionIncludes(String t, String target) {
        if (t == null) return false;
        for (String opt : t.split("\\|")) {
            if (opt.trim().equals(target)) return true;
        }
        return false;
    }

    private static boolean matchesType(Object v, String t) {
        if (t == null) return false;
        for (String opt : t.split("\\|")) {
            opt = opt.trim();
            switch (opt) {
                case "object":  if (v instanceof Map<?, ?>)  return true; break;
                case "array":   if (v instanceof List<?>)    return true; break;
                case "string":  if (v instanceof String)     return true; break;
                case "boolean": if (v instanceof Boolean)    return true; break;
                case "null":    if (v == null)               return true; break;
                case "integer":
                    if (v instanceof Boolean) break;
                    if (v instanceof Long || v instanceof Integer) return true;
                    if (v instanceof Double d && d == Math.floor(d)) return true;
                    break;
                case "number":
                    if (v instanceof Boolean) break;
                    if (v instanceof Number)  return true;
                    break;
            }
        }
        return false;
    }

    private static String jsonTypeOf(Object v) {
        if (v == null) return "null";
        if (v instanceof Boolean) return "boolean";
        if (v instanceof Number)  return "number";
        if (v instanceof String)  return "string";
        if (v instanceof List<?>) return "array";
        if (v instanceof Map<?, ?>) return "object";
        return v.getClass().getSimpleName();
    }

    // ---------- Counters ----------

    /** [ok, message, actualSucceeded, actualFailed]. message is null on success. */
    public Object[] validateCounters(Object manifest, long expectedCount) {
        Map<String, Object> m = Json.asObject(manifest);
        Map<String, Object> md = m == null ? null : Json.asObject(m.get("metadata"));
        Number aSuccN = md == null ? null : Json.asNumber(md.get("succeeded"));
        Number aFailN = md == null ? null : Json.asNumber(md.get("failed"));
        long actualSucceeded = aSuccN == null ? -1 : aSuccN.longValue();
        long actualFailed = aFailN == null ? -1 : aFailN.longValue();

        Map<String, Object> om = Json.asObject(config.get("outputManifest"));
        List<Object> rules = om == null ? null : Json.asArray(om.get("countersMatch"));
        if (rules == null) return new Object[]{true, null, actualSucceeded, actualFailed};

        for (Object r : rules) {
            Map<String, Object> rm = Json.asObject(r);
            if (rm == null) continue;
            String path = Json.asString(rm.get("path"));
            Object actual = navigatePath(manifest, path);
            Object expected = rm.get("equals");
            if (expected instanceof String s && "{expectedCount}".equals(s)) {
                expected = (long) expectedCount;
            }
            if (!jsonEquals(actual, expected)) {
                String msg = "output.json " + path + "=" + fmtJsonValue(actual)
                    + ", expected " + fmtJsonValue(expected);
                return new Object[]{false, msg, actualSucceeded, actualFailed};
            }
        }
        return new Object[]{true, null, actualSucceeded, actualFailed};
    }

    /** Stable cross-runner formatting for JSON values in error messages.
     *  Whole-number floats render as integer (so 8.0 → "8"). Matches
     *  the same rule applied in Python / Go / C++ / Rust runners. */
    static String fmtJsonValue(Object v) {
        if (v == null) return "null";
        if (v instanceof Boolean b) return b ? "true" : "false";
        if (v instanceof Long || v instanceof Integer) return v.toString();
        if (v instanceof Double d) {
            double dv = d;
            if (!Double.isNaN(dv) && !Double.isInfinite(dv)
                && dv == Math.floor(dv) && Math.abs(dv) < 1e17) {
                return Long.toString((long) dv);
            }
            return d.toString();
        }
        if (v instanceof Number n) return n.toString();
        if (v instanceof String s) return s;
        return v.toString();
    }

    private static Object navigatePath(Object root, String path) {
        Object node = root;
        for (String seg : path.split("\\.")) {
            if (!(node instanceof Map<?, ?> m)) return null;
            node = ((Map<?, ?>) m).get(seg);
        }
        return node;
    }

    private static boolean jsonEquals(Object a, Object b) {
        if (a instanceof Number an && b instanceof Number bn) {
            return an.doubleValue() == bn.doubleValue();
        }
        return java.util.Objects.equals(a, b);
    }

    // ---------- Error code mapping ----------

    public String errorCode(String kind) {
        Map<String, String> defaults = new LinkedHashMap<>();
        defaults.put("format", "PNG_FILE_UNREADABLE");
        defaults.put("dimensions", "PNG_DIMENSION_MISMATCH");
        defaults.put("count", "PNG_COUNT_MISMATCH");
        defaults.put("missing", "OUTPUT_JSON_MISSING");
        defaults.put("parseError", "OUTPUT_JSON_PARSE_ERROR");
        defaults.put("schema", "OUTPUT_JSON_SCHEMA_VIOLATION");
        defaults.put("counters", "MANIFEST_COUNTERS_MISMATCH");
        Map<String, Object> of = Json.asObject(config.get("outputFiles"));
        Map<String, Object> oc = Json.asObject(config.get("outputCount"));
        Map<String, Object> om = Json.asObject(config.get("outputManifest"));
        return switch (kind) {
            case "format" -> pick(of, "errorOnFormat", defaults.get(kind));
            case "dimensions" -> pick(of, "errorOnDimensions", defaults.get(kind));
            case "count" -> pick(oc, "errorOnMismatch", defaults.get(kind));
            case "missing" -> pick(om, "errorOnMissing", defaults.get(kind));
            case "parseError" -> pick(om, "errorOnParseError", defaults.get(kind));
            case "schema" -> pick(om, "errorOnSchemaViolation", defaults.get(kind));
            case "counters" -> pick(om, "errorOnCounters", defaults.get(kind));
            default -> defaults.get(kind);
        };
    }

    private static String pick(Map<String, Object> m, String key, String fallback) {
        if (m == null) return fallback;
        Object v = m.get(key);
        return v instanceof String s && !s.isEmpty() ? s : fallback;
    }

    // ---------- Helpers ----------

    private static double numOr(Object v, double dflt) {
        Number n = Json.asNumber(v);
        return n != null ? n.doubleValue() : dflt;
    }

    private static byte[] hexToBytes(String hex) {
        if ((hex.length() & 1) != 0) throw new IllegalArgumentException("odd hex length");
        byte[] out = new byte[hex.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int hi = Character.digit(hex.charAt(i * 2), 16);
            int lo = Character.digit(hex.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) throw new IllegalArgumentException("non-hex char");
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
    }
}
