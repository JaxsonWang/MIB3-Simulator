// 原厂 HomeController 使用的异步连接回调
package android.support.car;

public abstract class CarConnectionCallback {
    public abstract void onConnected(Car car);
    public abstract void onDisconnected(Car car);
}
