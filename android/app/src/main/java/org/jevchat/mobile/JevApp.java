package org.jevchat.mobile;

import android.app.Application;

public final class JevApp extends Application {
    public Session session;
    @Override public void onCreate() { super.onCreate(); session = new Session(this); }
}