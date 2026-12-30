// 0412 桌面通过旧版属性监听器读取制造商，固定值仅在订阅时投递一次
package android.car.hardware.property;

import android.car.hardware.CarPropertyValue;

public final class CarPropertyManager {
    public interface CarPropertyEventListener {
        void onChangeEvent(CarPropertyValue value);
        void onErrorEvent(int propertyId, int areaId);
    }

    public boolean registerListener(CarPropertyEventListener listener, int propertyId, float rateHz) {
        if (propertyId != CarPropertyValue.INFO_MAKE) {
            return false;
        }
        listener.onChangeEvent(new CarPropertyValue());
        return true;
    }

    public void unregisterListener(CarPropertyEventListener listener) {
        // 没有后台数据源，初始投递结束即释放监听器
    }
}
