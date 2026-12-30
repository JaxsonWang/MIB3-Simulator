// 拖动只在同一进程的一次操作中传递当前图标，不解析外来启动命令
package com.elektrobit.aed.appdisplay;

import android.content.ClipData;
import android.content.ClipDescription;
import android.content.Context;
import android.content.Intent;

public final class DragAndDropHelper {
    public enum DragSource {
        HOME, FOLDER, MGDA
    }

    private App current;

    public ClipData toClipData(DragSource source, App app) {
        current = app;
        return ClipData.newPlainText(source.name(), app.getId());
    }

    public ClipData toClipData(DragSource source, Domain domain, String id, Intent intent, String name) {
        // 本地文件夹由原厂桌面按 ID 从拖动前的布局还原
        return toClipData(source, new App(id, true));
    }

    public DragSource getSource(ClipDescription description) {
        for (DragSource source : DragSource.values()) {
            if (source.name().equals(description.getLabel())) {
                return source;
            }
        }
        return null;
    }

    public App fromClipData(Context context, ClipData clip) {
        if (current == null || clip == null || clip.getItemCount() != 1) {
            return null;
        }
        return current.getId().equals(clip.getItemAt(0).getText()) ? current : null;
    }
}
