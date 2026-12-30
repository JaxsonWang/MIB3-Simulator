// 常驻层级从下至上为原厂桌面、MMI 画布、SystemUI 快捷栏；通知中心展开时接管整屏
package me.i95.mib3simulator.link;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Color;
import android.util.Log;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.Toast;

final class DisplayLayers {
    private static final String TAG = "AED-Layers";
    private final Activity home;
    private final ViewGroup content;
    private final View desktop;
    private final OemRail rail;
    private final FrameLayout directAccess;
    private final MmiPage page;
    private final AsterixRegions regions = new AsterixRegions();
    // 与本地启动器的只读状态约定：未就绪 0、就绪 1、加载失败 -1、主动断开 -2
    private int status;
    // 实例在 Home 首次恢复时创建，后续由 Activity 的开始和停止事件更新
    private boolean windowVisible = true;
    private boolean shade;
    private boolean popup;
    private boolean banner;
    private String active = Routes.HOME;
    private String pending;

    DisplayLayers(Activity home) {
        this.home = home;
        content = home.findViewById(android.R.id.content);
        desktop = content.getChildAt(0);
        rail = new OemRail(home, this::open);
        page = new MmiPage(home, this::onEvent);
        // 一次手势由首个落点决定归属，跨层滑动和后续触点均不拆给其他应用
        content.setMotionEventSplittingEnabled(false);
        content.setBackgroundColor(Color.BLACK);
        // 从可用区反算桌面高度，使原厂控件等比显示，触摸由 Android 同步映射
        float scale = (1540f - AsterixRegions.LEFT) / 1540;
        ViewGroup.LayoutParams desktopBounds = desktop.getLayoutParams();
        desktopBounds.height = Math.round((AsterixRegions.BOTTOM - AsterixRegions.TOP) / scale);
        desktop.setLayoutParams(desktopBounds);
        desktop.setPivotX(0);
        desktop.setPivotY(0);
        desktop.setTranslationX(AsterixRegions.LEFT);
        desktop.setTranslationY(AsterixRegions.TOP);
        desktop.setScaleX(scale);
        desktop.setScaleY(scale);
        content.addView(page, new FrameLayout.LayoutParams(1540, 800));
        FrameLayout.LayoutParams bounds = new FrameLayout.LayoutParams(
                AsterixRegions.LEFT, AsterixRegions.RAIL_HEIGHT);
        bounds.topMargin = MmiPage.STATUS_BOTTOM;
        directAccess = new FrameLayout(home) {
            @Override
            public void onWindowFocusChanged(boolean hasWindowFocus) {
                super.onWindowFocusChanged(hasWindowFocus);
                // 原厂悬浮弹窗关闭只归还窗口焦点，Home 不会再次收到 onResume
                if (hasWindowFocus && windowVisible) immersive();
            }

            @Override
            protected void dispatchDraw(Canvas canvas) {
                // 只让出快捷栏与横幅重合的矩形，保留原厂按钮位置和两侧留白
                int state = canvas.save();
                if (banner && !shade) {
                    canvas.clipOutRect(MmiPage.BANNER.left, 0, getWidth(), MmiPage.BANNER.bottom - getTop());
                }
                super.dispatchDraw(canvas);
                canvas.restoreToCount(state);
            }

            @Override
            public boolean dispatchTouchEvent(MotionEvent event) {
                if (event.getActionMasked() == MotionEvent.ACTION_DOWN && banner && !shade
                        && MmiPage.BANNER.contains((int) event.getX(), getTop() + (int) event.getY())) {
                    return false;
                }
                return super.dispatchTouchEvent(event);
            }
        };
        directAccess.addView(rail.view());
        // 通知打开时只允许收起，不能把点击交给已被遮挡的快捷应用
        directAccess.setOnClickListener(view -> {
            if (shade) page.evaluateJavascript("window.aedCloseShade()", null);
        });
        content.addView(directAccess, bounds);
        page.setOnKeyListener((view, code, event) -> {
            if (code != KeyEvent.KEYCODE_BACK || !showingMmi()) return false;
            if (event.getAction() == KeyEvent.ACTION_UP) open(Routes.HOME);
            return true;
        });
        draw();
        load();
    }

    void immersive() {
        // 系统栏暂时出现时保持原点和画布尺寸，避免与 MCP 已登记的触摸区域错位
        View decor = home.getWindow().getDecorView();
        decor.setSystemUiVisibility(decor.getSystemUiVisibility()
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_FULLSCREEN);
    }

    int status() {
        if (status != 1) return status;
        int service = rail.status();
        return service == 1 ? regions.status() : service;
    }

