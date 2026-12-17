package org.jevchat.mobile;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/** No arbitrary metadata API: chat, keys and free text cannot enter event rows. */
public final class Research {
    public enum Event { session_start, session_end, trial_start, trial_end, generate_start,
        generate_ok, generate_failed, generate_obsolete, copy, correct, manual_edit, outcome }
    public enum Outcome { success, failure, unknown, aborted }
    public boolean active, trial;
    public String condition = "C";
    private String session = "", trialId = "", caseId = "";
    private final StringBuilder rows = new StringBuilder();
    private long sequence, started, generation;
    private int available;
    public boolean full;
    private Boolean sessionSynthetic;
    Boolean sessionSynthetic() { return sessionSynthetic; }
    public void start(boolean consent, long now) {
        if (!consent || active) throw new IllegalStateException("需要明确同意");
        rows.setLength(0); sequence = 0; full = false; started = now;
        sessionSynthetic = null;
        session = UUID.randomUUID().toString(); active = true;
        emit(Event.session_start, now, -1, null);
    }
    public void begin(String id, long now) {
        if (!active || trial || !id.matches("(CASE|SYN)-[0-9]{4}")) throw new IllegalArgumentException("任务编号必须是 CASE-0001 或 SYN-0001 形状");
        boolean synthetic = id.startsWith("SYN-");
        if (sessionSynthetic != null && sessionSynthetic != synthetic)
            throw new IllegalArgumentException("不能混用 SYN 和 CASE 任务。请先结束并导出本会话，再开启新会话。");
        sessionSynthetic = synthetic;
        caseId = id; trialId = UUID.randomUUID().toString(); trial = true;
        generation = 0; available = 0;
        emit(Event.trial_start, now, -1, null);
    }
    public void condition(String next, long now) {
        if (!next.matches("[ABC]")) throw new IllegalArgumentException();
        end(Outcome.aborted, now); condition = next;
    }
    public void generated(long id, int count, Event event, long now) {
        if (!trial) return;
        generation = id; available = event == Event.generate_ok ? count : 0;
        emit(event, now, -1, null);
    }
    public void copy(long id, int index, long now) {
        if (trial && id == generation && index >= 0 && index < available) emit(Event.copy, now, index, null);
    }
    public void clearCandidates() { available = 0; }
    public void event(Event event, long now) {
        if (trial && (event == Event.correct || event == Event.manual_edit)) emit(event, now, -1, null);
    }
    public void end(Outcome outcome, long now) {
        if (!trial) return;
        if (outcome != Outcome.aborted) emit(Event.outcome, now, -1, outcome);
        emit(Event.trial_end, now, -1, outcome);
        trial = false; trialId = ""; caseId = ""; available = 0;
    }
    public void stop(long now) {
        if (!active) return;
        end(Outcome.aborted, now); emit(Event.session_end, now, -1, null); active = false;
    }
    private void emit(Event event, long now, int index, Outcome outcome) {
        if (!active || full) return;
        if (rows.length() > 2_000_000) { full = true; return; }
        Map<String, Object> row = new LinkedHashMap<>();
        row.put("schema", "mobile-v1"); row.put("platform", "android");
        row.put("session", session); row.put("trial", trialId); row.put("case_id", caseId);
        row.put("synthetic", caseId.startsWith("SYN-")); row.put("condition", condition);
        row.put("sequence", ++sequence); row.put("elapsed_ms", Math.max(0, now - started));
        row.put("event", event.name()); row.put("generation_id", generation);
        if (index >= 0) row.put("candidate_index", index);
        if (outcome != null) row.put("outcome", outcome.name());
        rows.append(StrictJson.write(row)).append('\n');
    }
    public String export() { return rows.toString(); }
}
