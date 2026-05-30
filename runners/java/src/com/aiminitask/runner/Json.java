package com.aiminitask.runner;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Minimal JSON model + recursive-descent parser + pretty writer.
 * Zero third-party dependencies. Handles object/array/string/number/bool/null
 * with insertion-order preservation. Strings support standard escapes plus
 * 4-hex BMP unicode escapes.
 */
public final class Json {
    private Json() {}

    // -------- Parser --------

    public static Object parse(String s) {
        // Strip optional UTF-8 BOM (U+FEFF). Windows IDEs often save files
        // with a BOM by default; rejecting them would needlessly break
        // candidate's manifest.json on Windows.
        if (!s.isEmpty() && s.charAt(0) == '﻿') {
            s = s.substring(1);
        }
        Parser p = new Parser(s);
        Object v = p.parseValue();
        p.skipWs();
        if (p.i < p.s.length()) {
            throw new RuntimeException("trailing data at byte " + p.i);
        }
        return v;
    }

    private static final class Parser {
        final String s;
        int i = 0;
        Parser(String s) { this.s = s; }

        void skipWs() {
            while (i < s.length()) {
                char c = s.charAt(i);
                if (c == ' ' || c == '\t' || c == '\n' || c == '\r') i++;
                else break;
            }
        }
        char peek() { return i < s.length() ? s.charAt(i) : '\0'; }

        Object parseValue() {
            skipWs();
            char c = peek();
            return switch (c) {
                case '{' -> parseObject();
                case '[' -> parseArray();
                case '"' -> parseString();
                case 't', 'f' -> parseBool();
                case 'n' -> parseNull();
                default -> {
                    if (c == '-' || (c >= '0' && c <= '9')) yield parseNumber();
                    throw new RuntimeException("unexpected char '" + c + "' at " + i);
                }
            };
        }

        Map<String, Object> parseObject() {
            i++; // consume {
            Map<String, Object> out = new LinkedHashMap<>();
            skipWs();
            if (peek() == '}') { i++; return out; }
            while (true) {
                skipWs();
                String k = parseString();
                skipWs();
                if (peek() != ':') throw new RuntimeException("expected ':' at " + i);
                i++;
                Object v = parseValue();
                out.put(k, v);
                skipWs();
                char c = peek();
                if (c == ',') { i++; continue; }
                if (c == '}') { i++; return out; }
                throw new RuntimeException("expected ',' or '}' at " + i);
            }
        }

        List<Object> parseArray() {
            i++;
            List<Object> out = new ArrayList<>();
            skipWs();
            if (peek() == ']') { i++; return out; }
            while (true) {
                Object v = parseValue();
                out.add(v);
                skipWs();
                char c = peek();
                if (c == ',') { i++; continue; }
                if (c == ']') { i++; return out; }
                throw new RuntimeException("expected ',' or ']' at " + i);
            }
        }

        String parseString() {
            if (peek() != '"') throw new RuntimeException("expected '\"' at " + i);
            i++;
            StringBuilder sb = new StringBuilder();
            while (i < s.length()) {
                char c = s.charAt(i++);
                if (c == '"') return sb.toString();
                if (c == '\\') {
                    if (i >= s.length()) throw new RuntimeException("escape at EOF");
                    char esc = s.charAt(i++);
                    switch (esc) {
                        case '"' -> sb.append('"');
                        case '\\' -> sb.append('\\');
                        case '/' -> sb.append('/');
                        case 'n' -> sb.append('\n');
                        case 'r' -> sb.append('\r');
                        case 't' -> sb.append('\t');
                        case 'b' -> sb.append('\b');
                        case 'f' -> sb.append('\f');
                        case 'u' -> {
                            if (i + 4 > s.length()) throw new RuntimeException("short \\u");
                            int code = Integer.parseInt(s.substring(i, i + 4), 16);
                            sb.append((char) code);
                            i += 4;
                        }
                        default -> throw new RuntimeException("bad escape \\" + esc);
                    }
                } else {
                    sb.append(c);
                }
            }
            throw new RuntimeException("unterminated string");
        }

        Boolean parseBool() {
            if (s.startsWith("true", i)) { i += 4; return Boolean.TRUE; }
            if (s.startsWith("false", i)) { i += 5; return Boolean.FALSE; }
            throw new RuntimeException("bad bool at " + i);
        }

