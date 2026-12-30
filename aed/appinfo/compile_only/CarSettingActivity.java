// 仅供 javac 解析 0412 父类签名，不打入 DEX，运行时实现来自 CarSettings.apk
package com.android.car.settings.common;

public abstract class CarSettingActivity extends android.app.Activity {
    public void launchFragment(BaseFragment fragment) {
        throw new UnsupportedOperationException("compile only");
    }
}
