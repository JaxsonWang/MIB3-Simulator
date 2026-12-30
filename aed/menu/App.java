// 菜单结果由当前构建的 LaunchTarget 决定，文件夹占位对象没有点击目标
package com.elektrobit.aed.appdisplay;

import android.content.Intent;

public final class App extends HomeEntity {
    private final Domain domain;
    private final Intent launch;

    App(String id) {
        this(id, false);
    }

    App(String id, boolean folder) {
        this(id, Domain.MIB, folder ? null : LaunchTarget.forMenu(id));
    }

    App(String id, Domain domain, Intent launch) {
        super(id, id);
        this.domain = domain;
        this.launch = launch;
    }

    public Domain getDomain() {
        return domain;
    }

    public int getAppCategory() {
        return 0;
    }

    public Intent getLaunchIntent() {
        // 搜索索引读取应用 Intent 的包名，只有拖动时的文件夹占位对象没有启动目标
        return launch == null ? null : new Intent(launch);
    }

    public boolean equals(Domain domain, String id) {
        return domain == getDomain() && getId().equals(id);
    }

    public boolean equals(App app) {
        return app != null && equals(app.getDomain(), app.getId());
    }

    @Override
    public boolean equals(Object item) {
        return item instanceof App && equals((App) item);
    }

    @Override
    public int hashCode() {
        return getId().hashCode();
    }
}
