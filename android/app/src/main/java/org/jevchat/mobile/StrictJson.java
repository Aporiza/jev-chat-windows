package org.jevchat.mobile;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Small bounded RFC-8259 reader: duplicate keys and trailing input are errors. */
public final class StrictJson {
    private final String text;
    private int at;
    private StrictJson(String text) { this.text = text; }
    public static Object parse(String text) {
        if (text == null || text.length() > 262144) throw bad();
        StrictJson p = new StrictJson(text);
        Object result = p.value(0);
        p.space();
        if (p.at != text.length()) throw bad();
        return result;
    }
    private static IllegalArgumentException bad() { return new IllegalArgumentException("JSON 格式无效"); }
    private void space() {
        while (at < text.length() && " \t\n\r".indexOf(text.charAt(at)) >= 0) at++;
    }
    private boolean take(char c) {
        space();
        if (at < text.length() && text.charAt(at) == c) { at++; return true; }
        return false;
    }
    private Object value(int depth) {
        space();
        if (depth > 24 || at >= text.length()) throw bad();
        char c = text.charAt(at);
        if (c == '"') return string();
        if (take('{')) {
            Map<String, Object> m = new LinkedHashMap<>();
            if (take('}')) return m;
            do {
                space();
                if (at >= text.length() || text.charAt(at) != '"') throw bad();
                String key = string();
                if (m.containsKey(key) || !take(':')) throw bad();
                m.put(key, value(depth + 1));
                if (take('}')) return m;
            } while (take(','));
            throw bad();
        }
        if (take('[')) {
            List<Object> list = new ArrayList<>();
            if (take(']')) return list;
            do {
                list.add(value(depth + 1));
                if (take(']')) return list;
            } while (take(','));
            throw bad();
        }
        for (String word : new String[]{"true", "false", "null"}) {
            if (text.startsWith(word, at)) {
                at += word.length();
                return word.equals("null") ? null : Boolean.valueOf(word);
            }
        }
        int begin = at;
        while (at < text.length() && "-+0123456789.eE".indexOf(text.charAt(at)) >= 0) at++;
        String n = text.substring(begin, at);
        if (!n.matches("-?(0|[1-9][0-9]*)(\\.[0-9]+)?([eE][+-]?[0-9]+)?")) throw bad();
        try {
            double number = Double.parseDouble(n);
            if (!Double.isFinite(number)) throw bad();
            return number;
        } catch (NumberFormatException e) { throw bad(); }
    }
    private String string() {
        at++;
        StringBuilder b = new StringBuilder();
        while (at < text.length()) {
            char c = text.charAt(at++);
            if (c == '"') return b.toString();
            if (c < 32) throw bad();
            if (c == '\\') {
                if (at >= text.length()) throw bad();
                char e = text.charAt(at++);
                int i = "\"\\/bfnrt".indexOf(e);
                if (i >= 0) c = "\"\\/\b\f\n\r\t".charAt(i);
                else if (e == 'u' && at + 4 <= text.length()) {
                    String hex = text.substring(at, at + 4);
                    if (!hex.matches("[a-fA-F0-9]{4}")) throw bad();
                    c = (char) Integer.parseInt(hex, 16); at += 4;
                } else throw bad();
            }
            b.append(c);
        }
        throw bad();
    }
    public static String write(Object value) {
        if (value == null) return "null";
        if (value instanceof Boolean || value instanceof Number) return value.toString();
        if (value instanceof String) {
            StringBuilder b = new StringBuilder("\"");
            for (char c : ((String) value).toCharArray()) {
                if (c == '"' || c == '\\') b.append('\\').append(c);
                else if (c < 32) b.append(String.format(java.util.Locale.ROOT, "\\u%04x", (int) c));
                else b.append(c);
            }
            return b.append('"').toString();
        }
        StringBuilder b = new StringBuilder();
        if (value instanceof Map) {
            b.append('{');
            for (Map.Entry<?, ?> e : ((Map<?, ?>) value).entrySet()) {
                if (b.length() > 1) b.append(',');
                b.append(write(e.getKey().toString())).append(':').append(write(e.getValue()));
            }
            return b.append('}').toString();
        }
        if (value instanceof Iterable) {
            b.append('[');
            for (Object item : (Iterable<?>) value) {
                if (b.length() > 1) b.append(',');
                b.append(write(item));
            }
            return b.append(']').toString();
        }
        throw bad();
    }
    private StrictJson() { text = ""; }
}