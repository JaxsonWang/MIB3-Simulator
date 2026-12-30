// 模拟器内的菜单项，仅持有供原厂桌面读取的标识和显示名称
package com.elektrobit.aed.appdisplay;

public abstract class HomeEntity {
    private final String id;
    private final String name;

    protected HomeEntity(String id, String name) {
        this.id = id;
        this.name = name;
    }

    public String getId() {
        return id;
    }

    public String getShownName() {
        return name;
    }
}
