package com.aiminitask.runner;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Path;

/** PNG header parsing — reads only the first 24 bytes. Zero third-party deps. */
public final class Png {
    private Png() {}

    private static final byte[] MAGIC = {
        (byte) 0x89, 'P', 'N', 'G', 0x0d, 0x0a, 0x1a, 0x0a,
    };

    public record Dimensions(int width, int height) {}

    /** Read width/height from a PNG file. Throws if magic is wrong or IHDR missing. */
    public static Dimensions read(Path path) throws IOException {
        byte[] header = new byte[24];
        try (var in = Files.newInputStream(path)) {
            int total = 0;
            while (total < header.length) {
                int r = in.read(header, total, header.length - total);
                if (r < 0) throw new IOException("short read: only got " + total + " bytes");
                total += r;
            }
        }
        for (int i = 0; i < MAGIC.length; i++) {
            if (header[i] != MAGIC[i]) throw new IOException("bad PNG magic");
        }
        if (header[12] != 'I' || header[13] != 'H' || header[14] != 'D' || header[15] != 'R') {
            throw new IOException("not IHDR chunk");
        }
        ByteBuffer bb = ByteBuffer.wrap(header).order(ByteOrder.BIG_ENDIAN);
        int width = bb.getInt(16);
        int height = bb.getInt(20);
        return new Dimensions(width, height);
    }
}
