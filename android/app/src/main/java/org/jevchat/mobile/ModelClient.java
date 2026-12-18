package org.jevchat.mobile;

import android.os.Handler;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.net.ssl.HttpsURLConnection;

/** One physical request at a time, even while an obsolete request is being disconnected. */
public final class ModelClient {
    public interface Callback { void done(Reply reply, String error); }
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final ExecutorService canceller = Executors.newSingleThreadExecutor();
    private final AtomicBoolean active = new AtomicBoolean();
    private volatile Job current;
    private static final class Job {
        volatile boolean cancelled;
        volatile HttpsURLConnection connection;
    }
    public boolean busy() { return active.get(); }
    public void cancel() {
        Job job = current;
        if (job != null) {
            job.cancelled = true;
            HttpsURLConnection c = job.connection;
            if (c != null) canceller.execute(c::disconnect);
        }
    }
    public boolean request(android.content.Context context, SettingsStore settings, String input,
                           String goal, String tone, NativeAdvisor.Plan plan, String memory,
                           Handler main, Callback cb) {
        if (!active.compareAndSet(false, true)) return false;
        Job job = new Job(); current = job;
        worker.execute(() -> {
            Reply reply = null;
            String error = "网络或服务失败；请检查设置后手动重试（未显示服务原文）";
            try {
                String endpoint, key, model;
                synchronized (settings) {
                    endpoint = settings.endpoint(); key = settings.key(); model = settings.model();
                }
                if (!SettingsStore.validEndpoint(endpoint) || job.cancelled) throw new IllegalArgumentException();
                if (key.isEmpty()) throw new IllegalArgumentException();
                Map<String, Object> payload = new LinkedHashMap<>();
                payload.put("model", model);
                payload.put("messages", Arrays.asList(message("system", plan == null ? Reply.SYSTEM : plan.prompt),
                        message("user", StrictJson.write(messageData(input, goal, tone)))));
                payload.put("response_format", java.util.Collections.singletonMap("type", "json_object"));
                String serialized = StrictJson.write(payload);
                if (serialized.contains(key)) throw new IllegalArgumentException();
                byte[] bytes = serialized.getBytes(StandardCharsets.UTF_8);
                HttpsURLConnection c = (HttpsURLConnection) new URL(endpoint).openConnection(); job.connection = c;
                c.setInstanceFollowRedirects(false); c.setConnectTimeout(12000); c.setReadTimeout(25000);
                c.setRequestMethod("POST"); c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                c.setRequestProperty("Authorization", "Bearer " + key);
                c.setFixedLengthStreamingMode(bytes.length);
                if (job.cancelled) throw new IllegalStateException();
                try (OutputStream out = c.getOutputStream()) { out.write(bytes); }
                int code = c.getResponseCode();
                if (code < 200 || code >= 300) {
                    error = "服务返回 HTTP " + code + "；不会跟随重定向，请手动检查配置并重试";
                    throw new IllegalStateException();
                }
                ByteArrayOutputStream buffer = new ByteArrayOutputStream();
                try (InputStream in = c.getInputStream()) {
                    byte[] part = new byte[4096]; int count;
                    while ((count = in.read(part)) != -1) {
                        if (job.cancelled || buffer.size() + count > 262144) throw new IllegalStateException();
                        buffer.write(part, 0, count);
                    }
                }
                Map<?, ?> response = (Map<?, ?>) StrictJson.parse(buffer.toString(StandardCharsets.UTF_8.name()));
                Map<?, ?> first = (Map<?, ?>) ((List<?>) response.get("choices")).get(0);
                Map<?, ?> message = (Map<?, ?>) first.get("message");
                error = "模型 JSON 或引用校验失败；未显示未经核验的候选";
                String content = (String) message.get("content");
                if (content == null || content.contains(key) || job.cancelled) throw new IllegalArgumentException();
                reply = plan == null ? Reply.parse(content, input)
                        : NativeAdvisor.finish(context, input, plan, content, memory);
            } catch (Exception ignored) {
                // Never print exceptions: provider bodies, URLs and keys are sensitive.
            } finally {
                if (job.connection != null) job.connection.disconnect();
                active.set(false);
            }
            Reply result = reply; String safeError = error;
            if (!job.cancelled) main.post(() -> cb.done(result, safeError));
        });
        return true;
    }
    private static Map<String, String> message(String role, String content) {
        Map<String, String> m = new LinkedHashMap<>(); m.put("role", role); m.put("content", content); return m;
    }
    private static Map<String, String> messageData(String input, String goal, String tone) {
        Map<String, String> m = new LinkedHashMap<>();
        m.put("chat_speakers_uncertain", input); m.put("goal", goal); m.put("tone", tone); return m;
    }
}