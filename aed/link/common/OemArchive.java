// 只从启动器已比对的 0412 本地归档加载代码和资源，不涉及 Android 的系统界面进程
package me.i95.mib3simulator.link;

import android.content.Context;
import android.content.ContextWrapper;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.res.AssetManager;
import android.content.res.Resources;

import dalvik.system.PathClassLoader;

final class OemArchive extends ContextWrapper {
    private static final String APK = "/system/usr/aed-ui-0412.apk";
    private static final String ADL = "/system/usr/aed-adl-0412.jar";
    private static final String PACKAGE = "com.android.systemui";
    static final String OEM = "com.elektrobit.aed.systemui.";
    private final Resources resources;
    private final Resources.Theme theme;
    private final ClassLoader loader;

    OemArchive(Context base) throws PackageManager.NameNotFoundException {
        super(base);
        PackageManager pm = base.getPackageManager();
        PackageInfo info = pm.getPackageArchiveInfo(APK, 0);
        if (info == null || !PACKAGE.equals(info.packageName)) {
            throw new IllegalStateException("专用模拟器缺少原厂 SystemUI 归档");
        }
        ApplicationInfo app = info.applicationInfo;
        app.sourceDir = APK;
        app.publicSourceDir = APK;
        resources = pm.getResourcesForApplication(app);
        theme = resources.newTheme();
        theme.applyStyle(android.R.style.Theme_Material_NoActionBar, true);
        loader = new PathClassLoader(APK + ":" + ADL, base.getClassLoader());
    }

    @Override public ClassLoader getClassLoader() { return loader; }
    @Override public Resources getResources() { return resources; }
    @Override public AssetManager getAssets() { return resources.getAssets(); }
    @Override public Resources.Theme getTheme() { return theme; }

    Class<?> load(String name) throws ClassNotFoundException {
        Class<?> type = loader.loadClass(name);
        if (type.getClassLoader() != loader) {
            throw new IllegalStateException("0412 组件来源不符合预期 " + name);
        }
        return type;
    }

    int id(String type, String name) {
        int result = resources.getIdentifier(name, type, PACKAGE);
        if (result == 0) throw new Resources.NotFoundException(type + "/" + name);
        return result;
    }
}
