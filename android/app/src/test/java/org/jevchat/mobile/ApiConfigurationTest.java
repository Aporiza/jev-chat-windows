package org.jevchat.mobile;

import org.junit.Test;
import static org.junit.Assert.*;

public class ApiConfigurationTest {
    private static final String ENDPOINT = "https://example.invalid/v1/chat/completions";
    @Test public void newKeyRequiresExplicitConsent() {
        try {
            ApiConfiguration.validate(ENDPOINT, "synthetic", ENDPOINT, "synthetic", "synthetic-key", false, false);
            fail("must reject");
        } catch (IllegalArgumentException expected) { assertFalse(expected.getMessage().contains("synthetic-key")); }
        ApiConfiguration.validate(ENDPOINT, "synthetic", ENDPOINT, "synthetic", "synthetic-key", false, true);
    }
    @Test public void endpointAndModelChangesRequireConsentEvenWithoutKey() {
        assertTrue(ApiConfiguration.needsConsent(ENDPOINT, "synthetic", ENDPOINT + "/new", "synthetic", "", false));
        assertTrue(ApiConfiguration.needsConsent(ENDPOINT, "synthetic", ENDPOINT, "new-model", "", false));
    }
    @Test public void unchangedAndDeleteOnlyDoNotRequireConsent() {
        ApiConfiguration.validate(ENDPOINT, "synthetic", ENDPOINT, "synthetic", "", false, false);
        ApiConfiguration.validate(ENDPOINT, "synthetic", ENDPOINT, "synthetic", "synthetic-ignored", true, false);
        assertFalse(ApiConfiguration.needsConsent(ENDPOINT, "synthetic", " " + ENDPOINT + " ", " synthetic ", " ", false));
    }
    @Test public void deletionCannotBypassConsentForChangedEndpoint() {
        try {
            ApiConfiguration.validate(ENDPOINT, "synthetic", ENDPOINT + "/new", "synthetic", "", true, false);
            fail("must reject");
        } catch (IllegalArgumentException expected) { }
    }
    @Test public void endpointsCannotEmbedCredentialsOrUsePlaintext() {
        for (String endpoint : new String[]{"http://example.invalid", "https://key@example.invalid", "https://x/?key=synthetic",
                "https://x/#secret", "https://x:99999", "https://x:0", "https://x\n", "file:///tmp/key"})
            assertFalse(ApiConfiguration.validEndpoint(endpoint));
        assertTrue(ApiConfiguration.validEndpoint(ENDPOINT));
        assertTrue(ApiConfiguration.validEndpoint("https://example.invalid:8443/v1/chat/completions"));
    }
    @Test public void invalidKeyOrModelRejectedEvenWithConsent() {
        for (String key : new String[]{"synthetic\nkey", "synthetic\rkey", new String(new char[2049]).replace('\0', 'x')}) {
            try {
                ApiConfiguration.validate(ENDPOINT, "synthetic", ENDPOINT, "synthetic", key, false, true);
                fail("must reject");
            } catch (IllegalArgumentException expected) { }
        }
        try {
            ApiConfiguration.validate(ENDPOINT, "synthetic", ENDPOINT, " ", "", false, true);
            fail("must reject");
        } catch (IllegalArgumentException expected) { }
    }
}