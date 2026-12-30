// 由原厂桌面渲染和编辑的本地文件夹
package com.elektrobit.aed.appdisplay;

import java.util.ArrayList;
import java.util.List;

public final class Folder extends HomeEntity {
    private final List<App> apps;

    public Folder(String id, String name, List<App> apps) {
        super(id, name);
        this.apps = new ArrayList<>(apps);
    }

    public List<App> getApps() {
        return apps;
    }
}
