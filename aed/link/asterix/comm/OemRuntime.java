// 0412 只有运行时 DEX，动态绑定原厂 RUDI 与 Rx 接口，不在构建时打包固件
package me.i95.mib3simulator.asterix;

import android.os.Looper;
import android.util.Log;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

public final class OemRuntime {
    static final String CM = "com.elektrobit.aed.contextmanager.";
    static final String RUDI = "de.esolutions.fw.rudi.";
    static final String MCP = RUDI + "viwi.service.mcp.";
    static final String RX = "io.reactivex.";
    static final String TAG = "AED-Asterix";

    static Class<?> type(String name) throws ClassNotFoundException {
        return Class.forName(name);
    }

    // 只调用已核对的 0412 类和方法，名称与参数类型不可由 IPC 指定
    static Object call(Object target, String name, Class<?>[] parameters, Object... arguments)
            throws ReflectiveOperationException {
        Class<?> cls = target instanceof Class ? (Class<?>) target : target.getClass();
        Method method = cls.getDeclaredMethod(name, parameters);
        method.setAccessible(true);
        return method.invoke(target instanceof Class ? null : target, arguments);
    }

    static Object call(Object target, String name) throws ReflectiveOperationException {
        return call(target, name, new Class<?>[0]);
    }

    static Object listener(String name, Consumer<Object> accept) throws ReflectiveOperationException {
        Class<?> api = type(name);
        return Proxy.newProxyInstance(api.getClassLoader(), new Class<?>[]{api}, (obj, method, args) -> {
            if (method.getDeclaringClass() == Object.class) return method.invoke(accept, args);
            accept.accept(args[0]);
            return null;
        });
    }

    static Object first(Object observable) throws ReflectiveOperationException {
        Class<?> rx = type(RX + "Observable");
        Object timed = rx.getMethod("timeout", long.class, TimeUnit.class)
                .invoke(observable, 4L, TimeUnit.SECONDS);
        return rx.getMethod("blockingFirst").invoke(timed);
    }

    static Object await(Object single) throws ReflectiveOperationException {
        Class<?> source = type(RX + "Single");
        Object timed = source.getMethod("timeout", long.class, TimeUnit.class)
                .invoke(single, 4L, TimeUnit.SECONDS);
        return source.getMethod("blockingGet").invoke(timed);
    }

    public static void main(String[] args) {
        if (Looper.getMainLooper() == null) Looper.prepareMainLooper();
        new Thread(() -> {
            try {
                start(args[0], "com-elektrobit-aed-viwi-bridge");
                try {
                    new LocalMcp(args).serve(call(type(RUDI + "runtime.global.StaticRudiRuntime"), "get"));
                } finally {
                    stop();
                }
                System.exit(0);
            } catch (Exception | LinkageError failure) {
                Log.e(TAG, "原厂通信组件运行失败", failure);
                System.exit(1);
            }
        }, "aed-comm").start();
        Looper.loop();
    }

    static void start(String config, String name) throws Exception {
        Class<?> runtime = type("com.elektrobit.aed.rsi.common.RudiRuntimeUtil");
        call(runtime, "setConfigDirectory", new Class<?>[]{String.class}, config);
        call(runtime, "start", new Class<?>[]{String.class}, name);
        long deadline = android.os.SystemClock.elapsedRealtime() + 8000;
        while (!((Boolean) call(runtime, "isStarted"))) {
            if (android.os.SystemClock.elapsedRealtime() >= deadline) {
                throw new IllegalStateException("等待原厂 RUDI 启动超时");
            }
            Thread.sleep(100);
        }
    }

    static void stop() throws Exception {
        call(type("com.elektrobit.aed.rsi.common.RudiRuntimeUtil"), "stop");
    }
}
