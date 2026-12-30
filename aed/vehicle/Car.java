// 仅用于没有车载框架的独立 Android AVD，提供进程内的固定停车场景
package android.car;

import android.car.drivingstate.CarUxRestrictionsManager;
import android.car.hardware.property.CarPropertyManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.ServiceConnection;
import android.os.Binder;
import android.os.Handler;
import android.os.Looper;

public final class Car {
    private final Handler handler;
    private final Runnable notifyConnected;
    private final CarPropertyManager properties = new CarPropertyManager();
    private final CarInfoManager info = new CarInfoManager();
    private final CarUxRestrictionsManager ux = new CarUxRestrictionsManager();
    private boolean connected;

    private Car(ServiceConnection connection, Handler handler) {
        this.handler = handler;
        notifyConnected = () -> {
            connected = true;
            connection.onServiceConnected(
                    new ComponentName("me.i95.mib3simulator", "VirtualVehicle"), new Binder());
        };
    }

    public static Car createCar(Context context, ServiceConnection connection) {
        return new Car(connection, new Handler(Looper.getMainLooper()));
    }

    public void connect() {
        // 等 APK 保存返回的 Car 实例后再通知它，避免构造过程中重入
        handler.post(notifyConnected);
    }

    public void disconnect() {
        handler.removeCallbacks(notifyConnected);
        connected = false;
    }

    public boolean isConnected() {
        return connected;
    }

    public Object getCarManager(String name) {
        if (!connected) {
            throw new IllegalStateException("虚拟车辆尚未连接");
        }
        switch (name) {
            case "info":
                return info;
            case "property":
                return properties;
            case "uxrestriction":
                return ux;
            default:
                throw new IllegalArgumentException("未模拟的车辆服务 " + name);
        }
    }
}
