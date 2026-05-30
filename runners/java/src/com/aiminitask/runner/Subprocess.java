package com.aiminitask.runner;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/** Subprocess execution with hard timeout. Uses JDK 21 virtual threads for IO drain. */
public final class Subprocess {
    private Subprocess() {}

    public record Result(
        List<String> cmd,
        String cwd,
        int exitCode,
        boolean timedOut,
        String stdoutTail,
        String stderrTail,
        double elapsedSeconds,
        boolean spawnFailed,
        String spawnError
    ) {}

    public static Result run(List<String> cmd, Path cwd, Map<String, String> envExtra,
                             Duration timeout) {
        ProcessBuilder pb = new ProcessBuilder(cmd);
        pb.directory(cwd.toFile());
        pb.redirectErrorStream(false);
        pb.environment().putAll(envExtra);

        long t0 = System.nanoTime();
        Process proc;
        try {
            proc = pb.start();
        } catch (IOException e) {
            return new Result(cmd, cwd.toString(), -1, false, "",
                "spawn failed: " + e.getMessage(), 0.0, true, e.getMessage());
        }

        ByteArrayOutputStream stdoutBuf = new ByteArrayOutputStream();
        ByteArrayOutputStream stderrBuf = new ByteArrayOutputStream();

        Thread tOut = Thread.ofVirtual().start(() -> drain(proc.getInputStream(), stdoutBuf));
        Thread tErr = Thread.ofVirtual().start(() -> drain(proc.getErrorStream(), stderrBuf));

        boolean timedOut = false;
        int exitCode;
        try {
            if (!proc.waitFor(timeout.toMillis(), TimeUnit.MILLISECONDS)) {
                timedOut = true;
                proc.destroyForcibly();
                proc.waitFor(2, TimeUnit.SECONDS);
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            timedOut = true;
            proc.destroyForcibly();
        }
        // Defend against the race where waitFor returns false but the process
        // exits just before isAlive() — guard with timedOut and trap
        // IllegalThreadStateException as -1.
        if (timedOut || proc.isAlive()) {
            exitCode = -1;
        } else {
            try {
                exitCode = proc.exitValue();
            } catch (IllegalThreadStateException e) {
                exitCode = -1;
            }
        }

        double elapsed = (System.nanoTime() - t0) / 1e9;
        try { tOut.join(2_000); } catch (InterruptedException ignored) {}
        try { tErr.join(2_000); } catch (InterruptedException ignored) {}

        return new Result(cmd, cwd.toString(), exitCode, timedOut,
            tail(stdoutBuf, 4096), tail(stderrBuf, 4096),
            roundN(elapsed, 4), false, "");
    }

    private static void drain(InputStream in, ByteArrayOutputStream sink) {
        byte[] buf = new byte[65536];
        try {
            int r;
            while ((r = in.read(buf)) > 0) sink.write(buf, 0, r);
        } catch (IOException ignored) {}
    }

    private static String tail(ByteArrayOutputStream buf, int n) {
        byte[] bytes = buf.toByteArray();
        int start = bytes.length > n ? bytes.length - n : 0;
        return new String(bytes, start, bytes.length - start, StandardCharsets.UTF_8);
    }

    public static double roundN(double n, int places) {
        double f = Math.pow(10, places);
        return Math.round(n * f) / f;
    }
    public static double round1(double n) { return Math.round(n * 10) / 10.0; }
}
