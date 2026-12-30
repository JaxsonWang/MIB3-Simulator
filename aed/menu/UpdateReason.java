// 原厂桌面监听器区分注册、应用变动和布局保存
package com.elektrobit.aed.appdisplay;

public enum UpdateReason {
    APP_INSTALL, APP_UNINSTALL, CONFIG_CHANGE_MGDA, CONFIG_CHANGE_HOME,
    APP_INFO_LIST_CHANGE, ON_REGISTER
}
