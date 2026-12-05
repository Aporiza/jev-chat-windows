package org.jevchat.mobile;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.net.URI;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

public final class SettingsStore {
    public static final String DEFAULT_ENDPOINT = "https://api.openai.com/v1/chat/completions";
    private final SharedPreferences prefs;
    private static final String ALIAS = "jev-mobile-api-v1";
    public SettingsStore(Context context) { prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE); }
    public String endpoint() { return prefs.getString("endpoint", DEFAULT_ENDPOINT); }
    public String model() { return prefs.getString("model", "gpt-6-astra"); }
    public boolean hasKey() { return prefs.contains("ciphertext"); }
    public static boolean validEndpoint(String endpoint) {
        try {
            URI uri = new URI(endpoint);
            return "https".equalsIgnoreCase(uri.getScheme()) && uri.getHost() != null
                    && uri.getUserInfo() == null && uri.getFragment() == null && uri.getQuery() == null;
        } catch (Exception e) { return false; }
    }
    private SecretKey secret() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore"); ks.load(null);
        if (!ks.containsAlias(ALIAS)) {
            KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            gen.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            gen.generateKey();
        }
        return (SecretKey) ks.getKey(ALIAS, null);
    }
    public String key() throws Exception {
        if (!hasKey()) return "";
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, secret(), new GCMParameterSpec(128, Base64.decode(prefs.getString("iv", ""), Base64.NO_WRAP)));
        return new String(cipher.doFinal(Base64.decode(prefs.getString("ciphertext", ""), Base64.NO_WRAP)), java.nio.charset.StandardCharsets.UTF_8);
    }
    public void save(String endpoint, String model, String newKey, boolean delete) throws Exception {
        if (!validEndpoint(endpoint) || model.trim().isEmpty() || model.length() > 150 || newKey.contains("\n") || newKey.contains("\r"))
            throw new IllegalArgumentException("配置无效");
        SharedPreferences.Editor e = prefs.edit().putString("endpoint", endpoint).putString("model", model.trim());
        // Changing destination must never silently reuse credentials for a different host.
        if (delete || !endpoint.equals(endpoint())) e.remove("ciphertext").remove("iv");
        if (!delete && !newKey.isEmpty()) {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding"); cipher.init(Cipher.ENCRYPT_MODE, secret());
            byte[] encrypted = cipher.doFinal(newKey.getBytes(java.nio.charset.StandardCharsets.UTF_8));
            e.putString("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP));
            e.putString("ciphertext", Base64.encodeToString(encrypted, Base64.NO_WRAP));
        }
        if (!e.commit()) throw new IllegalStateException("保存失败");
    }
}