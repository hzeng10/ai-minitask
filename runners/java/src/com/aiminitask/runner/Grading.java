package com.aiminitask.runner;

import java.util.Map;

/** 6-level grading + numeric base score + unfamiliar-language bonus. */
public final class Grading {
    private Grading() {}

    public static final String[] ORDER = {"S", "A", "B", "C", "D", "FAIL"};
    public static final String FAIL_MESSAGE_CN = "本次考题不通过，请继续加强练习！加油！";

    public static int rank(String g) {
        for (int i = 0; i < ORDER.length; i++) if (ORDER[i].equals(g)) return i;
        return 99;
    }
    public static String fromRank(int r) {
        return (r >= 0 && r < ORDER.length) ? ORDER[r] : "FAIL";
    }

    /** baseScore: S=100, A=90, B=80, C=70, D=60; null for FAIL. */
    public static Long baseScore(String grade) {
        return switch (grade) {
            case "S" -> 100L;
            case "A" -> 90L;
            case "B" -> 80L;
            case "C" -> 70L;
            case "D" -> 60L;
            default -> null;
        };
    }

    public static String gradeFromElapsed(double seconds, Map<String, Double> thresholds) {
        for (String letter : new String[]{"S", "A", "B", "C", "D"}) {
            Double t = thresholds.get(letter);
            if (t != null && seconds < t) return letter;
        }
        return "FAIL";
    }
}
