package org.jevchat.mobile;

import org.junit.Test;
import java.util.Map;
import static org.junit.Assert.*;

public class CoreTest {
    @Test public void appendedOcrMustExtendTheWholePreviousScreen() {
        StableText s = new StableText();
        s.offer("小林：改到下午");
        s.offer("小林：改到下午\n小林：五点");
        assertTrue(s.appended);
        s.offer("小林：改到下午\n小林：五点");
        assertFalse(s.appended);
        s.offer("小林：改到下午\n小林：五点半");
        assertFalse(s.appended);
        s.offer("小林：五点半\n小林：改到明天");
        assertFalse(s.appended);
        s.reset();
        s.offer("别的聊天");
        assertFalse(s.appended);
    }

    @Test public void cooldownCanBeRescheduledExactlyOnceReady() {
        GenerationGate g = new GenerationGate();
        long id = g.begin(1000, "C", false, false);
        assertTrue(g.finish(id, 2000));
        assertEquals(4000, g.delayMillis(2000));
        assertEquals(1, g.delayMillis(5999));
        assertEquals(0, g.delayMillis(6000));
        assertTrue(g.begin(6000, "C", false, false) > id);
    }

    private static final String GOOD = "{\"action\":\"reply\",\"uncertain\":true,\"quotes\":[\"明天\"],\"candidates\":[\"好的\"]}";
    private void rejects(Runnable run) {
        try { run.run(); fail("must reject"); } catch (IllegalArgumentException expected) { }
    }
    @Test public void validEvidenceIsLiteral() {
        Reply reply = Reply.parse(GOOD, "明天见");
        assertEquals("好的", reply.candidates.get(0)); assertTrue(reply.uncertain);
    }
    @Test public void fabricatedQuoteRejected() { rejects(() -> Reply.parse(GOOD, "今天见")); }
    @Test public void duplicateFieldRejected() { rejects(() -> StrictJson.parse("{\"a\":1,\"a\":2}")); }
    @Test public void duplicateNullFieldRejected() { rejects(() -> StrictJson.parse("{\"a\":null,\"a\":2}")); }
    @Test public void markdownRejected() { rejects(() -> Reply.parse("```json\n" + GOOD + "```", "明天见")); }
    @Test public void trailingInputRejected() { rejects(() -> StrictJson.parse("{} {}")); }
    @Test public void probabilityFieldRejected() { rejects(() -> Reply.parse(GOOD.replace("true", "true,\"confidence\":0.9"), "明天见")); }
    @Test public void booleanMustBeBoolean() { rejects(() -> Reply.parse(GOOD.replace("true", "\"true\""), "明天见")); }
    @Test public void emptyQuoteRejected() { rejects(() -> Reply.parse(GOOD.replace("明天", ""), "明天见")); }
    @Test public void excessiveCandidatesRejected() {
        rejects(() -> Reply.parse(GOOD.replace("[\"好的\"]", "[\"1\",\"2\",\"3\",\"4\"]"), "明天见"));
    }
    @Test public void boundaryNeverProducesFollowup() {
        Reply reply = Reply.parse(GOOD, "明天不要再联系我");
        assertEquals("respect_boundary", reply.action); assertTrue(reply.candidates.isEmpty());
    }
    @Test public void modelBoundaryClearsCandidates() {
        assertTrue(Reply.parse(GOOD.replace("\"reply\"", "\"respect_boundary\""), "明天").candidates.isEmpty());
    }
    @Test public void waitHasNoCandidates() {
        assertTrue(Reply.parse(GOOD.replace("\"reply\"", "\"wait\""), "明天").candidates.isEmpty());
    }
    @Test public void jsonEscapesRoundtrip() {
        String text = "中文\n\t\"\\";
        assertEquals(text, StrictJson.parse(StrictJson.write(text)));
    }
    @Test public void malformedJsonRejected() {
        for (String x : new String[]{"{\"a\":1,}", "[1,]", "01", "NaN", "1e999", "\"a\nb\"", "\"\\uZZZZ\""})
            rejects(() -> StrictJson.parse(x));
    }
    @Test public void stableNeedsTwoFrames() {
        StableText stable = new StableText();
        assertNull(stable.offer("你好")); assertTrue(stable.changed);
        assertEquals("你好", stable.offer("你好")); assertFalse(stable.changed);
    }
    @Test public void changedFrameInvalidatesImmediately() {
        StableText stable = new StableText(); stable.offer("旧文字"); stable.offer("旧文字");
        assertNull(stable.offer("新文字")); assertTrue(stable.changed);
        assertEquals("新文字", stable.offer("新文字"));
    }
    @Test public void emptyFrameDoesNotBecomeAccepted() {
        StableText stable = new StableText(); assertNull(stable.offer("")); assertNull(stable.offer(" "));
    }
    @Test public void resetRequiresNewStability() {
        StableText stable = new StableText(); stable.offer("a"); stable.offer("a"); stable.reset(); assertNull(stable.offer("a"));
    }
    @Test public void cancellationRejectsLateResult() {
        GenerationGate gate = new GenerationGate(); long id = gate.begin(0, "C", false, false);
        gate.cancel(); assertFalse(gate.finish(id, 100));
    }
    @Test public void thirtySecondsIsTotalBudget() {
        GenerationGate gate = new GenerationGate(); long id = gate.begin(0, "B", false, false);
        assertTrue(gate.accepts(id, 29999)); assertFalse(gate.finish(id, 30000));
    }
    @Test public void previousResultCannotFinishNewGeneration() {
        GenerationGate gate = new GenerationGate(); long first = gate.begin(0, "C", false, false);
        gate.cancel(); long second = gate.begin(6000, "C", false, false);
        assertFalse(gate.finish(first, 6500)); assertTrue(gate.finish(second, 6500));
    }
    @Test public void onlyOneRequestAndRateLimited() {
        GenerationGate gate = new GenerationGate(); long id = gate.begin(0, "C", false, false);
        assertEquals(-1, gate.begin(6000, "C", false, false)); gate.finish(id, 100);
        assertEquals(-1, gate.begin(4000, "C", false, false)); assertTrue(gate.begin(5000, "C", false, false) > 0);
    }
    @Test public void manualConditionCannotStartNetwork() {
        GenerationGate gate = new GenerationGate();
        assertEquals(-1, gate.begin(0, "A", false, false)); assertEquals(-1, gate.begin(0, "A", true, true));
        assertFalse(gate.busy());
    }
    @Test public void studyRequiresActiveTrial() {
        assertFalse(GenerationGate.allowed("B", true, false)); assertFalse(GenerationGate.allowed("C", true, false));
        assertTrue(GenerationGate.allowed("B", true, true)); assertTrue(GenerationGate.allowed("C", true, true));
    }
    @Test public void normalUseDoesNotLog() {
        Research r = new Research(); r.event(Research.Event.manual_edit, 1); r.copy(1, 0, 2); assertEquals("", r.export());
    }
    @Test public void studyConsentRequired() {
        try { new Research().start(false, 0); fail(); } catch (IllegalStateException expected) { }
    }
    @Test public void freeTextCannotBeTaskId() {
        Research r = new Research(); r.start(true, 0); rejects(() -> r.begin("秘密聊天或sk-test", 1));
        assertFalse(r.export().contains("秘密")); assertFalse(r.export().contains("sk-test"));
    }
    @Test public void trialCategoryLockedUntilNextSession() {
        for (String first : new String[]{"SYN-", "CASE-"}) {
            String other = first.equals("SYN-") ? "CASE-" : "SYN-";
            Research r = new Research();
            r.start(true, 0);
            r.begin(first + "0001", 10);
            r.end(Research.Outcome.aborted, 20);
            String before = r.export();
            rejects(() -> r.begin(other + "0002", 30));
            assertFalse(r.trial);
            assertEquals(before, r.export());
            r.begin(first + "0002", 40);
            r.stop(50);
            r.start(true, 60);
            r.begin(other + "0003", 70);
            assertTrue(r.trial);
        }
    }
    @Test public void exportHasOnlyMobileWhitelist() {
        Research r = new Research(); r.start(true, 0); r.begin("SYN-0001", 10);
        r.generated(9, 0, Research.Event.generate_start, 20);
        r.generated(9, 1, Research.Event.generate_ok, 30); r.copy(9, 0, 40);
        r.end(Research.Outcome.unknown, 50); r.stop(60);
        java.util.Set<String> fields = new java.util.HashSet<>(java.util.Arrays.asList("schema", "platform", "session", "trial", "case_id", "synthetic", "condition", "sequence", "elapsed_ms", "event", "generation_id", "candidate_index", "outcome"));
        for (String row : r.export().split("\n")) {
            Map<?, ?> m = (Map<?, ?>) StrictJson.parse(row);
            assertTrue(fields.containsAll(m.keySet())); assertEquals("mobile-v1", m.get("schema")); assertEquals("android", m.get("platform"));
        }
        assertFalse(r.export().contains("\"success\""));
    }
    @Test public void copyIsNotSuccessAndObsoleteCopyRejected() {
        Research r = new Research(); r.start(true, 0); r.begin("SYN-0001", 1);
        r.generated(1, 1, Research.Event.generate_ok, 2); r.copy(1, 0, 3);
        r.clearCandidates(); String before = r.export(); r.copy(1, 0, 4);
        assertEquals(before, r.export()); assertFalse(r.export().contains("outcome"));
    }
    @Test public void conditionChangeAbortsTrial() {
        Research r = new Research(); r.start(true, 0); r.begin("CASE-0001", 1); r.condition("A", 2);
        assertFalse(r.trial); assertTrue(r.export().contains("aborted")); assertEquals("A", r.condition);
    }
    @Test public void paddedRowsAndPixelStrideAndBufferOffset() {
        java.nio.ByteBuffer b = java.nio.ByteBuffer.allocate(80); b.position(4);
        b.put(4 + 24 + 8, (byte) 0x12); b.put(4 + 24 + 9, (byte) 0x34); b.put(4 + 24 + 10, (byte) 0x56);
        assertArrayEquals(new int[]{0xff123456}, PixelFrame.crop(b, 8, 24, 1, 1, 1, 1));
        assertEquals(4, b.position());
    }
    @Test public void truncatedPixelPlaneRejected() {
        rejects(() -> PixelFrame.crop(java.nio.ByteBuffer.allocate(3), 4, 4, 0, 0, 1, 1));
    }
    @Test public void impossiblePixelStrideRejected() {
        rejects(() -> PixelFrame.crop(java.nio.ByteBuffer.allocate(32), 2, 16, 0, 0, 1, 1));
    }
}
