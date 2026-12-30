// 0412 的 HomeController 通过 support 接口订阅驻车状态，专用 AVD 不提供物理车载服务
package android.support.car;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.support.car.hardware.CarSensorManager;

public final class Car {
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Runnable notifyConnected;
    private final CarSensorManager sensors = new CarSensorManager();

    private Car(CarConnectionCallback callback) {
        notifyConnected = () -> callback.onConnected(this);
    }

    public static Car createCar(Context context, CarConnectionCallback callback) {
        return new Car(callback);
    }

    public void connect() {
        ui.post(notifyConnected);
    }

    public void disconnect() {
        ui.removeCallbacks(notifyConnected);
    }

    public Object getCarManager(String name) {
        if (!"sensor".equals(name)) {
            throw new IllegalArgumentException("未模拟的传感器服务 " + name);
        }
        return sensors;
    }
}
