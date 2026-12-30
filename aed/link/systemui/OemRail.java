// 0412 原厂快捷栏视图跟随桌面窗口，位图、标题、颜色和显示状态来自独立的原厂组件宿主
package me.i95.mib3simulator.link;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.ServiceConnection;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.Drawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Message;
import android.os.Messenger;
import android.os.PatternMatcher;
import android.os.RemoteException;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;

import java.lang.reflect.Constructor;
import java.util.function.Consumer;

final class OemRail implements ServiceConnection, View.OnAttachStateChangeListener {
    private static final String TAG = "AED-MGDA";
    private static final String[] IDS = SystemUiProtocol.IDS;
    private final OemArchive archive;
    private final Activity home;
    private final LinearLayout rail;
    private final Messenger replies = new Messenger(new Handler(Looper.getMainLooper(), this::receive));
    private Messenger service;
    private final BroadcastReceiver packageReady = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            // 更新时系统先发带 REPLACING 的 ADDED，再发 REPLACED，只在最后一次通知后绑定
            if (Intent.ACTION_PACKAGE_ADDED.equals(intent.getAction())
                    && intent.getBooleanExtra(Intent.EXTRA_REPLACING, false)) return;
            Log.i(TAG, "联动包已就绪，重新绑定 0412 组件宿主");
            unbind();
            bind();
        }
    };
    private boolean registered;
    private boolean hidden;
    private int sequence;
    private int status;

    OemRail(Activity activity, Consumer<String> onSelect) {
        home = activity;
        try {
            archive = new OemArchive(activity);
            LayoutInflater inflater = activity.getLayoutInflater().cloneInContext(archive);
            rail = new LinearLayout(archive);
            rail.setOrientation(LinearLayout.VERTICAL);
            rail.setClickable(true);
            rail.setVisibility(View.INVISIBLE);
            rail.setMotionEventSplittingEnabled(false);
            for (int i = 0; i < IDS.length; i++) {
                String id = IDS[i];
                String layout = i == IDS.length - 1 ? "mgda_container_bottom" : "mgda_container_default";
                ViewGroup item = (ViewGroup) inflater.inflate(archive.id("layout", layout), rail, false);
                item.setOnClickListener(view -> onSelect.accept(id));
                // 不在长按松开时误切换应用
                item.setOnLongClickListener(view -> true);
                rail.addView(item, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
            }
            rail.addOnAttachStateChangeListener(this);
        } catch (PackageManager.NameNotFoundException | RuntimeException | LinkageError error) {
            throw new IllegalStateException("无法加载 0412 SystemUI 快捷栏", error);
        }
    }

    View view() { return rail; }
    int status() { return status; }

    void select(String id, boolean covered) {
        for (int i = 0; i < IDS.length; i++) {
            rail.getChildAt(i).setSelected(IDS[i].equals(id));
        }
        // 横幅只截取相交矩形，通知中心与全屏弹窗才改变导航栏可见性
        if (hidden == covered) return;
        hidden = covered;
        if (hidden) rail.setVisibility(View.INVISIBLE);
        if (service != null) request();
    }

    private void request() {
        Message msg = Message.obtain(null, status == 1 ? SystemUiProtocol.VISIBILITY : SystemUiProtocol.LOAD);
        msg.replyTo = replies;
        msg.arg1 = hidden ? View.SYSTEM_UI_FLAG_HIDE_NAVIGATION : View.SYSTEM_UI_FLAG_VISIBLE;
        msg.arg2 = ++sequence;
        try {
            service.send(msg);
        } catch (RemoteException error) {
            fail(error);
        }
    }

    private boolean receive(Message result) {
        if (service == null || result.arg2 != sequence) return true;
        if (result.what == SystemUiProtocol.ERROR) {
            fail(new IllegalStateException("原厂组件未就绪"));
            return true;
        }
        if (result.what == SystemUiProtocol.LOAD) {
            try {
                applyResources(result.getData());
            } catch (ReflectiveOperationException | RuntimeException | LinkageError error) {
                fail(error);
                return true;
            }
            status = 1;
            Log.i(TAG, "0412 MGDA ready, targets=" + IDS.length);
        }
        rail.setVisibility(result.arg1 == 1 ? View.VISIBLE : View.INVISIBLE);
        return true;
    }

    private void applyResources(Bundle data) throws ReflectiveOperationException {
        Constructor<?> states = archive.load(OemArchive.OEM + "dependencies.services.system.res.ColorStates")
                .getConstructor(int.class, int.class, int.class, int.class);
        for (int i = 0; i < IDS.length; i++) {
            String id = IDS[i];
            View item = rail.getChildAt(i);
            View content = (View) item.getClass().getMethod("getContentView").invoke(item);
            View overlay = item.findViewById(archive.id("id", "mgda_container_overlay"));
            ClassLoader loader = archive.getClassLoader();
            if (item.getClass().getClassLoader() != loader || content.getClass().getClassLoader() != loader
                    || overlay.getClass().getClassLoader() != loader) {
                throw new IllegalStateException("MGDA 控件来源与 0412 原包不符");
            }
            Bitmap bitmap = data.getParcelable(id);
            String label = data.getString(id + ".label");
            int[] colors = data.getIntArray(id + ".colors");
            if (bitmap == null || label == null || colors == null || colors.length != 4) {
                throw new IllegalStateException("缺少 0412 快捷栏资源 " + id);
            }
            Object tint = states.newInstance(colors[0], colors[1], colors[2], colors[3]);
            Drawable icon = new BitmapDrawable(archive.getResources(), bitmap);
            content.getClass().getMethod("setAppIcon", Drawable.class).invoke(content, icon);
            content.getClass().getMethod("setAppColorStateList", ColorStateList.class).invoke(content, tint);
            content.getClass().getMethod("setAppLabel", CharSequence.class).invoke(content, label);
            item.setContentDescription(label);
        }
    }

    private void fail(Throwable error) {
        Log.e(TAG, "0412 服务通信失败", error);
        status = -1;
        rail.setVisibility(View.INVISIBLE);
    }

    @Override public void onViewAttachedToWindow(View view) {
        IntentFilter filter = new IntentFilter(Intent.ACTION_PACKAGE_ADDED);
        filter.addAction(Intent.ACTION_PACKAGE_REPLACED);
        filter.addDataScheme("package");
        filter.addDataSchemeSpecificPart(Routes.PACKAGE, PatternMatcher.PATTERN_LITERAL);
        home.registerReceiver(packageReady, filter);
        bind();
    }

    private void bind() {
        Intent intent = new Intent().setClassName(Routes.PACKAGE, SystemUiProtocol.SERVICE);
        // Android 9 在向系统请求绑定之前已为 Activity 登记连接，绑定失败也要释放
        registered = true;
        try {
            if (!home.bindService(intent, this, Context.BIND_AUTO_CREATE)) {
                unbind();
                fail(new IllegalStateException("无法绑定 0412 组件宿主"));
            }
        } catch (SecurityException error) {
            unbind();
            fail(error);
        }
    }

    private void unbind() {
        if (registered) home.unbindService(this);
        registered = false;
        service = null;
        status = 0;
        rail.setVisibility(View.INVISIBLE);
    }

    @Override public void onViewDetachedFromWindow(View view) {
        home.unregisterReceiver(packageReady);
        unbind();
    }

    @Override public void onServiceConnected(ComponentName name, IBinder binder) {
        if (!registered) return;
        service = new Messenger(binder);
        request();
    }

    @Override public void onServiceDisconnected(ComponentName name) {
        service = null;
        status = 0;
        rail.setVisibility(View.INVISIBLE);
    }

    @Override public void onBindingDied(ComponentName name) {
        // 旧包此时已移除，新服务可能还不可解析，等待系统的安装完成事件
        unbind();
    }

    @Override public void onNullBinding(ComponentName name) {
        if (!registered) return;
        unbind();
        fail(new IllegalStateException("0412 组件宿主拒绝绑定"));
    }
}
