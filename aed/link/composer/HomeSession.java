// 仅绑定专用模拟器内原厂桌面的主进程，各实例的广播和显示资源随其 Activity 回收
package me.i95.mib3simulator.link;

import android.Manifest;
import android.app.Activity;
import android.app.Application;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.widget.Toast;

public final class HomeSession implements Application.ActivityLifecycleCallbacks {
    private static final String TAG = "AED-Layers";
    private static final String STATUS = Routes.PACKAGE + ".STATUS";
    private static final String CONNECT = Routes.PACKAGE + ".CONNECT";
    private static final String DISCONNECT = Routes.PACKAGE + ".DISCONNECT";
    private static final String TO_MIB = "com.elektrobit.aed.ACTION_DEEPLINK_TO_MIB";
    private static final String MIB_TARGET = "com.elektrobit.aed.EXTRA_DEEPLINK_TO_MIB";
    private static boolean registered;
    private Activity home;
    private DisplayLayers layers;
    private boolean resumed;
    private String pending;

    public static synchronized void register(Context context) {
        if (registered || !"userdebug".equals(Build.TYPE) || !"ranchu".equals(Build.HARDWARE)
                || !Routes.DESKTOP.equals(Application.getProcessName())) return;
        Application app = (Application) context.getApplicationContext();
        app.registerActivityLifecycleCallbacks(new HomeSession());
        registered = true;
    }

    private final BroadcastReceiver controls = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            String action = intent.getAction();
            if (STATUS.equals(action)) {
                setResultCode(layers == null ? -1 : layers.status());
                return;
            }
            if (layers == null) return;
            if (CONNECT.equals(action)) {
                layers.connect();
            } else if (DISCONNECT.equals(action)) {
                pending = null;
                layers.disconnect();
            } else if (Routes.OPEN.equals(action)) {
                String id = intent.getStringExtra("id");
                if (!Routes.valid(id)) return;
                // 中继窗口与原厂 Activity 的恢复顺序由 Android 决定
                if (resumed) layers.open(id);
                else pending = id;
            }
        }
    };

    private final BroadcastReceiver userManagement = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            // 原厂登录提示是悬浮窗口，点击时 Home 仍在前台，但可能尚未重新取得窗口焦点
            if (context != home || !resumed || layers == null || layers.showingMmi()
                    || layers.status() != 1 || isInitialStickyBroadcast()) return;
            if (TO_MIB.equals(intent.getAction())
                    && "MIB_USER_ACCOUNT_LIST".equals(intent.getStringExtra(MIB_TARGET))) {
                layers.open("native-users");
            }
        }
    };

    @Override
    public void onActivityResumed(Activity activity) {
        if (!activity.getClass().getName().equals(Routes.DESKTOP + ".MainActivity")) return;
        resumed = true;
        if (activity != home) {
            release();
            home = activity;
            IntentFilter filter = new IntentFilter(Routes.OPEN);
            filter.addAction(STATUS);
            filter.addAction(CONNECT);
            filter.addAction(DISCONNECT);
            activity.registerReceiver(controls, filter);
            // 仅原厂深链要求发送方持有媒体控制权限，不改变本机启动器的控制广播
            activity.registerReceiver(userManagement, new IntentFilter(TO_MIB),
                    Manifest.permission.MEDIA_CONTENT_CONTROL, null);
            try {
                layers = new DisplayLayers(activity);
            } catch (RuntimeException | LinkageError error) {
                Log.e(TAG, "无法加载联动显示层", error);
                Toast.makeText(activity, "无法加载联动显示层，请检查本机组件", Toast.LENGTH_LONG).show();
                return;
            }
        }
        if (layers != null) {
            layers.immersive();
            if (pending != null) {
                layers.open(pending);
                pending = null;
            } else if (layers.showingMmi()) {
                layers.open(Routes.HOME);
            }
        }
    }

    @Override
    public void onActivityPaused(Activity activity) {
        if (activity == home) resumed = false;
    }

    private void release() {
        if (home == null) return;
        home.unregisterReceiver(controls);
        home.unregisterReceiver(userManagement);
        if (layers != null) layers.destroy();
        layers = null;
        home = null;
        pending = null;
    }

    @Override public void onActivityDestroyed(Activity activity) {
        if (activity == home) release();
    }
    @Override public void onActivityCreated(Activity activity, Bundle state) {}
    @Override public void onActivityStarted(Activity activity) {
        if (activity == home && layers != null) layers.setWindowVisible(true);
    }

    @Override public void onActivityStopped(Activity activity) {
        // 无界面中继只会短暂停顿，等桌面完全不可见再撤销触摸区域
        if (activity == home && layers != null) layers.setWindowVisible(false);
    }
    @Override public void onActivitySaveInstanceState(Activity activity, Bundle state) {}
}
