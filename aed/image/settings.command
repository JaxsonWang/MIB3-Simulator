#!/bin/zsh -f
# 独立点击才会向运行中的联动会话发出原厂设置请求
exec "${0:A:h}/启动联动.command" --open settings
