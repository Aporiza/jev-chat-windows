package org.jevchat.mobile;

import android.widget.ArrayAdapter;
import android.widget.LinearLayout;
import android.widget.Spinner;
import java.util.ArrayList;
import java.util.List;

/** Both the activity and the floating window bind actions to the exact displayed result. */
final class ReplyControls {
    private ReplyControls() { }

    static void render(LinearLayout box, Session s) {
        NativeAdvisor.Plan displayed = s.decision;
        // Stable OCR notifications should not reset the user's pending time selection.
        if (displayed != null && box.getTag() == displayed) return;
        box.setTag(displayed);
        box.removeAllViews();
        if (displayed != null) {
            LinearLayout decision = Ui.card(box, "先确认意图 · 仅本轮有效", true);
            if (!displayed.target.isEmpty()) Ui.text(decision, "回复给 " + displayed.target);
            Spinner reserve = new Spinner(box.getContext());
            if (displayed.deadline >= 0) {
                List<String> labels = new ArrayList<>();
                labels.add("接受时 · 未确认预留时间");
                for (int m = 0; m <= 30 && m <= displayed.deadline; m += 10) labels.add("预留 " + m + " 分钟");
                reserve.setAdapter(new ArrayAdapter<>(box.getContext(), android.R.layout.simple_spinner_dropdown_item, labels));
                decision.addView(reserve);
            }
            LinearLayout primary = Ui.actions(decision);
            Ui.button(primary, "接受", v -> {
                int index = reserve.getSelectedItemPosition();
                s.decide(displayed, "accept", index <= 0 ? -1 : (index - 1) * 10);
            });
            Ui.button(primary, "婉拒", v -> s.decide(displayed, "decline", -1));
            LinearLayout secondary = Ui.actions(decision);
            Ui.button(secondary, "先问清楚", v -> s.decide(displayed, "clarify", -1));
            Ui.button(secondary, "暂不回复", v -> s.decide(displayed, "wait", -1));
        }
        final Reply r = s.reply;
        if (r == null) return;
        if (!r.note.isEmpty()) {
            String summary = r.uncertain ? "需要核对" : "本轮依据";
            Ui.text(Ui.card(box, summary + " · " + r.candidates.size() + " 条候选", r.uncertain), r.note);
        }
        for (int i = 0; i < r.candidates.size(); i++) {
            final int index = i;
            boolean primary = i == 0 && !r.scope.isEmpty() && !r.uncertain;
            LinearLayout card = Ui.card(box, primary ? "首选回复" : "候选 " + (i + 1), false);
            Ui.text(card, r.candidates.get(i)).setTextSize(18);
            LinearLayout actions = Ui.actions(card);
            Ui.button(actions, "复制候选 " + (i + 1), v -> s.copy(index, r));
            if (!s.voted && !r.scope.isEmpty()) Ui.button(actions, "更像我 · " + (i + 1), v -> s.vote(r, index));
        }
        if (!r.scope.isEmpty()) Ui.button(box, "清除本次偏好", v -> s.forgetStyle());
    }
}
