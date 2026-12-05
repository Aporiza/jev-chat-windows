package org.jevchat.mobile;

import java.nio.ByteBuffer;

/** RGBA plane conversion without assuming packed rows or a zero buffer position. */
public final class PixelFrame {
    private PixelFrame() { }
    public static int[] crop(ByteBuffer bytes, int pixelStride, int rowStride,
                             int x, int y, int width, int height) {
        if (pixelStride < 4 || rowStride < (x + width) * pixelStride || x < 0 || y < 0 || width < 1 || height < 1)
            throw new IllegalArgumentException("像素布局无效");
        int base = bytes.position();
        long end = (long) base + (long) (y + height - 1) * rowStride + (long) (x + width - 1) * pixelStride + 3;
        if (end >= bytes.limit() || (long) width * height > 1280L * 1280L) throw new IllegalArgumentException("像素范围无效");
        int[] out = new int[width * height];
        for (int j = 0; j < height; j++) for (int i = 0; i < width; i++) {
            int offset = base + (y + j) * rowStride + (x + i) * pixelStride;
            out[j * width + i] = 0xff000000 | ((bytes.get(offset) & 255) << 16)
                    | ((bytes.get(offset + 1) & 255) << 8) | (bytes.get(offset + 2) & 255);
        }
        return out;
    }
}