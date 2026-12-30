// 仅在专用 Android 9 模拟器中加载已逐字节核对的 0412 原件，保持宿主自身的身份和权限
package me.i95.mib3simulator.appinfo;

import android.app.Activity;
import android.app.AppComponentFactory;
import android.app.Application;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.res.Resources;
import android.os.Build;

import dalvik.system.PathClassLoader;

public final class Archive extends Application {
    private static final String PACKAGE = "com.android.car.settings";
    private static final String APK = "/system/usr/aed-settings-0412.apk";
    private static final String PATH = "/system/usr/aed-viewer.jar:" + APK + ":/system/usr/aed-car-0412.jar";
    public static Resources settings;
    private static ClassLoader loader;

    @Override public void onCreate() {
        super.onCreate();
        if (!"userdebug".equals(Build.TYPE) || !"ranchu".equals(Build.HARDWARE)) {
            throw new IllegalStateException("仅支持专用 Android 9 开发模拟器");
        }
        PackageManager pm = getPackageManager();
        PackageInfo info = pm.getPackageArchiveInfo(APK, 0);
        if (info == null || !PACKAGE.equals(info.packageName)) {
            throw new IllegalStateException("专用 AVD 缺少 0412 CarSettings 原包");
        }
        ApplicationInfo app = info.applicationInfo;
        app.sourceDir = APK;
        app.publicSourceDir = APK;
        try {
            settings = pm.getResourcesForApplication(app);
        } catch (PackageManager.NameNotFoundException error) {
            throw new IllegalStateException("无法加载 0412 设置资源", error);
        }
        loader = new PathClassLoader(PATH, getClassLoader());
    }

    public static int id(String kind, String name) {
        int id = settings.getIdentifier(name, kind, PACKAGE);
        if (id == 0) throw new Resources.NotFoundException(name);
        return id;
    }

    public static final class Factory extends AppComponentFactory {
        @Override public Activity instantiateActivity(ClassLoader cl, String name, Intent intent)
                throws ClassNotFoundException, IllegalAccessException, InstantiationException {
            if (!"me.i95.mib3simulator.appinfo.Viewer".equals(name)) {
                throw new ClassNotFoundException(name);
            }
            return super.instantiateActivity(loader, name, intent);
        }
    }
}
