package org.jevchat.mobile;

/** Main-thread policy, clock supplied by caller for deterministic offline tests. */
public final class GenerationGate {
    private long token, deadline, lastStart = -10000;
    private boolean busy;
    public long delayMillis(long now) { return Math.max(0L, 5000 - (now - lastStart)); }
    public long begin(long now, String condition, boolean trialRequired, boolean trialActive) {
        if (!allowed(condition, trialRequired, trialActive) || busy || delayMillis(now) > 0) return -1;
        busy = true; deadline = now + 30000; lastStart = now;
        return ++token;
    }
    public static boolean allowed(String condition, boolean research, boolean trial) {
        return !condition.equals("A") && (!research || trial);
    }
    public boolean accepts(long id, long now) { return busy && id == token && now < deadline; }
    public boolean finish(long id, long now) {
        boolean valid = accepts(id, now);
        if (id == token) busy = false;
        return valid;
    }
    public void cancel() { token++; busy = false; }
    public boolean busy() { return busy; }
}