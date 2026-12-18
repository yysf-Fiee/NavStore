package org.navstore.android;

import java.io.*;
import java.nio.ByteBuffer;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

final class Binary {
    private Binary() {}

    static byte[] read(InputStream input, int maximum) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] chunk = new byte[8192];
        for (int count; (count = input.read(chunk)) != -1;) {
            if (count > maximum - output.size()) throw new IOException("文件超过大小限制。");
            output.write(chunk, 0, count);
        }
        return output.toByteArray();
    }

    static MessageDigest sha256() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException error) { throw new AssertionError(error); }
    }

    static void addTile(MessageDigest digest, int z, int x, int row, byte[] payload) {
        digest.update(ByteBuffer.allocate(12).putInt(z).putInt(x).putInt(row).array());
        digest.update(sha256().digest(payload));
    }

    static String hex(byte[] bytes) {
        StringBuilder result = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) {
            result.append(Character.forDigit((value & 255) >>> 4, 16));
            result.append(Character.forDigit(value & 15, 16));
        }
        return result.toString();
    }
}
