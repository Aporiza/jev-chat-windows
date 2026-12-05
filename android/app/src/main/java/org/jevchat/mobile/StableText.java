package org.jevchat.mobile;

/** Feed only fresh frame timestamps. Changes invalidate before becoming stable. */
public final class StableText {
    private String last = "";
    private int same;
    public boolean changed;
    public String offer(String text) {
        String next = text.trim();
        changed = !next.equals(last);
        same = changed ? 1 : same + 1;
        last = next;
        return same >= 2 && !next.isEmpty() ? next : null;
    }
    /** Keep the screen baseline (not the user's correction), require two NEW frames. */
    public void revalidate() { same = 0; }
    public void reset() { last = ""; same = 0; changed = true; }
}