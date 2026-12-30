// 独立桌面沿用 0412 的顺序，MMI 入口返回桌面，原厂 Android 应用按驾驶员安装状态显示
package com.elektrobit.aed.appdisplay;

import android.content.Context;
import android.content.Intent;

import java.util.ArrayList;
import java.util.List;

final class LaunchTarget {
    private static final String HOME = "com.elektrobit.aed.home.app";

    // 与 0412 默认 home.elements 中的可用候选项一致，独立模式无需提取联动组件
    private static final String[] ENTRIES = {
            "native-radio", "native-media", "native-phone", "native-navi",
            "native-smart-phone-apps", "native-car", "native-favorites", "native-settings",
            "native-help", "native-users", "native-messaging", "com.jidouauto.refule",
            "com.jidouauto.parking", "com.jidouauto.smartlink", "com.jidouauto.data.volume"
    };

    static List<HomeEntity> menu(Context context) {
        List<HomeEntity> items = new ArrayList<>();
        for (String id : ENTRIES) {
            if (id.startsWith("native-")) {
                items.add(new App(id));
            } else {
                Intent intent = context.getPackageManager().getLaunchIntentForPackage(id);
                if (intent != null) items.add(new App(id, Domain.AED, intent));
            }
        }
        return items;
    }

    static void attach(Context context) {
        // 独立模式由原厂桌面独占内容区
    }

    static Intent forMenu(String id) {
        return new Intent(Intent.ACTION_MAIN)
                .setPackage(HOME)
                .setClassName(HOME, HOME + ".MainActivity")
                .addCategory(Intent.CATEGORY_HOME);
    }
}