    boolean showingMmi() {
        return shade || popup || !Routes.HOME.equals(active);
    }

    private void draw() {
        boolean full = showingMmi();
        page.setExpanded(full, banner);
        directAccess.invalidate();
        // 原厂全屏弹窗在左栏也有关闭按钮，通知中心优先于弹窗
        directAccess.setVisibility(popup && !shade ? View.INVISIBLE : View.VISIBLE);
        directAccess.setClickable(shade);
        directAccess.setContentDescription(shade ? "收起通知中心" : null);
        desktop.setImportantForAccessibility(full ? View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
                : View.IMPORTANT_FOR_ACCESSIBILITY_AUTO);
        if (full) page.requestFocus();
        else page.clearFocus();
        Log.i(TAG, "Layer " + active + " shade=" + shade
                + " popup=" + popup + " banner=" + banner + " page=" + System.identityHashCode(page));
        publishVisibility();
    }

    void setWindowVisible(boolean visible) {
        windowVisible = visible;
        Log.i(TAG, "Home window visible=" + visible + " page=" + System.identityHashCode(page));
        publishVisibility();
    }

    private void publishVisibility() {
        // 外部应用覆盖时发布空区域并保持通信会话，后台的 Web 事件也须遵守同一归属
        boolean covered = !windowVisible || popup;
        rail.select(active, shade || covered);
        regions.show(page, status == 1, Routes.HOME.equals(active), shade, covered, banner);
    }

    private void load() {
        status = 0;
        Log.i(TAG, "Load 4420, view=" + System.identityHashCode(page));
        page.setVisibility(View.VISIBLE);
        page.loadUrl(Routes.RESIDENT);
    }

    void connect() {
        if (status == -2) load();
    }

    void disconnect() {
        stop(-2);
    }

    private void stop(int reason) {
        status = reason;
        pending = null;
        active = Routes.HOME;
        shade = false;
        popup = false;
        banner = false;
        page.stopLoading();
        page.setVisibility(View.INVISIBLE);
        // 停止服务时让旧文档及其播放器退出，正常的 Home 切换不卸载页面
        page.loadUrl("about:blank");
        draw();
    }

    void open(String id) {
        if (!Routes.valid(id)) return;
        if ("native-favorites".equals(id) || "native-smart-phone-apps".equals(id)) {
            String reason = "native-favorites".equals(id) ? "收藏服务未接入" : "手机应用需要连接移动设备";
            Toast.makeText(home, reason, Toast.LENGTH_SHORT).show();
            return;
        }
        if (status < 0) {
            Toast.makeText(home, "请先启动本机 4420 联动服务", Toast.LENGTH_SHORT).show();
            return;
        }
        if (status == 0) {
            pending = id;
            return;
        }
        if (Routes.HOME.equals(id)) {
            active = id;
            shade = false;
            popup = false;
            draw();
        }
        Log.i(TAG, "Open " + id);
        page.evaluateJavascript("window.aedOpen('" + id + "')", null);
    }

    private void onEvent(String event) {
        if (status < 0) return;
        if ("error".equals(event)) {
            stop(-1);
            Toast.makeText(home, "4420 页面无法加载，请检查本机联动服务", Toast.LENGTH_LONG).show();
            return;
        }
        if ("ready".equals(event) && status == 0) {
            status = 1;
            Log.i(TAG, "Ready 4420, view=" + System.identityHashCode(page));
            open(pending == null ? Routes.HOME : pending);
            pending = null;
            return;
        }
        if (status != 1) return;
        if ("navigation-error".equals(event)) {
            Toast.makeText(home, "未能进入所选的 4420 页面", Toast.LENGTH_SHORT).show();
            return;
        }
        if ("home".equals(event)) {
            active = Routes.HOME;
            shade = false;
            popup = false;
        } else if (event.startsWith("active:") && Routes.valid(event.substring(7))) {
            active = event.substring(7);
        } else if ("shade:open".equals(event) || "shade:closed".equals(event)) {
            shade = "shade:open".equals(event);
        } else if ("popup:open".equals(event) || "popup:closed".equals(event)) {
            popup = "popup:open".equals(event);
        } else if ("banner:open".equals(event) || "banner:closed".equals(event)) {
            banner = "banner:open".equals(event);
        } else {
            return;
        }
        draw();
    }

    void destroy() {
        regions.close();
        content.removeView(directAccess);
        content.removeView(page);
        page.stopLoading();
        page.destroy();
        Log.i(TAG, "Released 4420");
    }
}
