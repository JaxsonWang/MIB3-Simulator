// 专用测试座舱只投递一次静止状态，不保留监听器或访问外部传感器
package android.support.car.hardware;

public final class CarSensorManager {
    static final int DRIVING_STATUS = 11;

    public interface OnSensorChangedListener {
        void onSensorChanged(CarSensorManager manager, CarSensorEvent event);
    }

    public boolean addListener(OnSensorChangedListener listener, int sensor, int rate) {
        if (sensor != DRIVING_STATUS) {
            return false;
        }
        listener.onSensorChanged(this, new CarSensorEvent());
        return true;
    }
}
