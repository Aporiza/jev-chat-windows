package org.jevchat.mobile;

import android.content.Context;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

/** Exercise the packaged Python runtime, not a Java test double. No key or network. */
@RunWith(AndroidJUnit4.class)
public final class NativeAdvisorTest {
    private final Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();

    @Test public void guardedPlanAndTimeBudget() {
        assertEquals("boundary", NativeAdvisor.plan(context, "对方：先不用回我", "", -1).status);
        assertEquals("wait", NativeAdvisor.plan(context, "对方：晚安\n我：好梦", "", -1).status);
        String input = "对方：下午两点到四点能帮我守展台吗？\n我：三点半我得去接讲师\n对方：能帮我顶到几点？";
        NativeAdvisor.Plan plan = NativeAdvisor.plan(context, input, "", -1);
        assertEquals("decision", plan.status);
        assertEquals(930, plan.deadline);
        NativeAdvisor.Plan accept = NativeAdvisor.plan(context, input, "accept", 10);
        assertTrue(accept.prompt.contains("15:20"));
        String raw = "{\"action\":\"reply\",\"uncertain\":false,\"quotes\":[\"接讲师\"],"
                + "\"candidates\":[\"我能帮到15:30\",\"我能帮到15:20\"]}";
        Reply r = NativeAdvisor.finish(context, input, accept, raw, "{}");
        assertEquals(1, r.candidates.size());
        assertEquals("我能帮到15:20", r.candidates.get(0));
    }

    @Test public void estimatedArrivalDoesNotCreateAnAppointment() {
        String input = "我：八点一起出门？\n对方：晚点吧，还在外面。\n我：你几点回来？\n对方：九点左右到。";
        String raw = "{\"action\":\"reply\",\"uncertain\":false,\"quotes\":[\"九点左右到\"],"
                + "\"candidates\":[\"我九点准时去找你\",\"还是八点出门\",\"到了叫我吧\"]}";
        Reply r = NativeAdvisor.finish(context, input, NativeAdvisor.plan(context, input, "", -1), raw, "{}");
        assertEquals(1, r.candidates.size());
        assertEquals("到了叫我吧", r.candidates.get(0));
    }

    @Test public void selectGroupSpeakerBeforeRequest() {
        String input = "小林：@小禾 车票拿到了吗？\n小雨：我今晚八点到";
        NativeAdvisor.Plan focus = NativeAdvisor.plan(context, input, "", -1, "小禾", "");
        assertEquals("小林", focus.target);
        assertEquals("小林：车票拿到了吗？",focus.chat);
        String json = "{\"action\":\"reply\",\"uncertain\":false,\"quotes\":[\"车票\"],"
                + "\"candidates\":[\"@小雨 收到\",\"我去确认一下\"]}";
        Reply result = NativeAdvisor.finish(context, focus.chat, focus, json, "{}");
        assertEquals(1,result.candidates.size());
        assertEquals("我去确认一下",result.candidates.get(0));
        assertEquals("wait",NativeAdvisor.plan(context,input,"",-1,"小余","").status);
        assertEquals("wait",NativeAdvisor.plan(context,"小林：@小禾 来吗？\n小雨：@小禾 在吗？","",-1,"小禾","").status);
    }

    @Test public void sharedRankingAndStyle() {
        String input = "采访九点，彩排十点；采访几点？";
        String raw = "{\"action\":\"reply\",\"uncertain\":false,\"quotes\":[\"采访九点\"],"
                + "\"candidates\":[{\"strategy\":\"direct\",\"text\":\"采访十点\"},"
                + "{\"strategy\":\"explain\",\"text\":\"采访九点\"}]}";
        Reply r = NativeAdvisor.finish(context, input, NativeAdvisor.plan(context, input, "", -1), raw, "{}");
        assertEquals(1, r.candidates.size());
        assertEquals("采访九点", r.candidates.get(0));
        String memory = NativeAdvisor.prefer(context, "{}", r, 0);
        assertTrue(memory.contains("weights"));
        assertFalse(memory.contains("采访"));
        assertEquals("explain", r.strategies.get(0));
    }
}
