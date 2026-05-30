package com.aiminitask.runner;

import java.nio.file.Path;
import java.util.List;
import java.util.Locale;

/** manifest.language → argv prefix. Mirrors Python/Go runners. */
public final class LangDispatch {
    private LangDispatch() {}

    public static List<String> buildCmd(String language, Path solutionDir, String entrypoint) {
        String epAbs = solutionDir.resolve(entrypoint).toAbsolutePath().toString();
        String lang = language == null ? "" : language.toLowerCase(Locale.ROOT);
        return switch (lang) {
            case "python", "python3" -> List.of("python3", epAbs);
            case "node" -> List.of("node", epAbs);
            case "java-jar" -> List.of("java", "-jar", epAbs);
            case "java" -> List.of("java", "-cp",
                solutionDir.resolve("build").toAbsolutePath().toString(), entrypoint);
            case "go", "cpp", "binary", "rust" -> List.of(epAbs);
            case "shell" -> isWindows()
                ? List.of("cmd", "/c", epAbs)
                : List.of("bash", epAbs);
            default -> throw new RuntimeException("unknown manifest.language: " + language);
        };
    }

    public static boolean isWindows() {
        return System.getProperty("os.name", "").toLowerCase(Locale.ROOT).contains("windows");
    }
}
