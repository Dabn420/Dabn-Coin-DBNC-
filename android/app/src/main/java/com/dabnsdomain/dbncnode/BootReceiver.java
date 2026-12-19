package com.dabnsdomain.dbncnode;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Starts the node when the phone turns on, or after the app is updated, if it was running before. */
public class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context ctx, Intent intent) {
        String action = intent.getAction();
        boolean boot = Intent.ACTION_BOOT_COMPLETED.equals(action);
        boolean updated = Intent.ACTION_MY_PACKAGE_REPLACED.equals(action);
        if ((boot && Node.autostart(ctx) && Node.wanted(ctx)) || (updated && Node.wanted(ctx))) {
            NodeService.start(ctx);
        }
    }
}
