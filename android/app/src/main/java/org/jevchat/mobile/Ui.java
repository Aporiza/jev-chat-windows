package org.jevchat.mobile;

import android.content.Context;
import android.text.InputFilter;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

final class Ui {
    private Ui() { }
    static int dp(Context c, int n) { return Math.round(n * c.getResources().getDisplayMetrics().density); }
    static LinearLayout column(Context c) {
        LinearLayout l = new LinearLayout(c); l.setOrientation(LinearLayout.VERTICAL);
        int p = dp(c, 12); l.setPadding(p, p, p, p); return l;
    }
    static TextView text(LinearLayout parent, String text) {
        TextView v = new TextView(parent.getContext()); v.setText(text); v.setTextSize(16);
        v.setTextColor(0xff17362f); v.setPadding(0, 8, 0, 8); parent.addView(v); return v;
    }
    static Button button(LinearLayout parent, String text, View.OnClickListener listener) {
        Button b = new Button(parent.getContext()); b.setText(text); b.setAllCaps(false);
        b.setMinHeight(dp(parent.getContext(), 48)); b.setOnClickListener(listener); parent.addView(b); return b;
    }
    static EditText edit(LinearLayout parent, String label, String value, int max) {
        TextView title = text(parent, label);
        EditText e = new EditText(parent.getContext()); e.setId(View.generateViewId()); title.setLabelFor(e.getId());
        e.setContentDescription(label); e.setHint(label); e.setText(value);
        e.setTextSize(16); e.setMinHeight(dp(parent.getContext(), 48));
        e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});
        e.setSaveEnabled(false); parent.addView(e); return e;
    }
}