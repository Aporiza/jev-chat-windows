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
            Ui.text(box, "这次想怎么回？仅本轮有效");
            Spinner reserve = new Spinner(box.getContext());
            if (displayed.deadline >= 0) {
                List<String> labels = new ArrayList<>();
                labels.add("接受时 · 未确认预留时间");
                for (int m = 0; m <= 30 && m <= displayed.deadline; m += 10) labels.add("预留 " + m + " 分钟");
                reserve.setAdapter(new ArrayAdapter<>(box.getContext(), android.R.layout.simple_spinner_dropdown_item, labels));
                box.addView(reserve);
            }
            Ui.button(box, "接受", v -> {
                int index = reserve.getSelectedItemPosition();
                s.decide(displayed, "accept", index <= 0 ? -1 : (index - 1) * 10);
            });
            Ui.button(box, "婉拒", v -> s.decide(displayed, "decline", -1));
            Ui.button(box, "先问清楚", v -> s.decide(displayed, "clarify", -1));
            Ui.button(box, "暂不回复", v -> s.decide(displayed, "wait", -1));
        }
        final Reply r = s.reply;
        if (r == null) return;
        if (!r.note.isEmpty()) Ui.text(box, r.note);
        for (int i = 0; i < r.candidates.size(); i++) {
            final int index = i;
            String title = i == 0 && !r.scope.isEmpty() && !r.uncertain ? "推荐 · " : (i + 1) + ". ";
            Ui.text(box, title + r.candidates.get(i));
            Ui.button(box, "复制候选 " + (i + 1), v -> s.copy(index, r));
            if (!s.voted && !r.scope.isEmpty()) Ui.button(box, "更像我 · " + (i + 1), v -> s.vote(r, index));
        }
        if (!r.scope.isEmpty()) Ui.button(box, "清除本次偏好", v -> s.forgetStyle());
    }
}
