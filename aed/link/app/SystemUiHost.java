// 专用模拟器内的独立绑定服务，仅向当前驾驶员的原厂桌面提供 0412 组件输出
package me.i95.mib3simulator.link;

import android.app.Service;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Message;
import android.os.Messenger;
import android.os.RemoteException;
import android.util.Log;
import android.view.View;

public final class SystemUiHost extends Service {
    private static final String TAG = "AED-OEM";
    private final Handler requests = new Handler(Looper.getMainLooper(), this::handle);
    private final Messenger binder = new Messenger(requests);
    private ServiceComponents components;
    private int desktopUid = -1;

    @Override
    public IBinder onBind(Intent intent) {
        if (!"ranchu".equals(Build.HARDWARE) || !"userdebug".equals(Build.TYPE)) return null;
        try {
            desktopUid = getPackageManager().getPackageUid(Routes.DESKTOP, 0);
        } catch (PackageManager.NameNotFoundException error) {
            Log.e(TAG, "驾驶员桌面不存在", error);
            return null;
        }
        return binder.getBinder();
    }

    private boolean handle(Message request) {
        if (desktopUid < 0 || request.sendingUid != desktopUid || request.replyTo == null) return true;
        if (request.what != SystemUiProtocol.LOAD && request.what != SystemUiProtocol.VISIBILITY) return true;
        Message result = Message.obtain(null, request.what);
        result.arg2 = request.arg2;
        try {
            if (components == null) {
                components = new ServiceComponents(new OemArchive(this));
                components.start();
            }
            boolean visible = components.visible(request.arg1 & View.SYSTEM_UI_FLAG_HIDE_NAVIGATION);
            result.arg1 = visible ? 1 : 0;
            if (request.what == SystemUiProtocol.LOAD) result.setData(components.loadRail());
            Log.i(TAG, "0412 MGDA visible=" + visible + " response=" + request.what);
        } catch (ReflectiveOperationException | PackageManager.NameNotFoundException
                 | RuntimeException | LinkageError error) {
            Log.e(TAG, "0412 组件请求失败", error);
            release();
            result.what = SystemUiProtocol.ERROR;
        }
        try {
            request.replyTo.send(result);
        } catch (RemoteException error) {
            Log.e(TAG, "桌面已断开", error);
        }
        return true;
    }

    private void release() {
        if (components != null) {
            components.stop();
            components = null;
        }
    }

    @Override
    public void onDestroy() {
        // 丢弃卸载前尚未处理的消息，阻止旧 Binder 在销毁后再次启动组件
        desktopUid = -1;
        requests.removeCallbacksAndMessages(null);
        release();
        super.onDestroy();
    }
}
