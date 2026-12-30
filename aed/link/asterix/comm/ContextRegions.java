// 在桌面专用类加载器中使用 0412 原厂 RegionManager 和 McpRudiClient，串行登记、回读、确认触摸区域
package me.i95.mib3simulator.asterix;

import android.graphics.Point;
import android.graphics.Rect;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.io.IOException;
import java.lang.reflect.Method;
import java.net.URI;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import static me.i95.mib3simulator.asterix.OemRuntime.*;

public final class ContextRegions implements AutoCloseable {
    private static final String ANNOTATION = CM + "data.annotation.";
    private final List<String> handles = new ArrayList<>();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Object manager;
    private final Object client;
    private final Object callback;
    private Collection<?> current;
    private UUID resource;

    public ContextRegions() throws Exception {
        manager = call(type(ANNOTATION + "RegionManager"), "getInstance");
        client = type(CM + "rsi.McpRudiClient").getConstructor(String.class).newInstance("Driver_Display");
        String name = ANNOTATION + "IRegionManagerCallback";
        // RegionManager 只保留弱引用，客户整个生命周期均须持有回调
        callback = listener(name, regions -> current = new ArrayList<>((Collection<?>) regions));
        call(manager, "setRegionManagerCallback", new Class<?>[]{type(name)}, callback);
    }

    public Point start() throws Exception {
        OemRuntime.start("/system/usr/aed-comm-0412", "com-elektrobit-aed-contextmanager");
        call(client, "init");
        Object result = await(call(client, "getDisplay", new Class<?>[]{String.class}, "Driver_Display"));
        Object resolution = ((Optional<?>) call(result, "getResolution")).get();
        int width = (int) ((Optional<?>) call(resolution, "getWidth")).get();
        int height = (int) ((Optional<?>) call(resolution, "getHeight")).get();
        Log.i(TAG, "MCP Driver_Display " + width + "x" + height
                + " internal=" + ((Optional<?>) call(result, "getDisplayInternalID")).get());
        return new Point(width, height);
    }

    @Override
    public void close() throws Exception {
        try {
            call(manager, "unsetRegionManagerCallback");
            call(client, "dispose");
        } finally {
            OemRuntime.stop();
        }
    }

    public void publish(Rect[] rail, Rect[] content) throws Exception {
        for (String handle : handles) {
            call(manager, "removeRegion", new Class<?>[]{String.class}, handle);
        }
        handles.clear();
        for (Rect rect : rail) add("MGDA", "Layer_AED_Direct_Access", rect);
        for (Rect rect : content) add("CONTENT", "Layer_AED_Content", rect);
        sync();
    }

    private void add(String layer, String name, Rect rect) throws Exception {
        Class<?> key = type(CM + "domain.service.Layer");
        Class<?>[] types = {int.class, int.class, int.class, int.class, key, String.class, boolean.class};
        handles.add((String) call(manager, "addRegion", types, rect.left, rect.top, rect.right, rect.bottom,
                key.getField(layer).get(null), name, true));
    }

    private Object api() throws Exception {
        return first(call(client, "getRegionConfigurationsApi"));
    }

    private void sync() throws Exception {
        // 等本轮的原厂主线程区域回调全部到达，仅发送最后一份完整布局
        CountDownLatch changed = new CountDownLatch(1);
        handler.post(changed::countDown);
        if (!changed.await(1, TimeUnit.SECONDS)) throw new IOException("等待原厂区域更新超时");
        Class<?> apiClass = type(MCP + "RegionconfigurationsApi");
        if (handles.isEmpty()) {
            if (resource != null) {
                Object clear = apiClass.getMethod("deleteRegionconfigurationObject", UUID.class).invoke(api(), resource);
                boolean complete = (Boolean) type(RX + "Completable").getMethod("blockingAwait", long.class, TimeUnit.class)
                        .invoke(clear, 4L, TimeUnit.SECONDS);
                if (!complete) throw new IOException("撤销 AED 触摸区域超时");
                resource = null;
            }
            return;
        }
        if (current == null || current.size() != handles.size()) throw new IOException("原厂区域回调数量不符");
        Class<?>[] signature = {Collection.class};
        Object expected = call(client, "getInputInfoPerHmi", signature, current);
        URI receipt = (URI) first(call(client, "updateTouchRegions", signature, current));
        resource = (UUID) call(type(RUDI + "services.viwi.impl.ViwiUtils"), "extractId",
                new Class<?>[]{URI.class}, receipt);
        Object read = apiClass.getMethod("retrieveRegionconfigurationObject", UUID.class).invoke(api(), resource);
        Object record = await(read);
        Object saved = ((Optional<?>) call(record, "getRegions")).orElse(null);
        Method generic = type(RUDI + "services.viwi.impl.ViwiObjectImpl").getMethod("getGeneric");
        if (saved == null || !generic.invoke(expected).equals(generic.invoke(saved))) {
            throw new IOException("MCP 回读的触摸层、坐标或焦点配置不符");
        }
        Log.i(TAG, "MCP readback matched " + current.size() + " regions");
    }
}
