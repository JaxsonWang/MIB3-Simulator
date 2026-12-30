// WebView 的虚拟资源域只读取本机服务，传输使用模拟器专属 Unix socket，不建立外网连接
package me.i95.mib3simulator.link;

import android.net.LocalSocket;
import android.net.LocalSocketAddress;
import android.util.Log;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;

import java.io.BufferedInputStream;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.TreeMap;
import java.util.zip.GZIPInputStream;

final class LocalAssets {
    private static final int MAX_RESOURCE_SIZE = 16 * 1024 * 1024;
    private static final String HOST = "127.0.0.1:46142";
    private static final LocalSocketAddress ADDRESS = new LocalSocketAddress("aed_4420");

    static WebResourceResponse read(WebResourceRequest request) {
        String path = request.getUrl().getEncodedPath();
        // 本机服务只根据路径选文件，查询字符串由 WebView 自行处理
        if (!"GET".equals(request.getMethod()) || path == null || !path.startsWith("/")
                || path.length() > 4096 || !path.chars().allMatch(c -> c > 32 && c < 127)) {
            return error(400);
        }
        try (LocalSocket socket = new LocalSocket()) {
            socket.connect(ADDRESS);
            socket.setSoTimeout(10000);
            // WebView 66 对截获的视频流会自行按 Range 跳过起点，必须交给它完整的流
            String head = "GET " + path + " HTTP/1.1\r\nHost: " + HOST
                    + "\r\nConnection: keep-alive\r\n\r\n";
            socket.getOutputStream().write(head.getBytes(StandardCharsets.US_ASCII));
            // 主机保持连接直到 Android 完整收取响应，避免最后一段数据仍在 adb 通道时提前关闭
            return response(new BufferedInputStream(socket.getInputStream()));
        } catch (IOException | IllegalArgumentException e) {
            Log.e("AED-MMI", "本地资源读取失败", e);
            return error(503);
        }
    }

    private static WebResourceResponse error(int status) {
        return new WebResourceResponse("text/plain", "UTF-8", status, "Local asset unavailable",
                null, new ByteArrayInputStream(new byte[0]));
    }

    private static String line(InputStream in) throws IOException {
        StringBuilder text = new StringBuilder();
        while (text.length() < 8192) {
            int next = in.read();
            if (next < 0) throw new IOException("本地响应头不完整");
            if (next == '\n') return text.toString().trim();
            text.append((char) next);
        }
        throw new IOException("本地响应头超限");
    }

    private static WebResourceResponse response(InputStream body) throws IOException {
        String[] status = line(body).split(" ", 3);
        if (status.length != 3) throw new IOException("本地响应状态无效");
        Map<String, String> headers = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
        for (int count = 0; ; count++) {
            String header = line(body);
            if (header.isEmpty()) break;
            int colon = header.indexOf(':');
            if (count >= 32 || colon < 1) throw new IOException("本地响应头无效");
            headers.put(header.substring(0, colon), header.substring(colon + 1).trim());
        }
        headers.remove("Connection");
        String policy = headers.get("Content-Security-Policy");
        if (policy != null) {
            headers.put("Content-Security-Policy", policy.replace("object-src http://" + HOST + "/",
                    "object-src " + Routes.ORIGIN + "/"));
        }
        String content = headers.getOrDefault("Content-Type", "application/octet-stream");
        String mime = content.split(";", 2)[0];
        String charset = content.contains("charset=utf-8") ? "UTF-8" : null;
        int length = Integer.parseInt(headers.getOrDefault("Content-Length", "-1"));
        if (length < 0 || length > MAX_RESOURCE_SIZE) throw new IOException("本地资源长度无效");
        byte[] bytes = new byte[length];
        int offset = 0;
        while (offset < length) {
            int count = body.read(bytes, offset, length - offset);
            if (count < 0) throw new IOException("本地资源截断 " + offset + "/" + length);
            offset += count;
        }
        body = new ByteArrayInputStream(bytes);
        if ("gzip".equalsIgnoreCase(headers.remove("Content-Encoding"))) {
            headers.remove("Content-Length");
            body = new GZIPInputStream(body);
        }
        return new WebResourceResponse(mime, charset, Integer.parseInt(status[1]), status[2], headers, body);
    }
}
