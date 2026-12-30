// 0412 原厂桌面读取的驾驶状态事件，仅表示本地虚拟座舱静止
package android.support.car.hardware;

public final class CarSensorEvent {
    public final int sensorType = CarSensorManager.DRIVING_STATUS;
    public final int[] intValues = {0};
}
