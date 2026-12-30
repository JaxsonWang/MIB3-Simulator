// 原厂应用图标仍通过显式 Intent 触发，只把已声明的菜单交给常驻合成器
package com.elektrobit.aed.appdisplay;

import android.content.Context;
import android.content.Intent;
import android.net.Uri;

import java.util.ArrayList;
import java.util.List;

import me.i95.mib3simulator.link.HomeSession;
import me.i95.mib3simulator.link.Routes;

final class LaunchTarget {
    static List<HomeEntity> menu(Context context) {
        List<HomeEntity> items = new ArrayList<>();
        for (String key : Routes.menu()) {
            if (key.startsWith("native-")) {
                items.add(new App(key));
            } else {
                // 只让当前驾驶员能实际启动的 AED 包进入原厂 Home 网格
                Intent intent = context.getPackageManager().getLaunchIntentForPackage(key);
                if (intent != null) items.add(new App(key, Domain.AED, intent));
            }
        }
        return items;
    }

    static void attach(Context context) {
        HomeSession.register(context);
    }

    static Intent forMenu(String id) {
        return new Intent(Intent.ACTION_VIEW, Uri.parse(Routes.entry(id)))
                .setPackage(Routes.PACKAGE)
                .setClassName(Routes.PACKAGE, Routes.PACKAGE + ".MmiActivity");
    }
}
