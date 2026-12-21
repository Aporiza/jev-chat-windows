package org.jevchat.mobile;

import android.content.Context;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.util.Map;

/** The shared Python policy receives no API key, screenshot or endpoint. Runs in this process. */
final class NativeAdvisor {
    private static synchronized PyObject module(Context context) {
        if (!Python.isStarted()) Python.start(new AndroidPlatform(context.getApplicationContext()));
        return Python.getInstance().getModule("core.native_reply");
    }

    static final class Plan {
        final String status, intent, prompt, note, chat, target;
        final int reserve, deadline;
        Plan(Map<?,?> map, String intent, int reserve) {
            chat = (String) map.get("chat");
            target = map.get("target") == null ? "" : (String) map.get("target");
            status = (String) map.get("status");
            prompt = (String) map.get("prompt");
            note = (String) map.get("note");
            deadline = map.get("deadline") == null ? -1 : ((Number) map.get("deadline")).intValue();
            this.intent = intent;
            this.reserve = reserve;
        }
    }

    static Plan plan(Context context, String input, String intent, int reserve) {
        return plan(context, input, intent, reserve, "", "");
    }

    static Plan plan(Context context, String input, String intent, int reserve, String nickname, String target) {
        String json = module(context).callAttr("mobile_plan", input, intent, reserve, nickname, target).toString();
        return new Plan((Map<?,?>) StrictJson.parse(json), intent, reserve);
    }

    static Reply finish(Context context, String input, Plan plan, String raw, String memory) {
        // Reject duplicate keys, invalid JSON and excessive nesting before crossing the bridge.
        StrictJson.parse(raw);
        String json = module(context).callAttr("mobile_finish", input, plan.intent,
                plan.reserve, raw, memory, plan.target).toString();
        return Reply.ranked(json, input);
    }

    static String prefer(Context context, String memory, Reply displayed, int index) {
        return module(context).callAttr("prefer", memory, displayed.scope,
                displayed.candidates.get(index), displayed.strategies.get(index)).toString();
    }

    private NativeAdvisor() { }
}