        Object parseNull() {
            if (s.startsWith("null", i)) { i += 4; return null; }
            throw new RuntimeException("bad null at " + i);
        }

        Number parseNumber() {
            int start = i;
            if (peek() == '-') i++;
            while (i < s.length()) {
                char c = s.charAt(i);
                if ((c >= '0' && c <= '9') || c == '.' || c == 'e' || c == 'E'
                        || c == '+' || c == '-') i++;
                else break;
            }
            String slice = s.substring(start, i);
            try {
                // Prefer Long for integral; double otherwise
                if (slice.indexOf('.') < 0 && slice.indexOf('e') < 0 && slice.indexOf('E') < 0) {
                    return Long.parseLong(slice);
                }
                return Double.parseDouble(slice);
            } catch (NumberFormatException e) {
                throw new RuntimeException("bad number " + slice + ": " + e);
            }
        }
    }

    // -------- Writer (pretty, 2-space indent) --------

    public static String pretty(Object v) {
        StringBuilder sb = new StringBuilder();
        write(v, 0, sb);
        sb.append('\n');
        return sb.toString();
    }

    @SuppressWarnings("unchecked")
    private static void write(Object v, int indent, StringBuilder sb) {
        if (v == null) { sb.append("null"); return; }
        if (v instanceof Boolean b) { sb.append(b ? "true" : "false"); return; }
        if (v instanceof Number n) { writeNumber(n, sb); return; }
        if (v instanceof String s) { writeString(s, sb); return; }
        if (v instanceof List<?> arr) {
            if (arr.isEmpty()) { sb.append("[]"); return; }
            sb.append('[');
            for (int k = 0; k < arr.size(); k++) {
                if (k > 0) sb.append(',');
                sb.append('\n');
                pad(indent + 1, sb);
                write(arr.get(k), indent + 1, sb);
            }
            sb.append('\n');
            pad(indent, sb);
            sb.append(']');
            return;
        }
        if (v instanceof Map<?, ?> map) {
            if (map.isEmpty()) { sb.append("{}"); return; }
            sb.append('{');
            int k = 0;
            for (Map.Entry<?, ?> e : map.entrySet()) {
                if (k++ > 0) sb.append(',');
                sb.append('\n');
                pad(indent + 1, sb);
                writeString((String) e.getKey(), sb);
                sb.append(": ");
                write(e.getValue(), indent + 1, sb);
            }
            sb.append('\n');
            pad(indent, sb);
            sb.append('}');
            return;
        }
        throw new RuntimeException("cannot serialize " + v.getClass());
    }

    private static void writeNumber(Number n, StringBuilder sb) {
        if (n instanceof Long || n instanceof Integer) {
            sb.append(n.toString());
            return;
        }
        double d = n.doubleValue();
        if (Double.isFinite(d) && d == Math.floor(d) && Math.abs(d) < 1e17) {
            sb.append(Long.toString((long) d));
        } else {
            sb.append(Double.toString(d));
        }
    }

    private static void writeString(String s, StringBuilder sb) {
        sb.append('"');
        for (int j = 0; j < s.length(); j++) {
            char c = s.charAt(j);
            switch (c) {
                case '"' -> sb.append("\\\"");
                case '\\' -> sb.append("\\\\");
                case '\n' -> sb.append("\\n");
                case '\r' -> sb.append("\\r");
                case '\t' -> sb.append("\\t");
                case '\b' -> sb.append("\\b");
                case '\f' -> sb.append("\\f");
                default -> {
                    if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                    else sb.append(c);
                }
            }
        }
        sb.append('"');
    }

    private static void pad(int indent, StringBuilder sb) {
        for (int i = 0; i < indent * 2; i++) sb.append(' ');
    }

    // -------- Convenience accessors --------

    @SuppressWarnings("unchecked")
    public static Map<String, Object> asObject(Object v) {
        return v instanceof Map<?, ?> m ? (Map<String, Object>) m : null;
    }
    @SuppressWarnings("unchecked")
    public static List<Object> asArray(Object v) {
        return v instanceof List<?> l ? (List<Object>) l : null;
    }
    public static String asString(Object v) { return v instanceof String s ? s : null; }
    public static Number asNumber(Object v) { return v instanceof Number n ? n : null; }
    public static Boolean asBool(Object v) { return v instanceof Boolean b ? b : null; }

    public static Object get(Map<String, Object> obj, String key) {
        return obj == null ? null : obj.get(key);
    }
}
