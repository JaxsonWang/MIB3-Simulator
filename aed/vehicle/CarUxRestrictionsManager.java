// 原厂协议展示页读取当前停车场景，模拟器不读写协议确认结果
package android.car.drivingstate;

public final class CarUxRestrictionsManager {
    public interface OnUxRestrictionsChangedListener {
        void onUxRestrictionsChanged(CarUxRestrictions state);
    }

    public CarUxRestrictions getCurrentCarUxRestrictions() {
        return new CarUxRestrictions();
    }

    public void registerListener(OnUxRestrictionsChangedListener listener) {
        listener.onUxRestrictionsChanged(getCurrentCarUxRestrictions());
    }

    public void unregisterListener() {
        // 固定场景没有后续变化
    }
}
