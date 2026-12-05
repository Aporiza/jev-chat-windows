package org.jevchat.mobile;

import org.junit.Test;
import static org.junit.Assert.*;

public class CaptureVisibilityTest {
    @Test public void repeatedVisibleFromSurfaceReattachIsNotContextTransition() {
        CaptureVisibility v = new CaptureVisibility();
        assertFalse(v.sharedVisibility(true, 0));
        assertFalse(v.sharedVisibility(true, 250));
        assertTrue(v.canSample(251));
        assertTrue(v.sharedVisibility(false, 500));
        assertFalse(v.sharedVisibility(false, 600));
        assertTrue(v.sharedVisibility(true, 700));
        assertFalse(v.sharedVisibility(true, 750));
        assertTrue(v.canSample(751));
    }
    @Test public void visibilityFalseBeforeActivityStartPreservesContext() {
        CaptureVisibility v = new CaptureVisibility();
        v.sharedVisibility(false, 0);
        assertFalse(v.canSample(1)); assertFalse(v.contextLost(1));
        v.controlsStarted();
        assertFalse(v.contextLost(10000)); assertFalse(v.canSample(10000));
    }
    @Test public void activityStartBeforeVisibilityFalsePreservesContext() {
        CaptureVisibility v = new CaptureVisibility(); v.controlsStarted();
        v.sharedVisibility(false, 50); assertFalse(v.contextLost(10000));
    }
    @Test public void overlayEntryMarksIntentBeforeLifecycle() {
        CaptureVisibility v = new CaptureVisibility(); v.openingControls(0);
        assertFalse(v.canSample(1)); v.sharedVisibility(false, 10);
        v.controlsStarted(); assertFalse(v.contextLost(5000));
    }
    @Test public void onStopBeforeVisibleReturnHasGraceButNotUnlimitedRetention() {
        CaptureVisibility v = new CaptureVisibility(); v.controlsStarted(); v.sharedVisibility(false, 0);
        v.controlsStopped(5000); assertFalse(v.contextLost(5001));
        v.sharedVisibility(true, 5100); assertTrue(v.canSample(5101)); assertFalse(v.contextLost(9000));
        v.sharedVisibility(false, 10000); assertTrue(v.contextLost(12000));
    }
    @Test public void trueContextLossExpiresAndIsAcknowledgedOnce() {
        CaptureVisibility v = new CaptureVisibility(); v.sharedVisibility(false, 0);
        assertFalse(v.contextLost(1999)); assertTrue(v.contextLost(2000));
        v.acknowledgeLoss(); assertFalse(v.contextLost(2001)); assertFalse(v.canSample(2001));
    }
    @Test public void failedControlLaunchDoesNotSuppressCaptureForever() {
        CaptureVisibility v = new CaptureVisibility(); v.openingControls(0);
        assertFalse(v.canSample(1999)); assertTrue(v.canSample(2000));
    }
    @Test public void returningRequiresTwoNewFramesAgainstOriginalOcrNotCorrection() {
        StableText stable = new StableText(); stable.offer("原始识别"); stable.offer("原始识别");
        stable.revalidate();
        assertNull(stable.offer("原始识别")); assertFalse(stable.changed);
        assertEquals("原始识别", stable.offer("原始识别")); assertFalse(stable.changed);
    }
    @Test public void changedScreenOnReturnInvalidatesOnFirstFrame() {
        StableText stable = new StableText(); stable.offer("旧聊天"); stable.offer("旧聊天");
        stable.revalidate(); assertNull(stable.offer("新聊天")); assertTrue(stable.changed);
    }
}