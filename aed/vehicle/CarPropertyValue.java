// P1 只有 INFO_MAKE 一项常量属性
package android.car.hardware;

import android.car.CarInfoManager;

public final class CarPropertyValue {
    public static final int INFO_MAKE = 286261505;

    public int getPropertyId() {
        return INFO_MAKE;
    }

    public Object getValue() {
        return new CarInfoManager().getManufacturer();
    }
}
