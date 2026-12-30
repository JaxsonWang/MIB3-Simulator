// 原厂桌面的本地菜单源，原厂 APK 自行处理全部 UI、权限及许可逻辑
package com.elektrobit.aed.appdisplay;

import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArraySet;
import java.util.function.BiConsumer;
import java.util.function.Consumer;

public final class AppDisplayLib {
    private static AppDisplayLib instance;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Set<BiConsumer<UpdateReason, List<HomeEntity>>> listeners = new CopyOnWriteArraySet<>();
    private volatile List<HomeEntity> menu;

    private AppDisplayLib(Context context) {
        if ("userdebug".equals(Build.TYPE) && "ranchu".equals(Build.HARDWARE)
                && "com.elektrobit.aed.home.app".equals(Application.getProcessName())) {
            prepareWidgetDialogs(context.getApplicationContext());
        }
        menu = LaunchTarget.menu(context);
    }

    private static void prepareWidgetDialogs(Context app) {
        // 最近使用卡片通过 Application 创建白字的 AsterixDialog，保留各 Activity 自己的主题
        int theme = app.getResources().getIdentifier("Theme.Audi.Asterix", "style", app.getPackageName());
        if (theme == 0) throw new IllegalStateException("0412 Home 缺少 Theme.Audi.Asterix");
        app.setTheme(theme);
        // 两种音乐卡片共用首次构造时传入的上下文，须在 MusicWidgetService 启动前都使用同一主题
        for (String manager : new String[]{"MusicMidWidgetManager", "MusicSmallWidgetManager"}) {
            try {
                Class<?> type = app.getClassLoader().loadClass("com.mobvoi.media.widget." + manager);
                type.getMethod("getInstance", Context.class).invoke(null, app);
            } catch (ReflectiveOperationException error) {
                throw new IllegalStateException("0412 音乐卡片初始化失败 " + manager, error);
            }
        }
    }

    public static synchronized AppDisplayLib getInstance(Context context) {
        LaunchTarget.attach(context);
        if (instance == null) instance = new AppDisplayLib(context);
        return instance;
    }

    public void addHomeEntitiesUpdateListener(BiConsumer<UpdateReason, List<HomeEntity>> listener) {
        listeners.add(listener);
        // 原厂 Home 会先注册再建立界面，等主线程本次初始化结束再交付第一帧数据
        ui.post(() -> {
            if (listeners.contains(listener)) {
                Log.i("AED-Simulator", "Offline menu, entries=" + menu.size());
                listener.accept(UpdateReason.ON_REGISTER, new ArrayList<>(menu));
            }
        });
    }

    public void removeHomeEntitiesUpdateListener(BiConsumer<UpdateReason, List<HomeEntity>> listener) {
        listeners.remove(listener);
    }

    public void updateHomeEntities(List<HomeEntity> updated) {
        // 排列由桌面本身维护，保存到本进程供界面重建时使用
        menu = new ArrayList<>(updated);
    }

    public void addRecentsUpdateListener(Consumer<List<App>> listener) {
        listener.accept(Collections.emptyList());
    }

    public void removeRecentsUpdateListener(Consumer<List<App>> listener) {
        // P1 不保留最近使用记录
    }

    public void addRecentApp(App app) {
        Log.d("AED-Simulator", "No recent history in offline menu");
    }

    public void addRecentApp(String id) {
        Log.d("AED-Simulator", "No recent history in offline menu");
    }

    public boolean isUninstallable(App app) {
        return false;
    }

    public Intent getUninstallIntent(App app) {
        return null;
    }
}
