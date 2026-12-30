// 专用虚拟座舱保持停车状态，原厂组件仍按自己的限制规则显示页面
package android.car.drivingstate;

public final class CarUxRestrictions {
    // CarSettingActivity 在连接车辆接口前构建一个初始状态
    public static final class Builder {
        public Builder(boolean requiresOptimization, int restrictions, long timestamp) {
            if (restrictions != 0) throw new IllegalArgumentException("仅支持停车场景");
        }

        public CarUxRestrictions build() {
            return new CarUxRestrictions();
        }
    }

    public int getActiveRestrictions() {
        return 0;
    }
}
