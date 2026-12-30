// 两端只共享原厂入口标识与固定回环地址，不接受可变主机、路径或附加参数
package me.i95.mib3simulator.link;

import java.util.Arrays;
import java.util.List;
import java.util.Collections;

public final class Routes {
    public static final String PACKAGE = "me.i95.mib3simulator.link";
    static final String ASSETS = "appassets.androidplatform.net";
    static final String ORIGIN = "https://" + ASSETS;
    static final String DESKTOP = "com.elektrobit.aed.home.app";
    static final String OPEN = PACKAGE + ".OPEN";
    static final String HOME = "native-home";
    static final String RESIDENT = ORIGIN + "/?aed=resident";
    private static final String PREFIX = ORIGIN + "/?aed=";
    private static final List<String> MENU = Collections.unmodifiableList(Arrays.asList(FirmwareMenu.IDS));

    public static List<String> menu() {
        return MENU;
    }

    private static boolean mmi(String id) {
        return id != null && id.startsWith("native-") && MENU.contains(id);
    }

    static boolean valid(String id) {
        return HOME.equals(id) || mmi(id);
    }

    public static String entry(String id) {
        if (!mmi(id)) {
            throw new IllegalArgumentException("未知的 AED 菜单");
        }
        return PREFIX + id;
    }

    static String menuId(String url) {
        if (url == null || !url.startsWith(PREFIX)) {
            return null;
        }
        String id = url.substring(PREFIX.length());
        return mmi(id) ? id : null;
    }
}
