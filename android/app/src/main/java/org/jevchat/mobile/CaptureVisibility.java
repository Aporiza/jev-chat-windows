package org.jevchat.mobile;

/** Main-thread state, with a supplied monotonic clock for callback-order regression tests. */
public final class CaptureVisibility {
    public static final long TRANSITION_MS = 2000;
    private boolean sharedVisible = true, controlsVisible;
    private long openingUntil = -1, lossAfter = -1;

    public void openingControls(long now) { openingUntil = now + TRANSITION_MS; }
    public void controlsStarted() { controlsVisible = true; openingUntil = -1; }
    public void controlsStopped(long now) {
        controlsVisible = false;
        openingUntil = -1;
        // onStop may arrive before the projection's visible=true callback.
        if (!sharedVisible) lossAfter = now + TRANSITION_MS;
    }
    public void sharedVisibility(boolean visible, long now) {
        sharedVisible = visible;
        if (visible) lossAfter = -1;
        else if (lossAfter < 0) lossAfter = now + TRANSITION_MS;
    }
    public boolean controlsActive(long now) { return controlsVisible || now < openingUntil; }
    public boolean canSample(long now) { return sharedVisible && !controlsActive(now); }
    public boolean contextLost(long now) {
        return !sharedVisible && !controlsActive(now) && lossAfter >= 0 && now >= lossAfter;
    }
    public void acknowledgeLoss() { lossAfter = -1; }
}