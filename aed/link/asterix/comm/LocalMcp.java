// 独立的离线 MCP 接收端，借原厂 McpProvider 注册，只提供 G45 主屏和本次会话的触摸区对象
package me.i95.mib3simulator.asterix;

import android.util.Log;
import java.io.File;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.net.URI;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import java.util.NoSuchElementException;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import static me.i95.mib3simulator.asterix.OemRuntime.*;

final class LocalMcp implements InvocationHandler {
    private final UUID id = UUID.randomUUID();
    private final URI uri = URI.create("/mcp/regionconfigurations/" + id);
    private Object record;
    private final UUID displayId = UUID.randomUUID();
    private final Object display;
    private final Object displays;

    // 数据由宿主只读提取自正在使用的 4420 槽，发布到原厂 DisplaysApi
    LocalMcp(String[] args) throws Exception {
        Object resolution = type(MCP + "DisplayResolutionTypeImpl").getConstructor().newInstance();
        call(resolution, "setWidth", new Class<?>[]{int.class}, Integer.parseInt(args[3]));
        call(resolution, "setHeight", new Class<?>[]{int.class}, Integer.parseInt(args[4]));
        URI location = URI.create("/mcp/displays/" + displayId);
        display = type(MCP + "DisplayObjectImpl").getConstructor(URI.class).newInstance(location);
        display.getClass().getMethod("setName", String.class).invoke(display, "Driver_Display");
        call(display, "setDisplayID", new Class<?>[]{int.class}, Integer.parseInt(args[1]));
        call(display, "setDisplayInternalID", new Class<?>[]{int.class}, Integer.parseInt(args[2]));
        call(display, "setTouchSupport", new Class<?>[]{boolean.class}, true);
        call(display, "setResolution", new Class<?>[]{type(MCP + "DisplayResolutionType")}, resolution);
        displays = type(RUDI + "services.viwi.ListPageT").getConstructor(List.class)
                .newInstance(Collections.singletonList(display));
    }

    void serve(Object runtime) throws Exception {
        Class<?> api = type(MCP + "RegionconfigurationsApi");
        Object receiver = Proxy.newProxyInstance(api.getClassLoader(), new Class<?>[]{api}, this);
        Object builder = type(MCP + "impl.McpBuilder").getConstructor().newInstance();
        call(builder, "regionconfigurations", new Class<?>[]{api}, receiver);
        Class<?> screen = type(MCP + "DisplaysApi");
        Object source = Proxy.newProxyInstance(screen.getClassLoader(), new Class<?>[]{screen}, this);
        call(builder, "displays", new Class<?>[]{screen}, source);
        Object registration = call(type(MCP + "registry.McpProvider"), "registerMcp",
                new Class<?>[]{type(RUDI + "runtime.IRudiRuntime"), type(MCP + "Mcp")},
                runtime, call(builder, "build"));
        CountDownLatch ready = new CountDownLatch(1);
        String callback = RX + "functions.Consumer";
        Object handle = type(RX + "Observable").getMethod("subscribe", type(callback), type(callback))
                .invoke(registration, listener(callback, ignored -> ready.countDown()),
                        listener(callback, error -> {
                            Log.e(TAG, "台架 MCP 注册失败", (Throwable) error);
                            System.exit(1);
                        }));
        try {
            if (!ready.await(8, TimeUnit.SECONDS)) throw new IllegalStateException("台架 MCP 注册超时");
            System.out.println("MCP_READY");
            File done = new File("done");
            while (!done.isFile()) Thread.sleep(200);
        } finally {
            type(RX + "disposables.Disposable").getMethod("dispose").invoke(handle);
        }
    }

    @Override
    public synchronized Object invoke(Object self, Method method, Object[] args) throws Exception {
        if (method.getDeclaringClass() == Object.class) return method.invoke(this, args);
        String action = method.getName();
        Class<?> rx = type(RX + "Single");
        if (action.equals("retrieveDisplayObjects")) {
            return call(rx, "just", new Class<?>[]{Object.class}, displays);
        }
        if (action.equals("retrieveDisplayObject") && displayId.equals(args[0])) {
            return call(rx, "just", new Class<?>[]{Object.class}, display);
        }
        if (!action.equals("insertRegionconfigurationObject") && (!id.equals(args[0]) || record == null)) {
            return call(rx, "error", new Class<?>[]{Throwable.class}, new NoSuchElementException("未登记区域"));
        }
        switch (action) {
            case "insertRegionconfigurationObject":
                record = type(MCP + "RegionconfigurationObjectImpl").getConstructor(URI.class).newInstance(uri);
                return put(call(args[0], "getRegions"));
            case "updateRegionconfigurationObject":
                return put(call(args[1], "getRegions"));
            case "retrieveRegionconfigurationObject":
                return call(rx, "just", new Class<?>[]{Object.class}, record);
            case "deleteRegionconfigurationObject":
                record = null;
                Log.i(TAG, "MCP cleared AED regions");
                return call(type(RX + "Completable"), "complete");
            default:
                throw new UnsupportedOperationException(action);
        }
    }

    private Object put(Object regions) throws Exception {
        call(record, "setRegions", new Class<?>[]{type(MCP + "HapticAndInputInfoPerHMIType")}, regions);
        Log.i(TAG, "MCP received " + regions);
        return call(type(RX + "Single"), "just", new Class<?>[]{Object.class}, uri);
    }
}
