// 专用桌面与原厂组件宿主的 Binder 消息，仅传快捷栏资源和可见性
package me.i95.mib3simulator.link;

final class SystemUiProtocol {
    static final String SERVICE = Routes.PACKAGE + ".SystemUiHost";
    static final String[] IDS = {
            Routes.HOME, "native-radio", "native-media", "native-phone", "native-navi"
    };
    static final int LOAD = 1;
    static final int VISIBILITY = 2;
    static final int ERROR = 3;
}
