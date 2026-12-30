// 合成器与 0412 ContextManager 在同一桌面进程内交换几何，不接收远程指令或触点数据
package me.i95.mib3simulator.link;

import android.graphics.Point;
import android.graphics.Rect;
import android.graphics.Region;
import android.graphics.RegionIterator;
import android.util.Log;
import dalvik.system.PathClassLoader;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class AsterixRegions {
    // 0412 ro.config.size_override 和 G45 Driver_Display 均为 1540 × 720
    // 1540 × 800 的 AVD 居中放置原厂画面，只有模拟器窗口有上下留白
    static final int DISPLAY_HEIGHT = 720;
    static final int INSET = (800 - DISPLAY_HEIGHT) / 2;
    static final int LEFT = 127;
    static final int TOP = 123;
    static final int BOTTOM = INSET + DISPLAY_HEIGHT;
    static final int RAIL_HEIGHT = 600;
    private static final String DEX = "/system/usr/aed-comm-0412/asterix.jar:"
            + "/system/usr/aed-comm-0412/ContextManager.apk:"
            + "/system/usr/aed-comm-0412/de.esolutions.gateway.rsi.jar:"
            + "/system/framework/aedcommonlib.jar";
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private AutoCloseable client;
    private Point display;
    private int inset;
    private int width;
    private int height;
    private int requested = -1;
    private boolean running;
    private boolean disconnectPending;
    private int stateCode;

    synchronized int status() {
        return stateCode;
    }

    // 遮挡状态连续变化时只保留最新布局，不在主线程等待跨进程回执
    synchronized void show(MmiPage page, boolean ready, boolean home, boolean shade, boolean popup, boolean banner) {
        if (ready && requested < 0) {
            width = page.getWidth();
            height = page.getHeight();
        }
        int state = -1;
        if (ready) {
            // 第 0 位为快捷栏，第 1 位为桌面，第 2 位为横幅，0 表示 MMI 接管全屏
            state = (shade || popup) ? 0 : 1 | (home ? 2 : 0) | (banner ? 4 : 0);
        }
        if (requested == state) return;
        requested = state;
        // 旧布局仍在等待回读时可能收到新会话，断开不能像普通布局一样被合并
        if (!ready) disconnectPending = true;
        stateCode = 0;
        if (!running) {
            running = true;
            worker.execute(this::send);
        }
    }

    private Rect[] visible(Rect bounds, boolean banner) {
        if (bounds == null) return new Rect[0];
        Region region = new Region(bounds);
        if (banner) region.op(MmiPage.BANNER, Region.Op.DIFFERENCE);
        RegionIterator it = new RegionIterator(region);
        ArrayList<Rect> parts = new ArrayList<>();
        Rect next = new Rect();
        while (it.next(next)) {
            Rect nativeRect = new Rect(next);
            nativeRect.offset(0, -inset);
            if (nativeRect.left < 0 || nativeRect.top < 0 || nativeRect.right > display.x || nativeRect.bottom > display.y) {
                throw new IllegalArgumentException("触摸区域超出 G45 Driver_Display");
            }
            parts.add(nativeRect);
        }
        return parts.toArray(new Rect[0]);
    }

    private void publish(int state) throws Exception {
        if (state < 0) {
            AutoCloseable old = client;
            client = null;
            if (old != null) old.close();
            return;
        }
        if (client == null) {
            // 隔离桌面自身的 Rx 与同名类，所有原厂文件均为专用系统分区中的只读副本
            ClassLoader loader = new PathClassLoader(DEX, ClassLoader.getSystemClassLoader().getParent());
            Class<?> cls = loader.loadClass("me.i95.mib3simulator.asterix.ContextRegions");
            AutoCloseable session = (AutoCloseable) cls.getConstructor().newInstance();
            try {
                display = (Point) cls.getMethod("start").invoke(session);
                inset = (height - display.y) / 2;
                if (display.x != width || display.y != DISPLAY_HEIGHT || inset != INSET) {
                    throw new IllegalStateException("4420 主屏与联动画布尺寸不匹配");
                }
                client = session;
            } catch (Exception | LinkageError failure) {
                try {
                    session.close();
                } catch (Exception cleanup) {
                    failure.addSuppressed(cleanup);
                }
                throw failure;
            }
        }
        boolean banner = (state & 4) != 0;
        Rect rail = (state & 1) != 0 ? new Rect(0, TOP, LEFT, TOP + RAIL_HEIGHT) : null;
        Rect content = (state & 2) != 0 ? new Rect(LEFT, TOP, display.x, BOTTOM) : null;
        client.getClass().getMethod("publish", Rect[].class, Rect[].class)
                .invoke(client, visible(rail, banner), visible(content, banner));
        Log.i("AED-Regions", "MCP acknowledged layout " + state);
    }

    private void send() {
        for (;;) {
            int state;
            synchronized (this) {
                state = disconnectPending ? -1 : requested;
                disconnectPending = false;
            }
            int result = 1;
            try {
                publish(state);
            } catch (Exception | LinkageError error) {
                result = -1;
                Log.e("AED-Regions", "台架触摸区域同步失败", error);
            }
            synchronized (this) {
                if (requested == state && !disconnectPending) {
                    stateCode = result;
                    running = false;
                    return;
                }
            }
        }
    }

    synchronized void close() {
        show(null, false, false, false, false, false);
        worker.shutdown();
    }
}
