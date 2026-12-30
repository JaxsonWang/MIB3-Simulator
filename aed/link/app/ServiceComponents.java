// 驱动 0412 原包里的服务生命周期和资源解析，不注册系统窗口、不请求跨用户权限
package me.i95.mib3simulator.link;

import android.content.Context;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.drawable.BitmapDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.util.Size;

import java.lang.reflect.Constructor;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.List;
import java.util.function.BiConsumer;
import java.util.function.IntConsumer;

final class ServiceComponents {
    private static final String TAG = "AED-OEM";
    private static final String SYSTEM = OemArchive.OEM + "dependencies.services.system.";
    private static final String ADL = "com.elektrobit.aed.appdisplay.";
    private final OemArchive archive;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final List<Object> services = new ArrayList<>();
    private Object resources;
    private Object visibility;
    private IntConsumer onFlags;
    private int flags;

    ServiceComponents(OemArchive archive) {
        this.archive = archive;
    }

    private static Object get(Object target, String method) throws ReflectiveOperationException {
        return target.getClass().getMethod(method).invoke(target);
    }

    private Object start(String name) throws ReflectiveOperationException {
        Class<?> type = archive.load(SYSTEM + name);
        Object instance = type.getConstructor().newInstance();
        services.add(instance);
        BiConsumer<Object, Object> state = (service, value) -> Log.i(TAG, name + " " + value);
        type.getMethod("start", Context.class, int.class, Handler.class, BiConsumer.class)
                .invoke(instance, archive, 10, handler, state);
        if (!(Boolean) get(instance, "isRunning")) {
            throw new IllegalStateException("0412 组件未就绪 " + name);
        }
        return instance;
    }

    void start() throws ReflectiveOperationException {
        Object device = start("DeviceConfigServiceAccess");
        Size screen = (Size) get(device, "getScreenSize");
        if (screen.getWidth() != 1540 || screen.getHeight() != 800) {
            throw new IllegalStateException("0412 屏幕规格不匹配 " + screen);
        }
        visibility = start("SystemUiServiceAccess");
        // 0412 通过 VisibilityDelegate 订阅车载状态栏的变化，这里接入同一个公共接口
        Class<?> delegate = archive.load(SYSTEM + "SystemUiServiceAccess$VisibilityDelegate");
        Object source = Proxy.newProxyInstance(archive.getClassLoader(), new Class<?>[]{delegate},
                (proxy, method, args) -> {
                    switch (method.getName()) {
                        case "getSystemUiVisibility": return flags;
                        case "registerForSystemUiVisibilityChange":
                            onFlags = (IntConsumer) args[0];
                            return null;
                        case "unregisterFromSystemUiVisibilityChange":
                            onFlags = null;
                            return null;
                        case "toString": return "AED display layers";
                        case "hashCode": return System.identityHashCode(proxy);
                        case "equals": return proxy == args[0];
                        default: throw new IllegalArgumentException(method.getName());
                    }
                });
        visibility.getClass().getMethod("setVisibilityDelegate", delegate).invoke(visibility, source);
        resources = start("res.ResourceServiceAccess");
    }

    boolean visible(int requested) throws ReflectiveOperationException {
        flags = requested;
        onFlags.accept(flags);
        return (Boolean) get(visibility, "isNavBarVisible");
    }

    Bundle loadRail() throws ReflectiveOperationException {
        Class<?> app = archive.load(ADL + "App");
        Class<?> domain = archive.load(ADL + "Domain");
        Constructor<?> constructor = app.getConstructor(domain, String.class, Intent.class,
                boolean.class, String.class);
        Bundle result = new Bundle();
        for (String route : SystemUiProtocol.IDS) {
            boolean home = route.equals(Routes.HOME);
            String id = home ? "HOME" : route;
            Object category = domain.getField(home ? "AED" : "MIB").get(null);
            Object target = constructor.newInstance(category, id, null, true, id);
            Object entry = resources.getClass().getMethod("getMgdaResources", app).invoke(resources, target);
            BitmapDrawable icon = (BitmapDrawable) get(entry, "getIcon");
            ColorStateList colors = (ColorStateList) get(entry, "getColorStateList");
            result.putParcelable(route, icon.getBitmap());
            result.putString(route + ".label", get(entry, "getLabel").toString());
            // Binder 的另一端不共享原厂类加载器，仅传原厂四个状态的实际颜色
            int enabled = android.R.attr.state_enabled;
            int normal = colors.getDefaultColor();
            result.putIntArray(route + ".colors", new int[]{
                    normal,
                    colors.getColorForState(new int[]{enabled, android.R.attr.state_pressed}, normal),
                    colors.getColorForState(new int[]{enabled, android.R.attr.state_selected}, normal),
                    colors.getColorForState(new int[]{-enabled}, normal)
            });
        }
        return result;
    }

    void stop() {
        for (int i = services.size() - 1; i >= 0; i--) {
            Object service = services.get(i);
            try {
                service.getClass().getMethod("stop", Context.class).invoke(service, archive);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError error) {
                Log.e(TAG, "关闭 0412 服务失败 " + service.getClass().getSimpleName(), error);
            }
        }
        services.clear();
        handler.removeCallbacksAndMessages(null);
    }
}
