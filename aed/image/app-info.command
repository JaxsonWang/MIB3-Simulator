#!/bin/zsh -f
# 只在已有联动窗口打开原厂应用信息
exec "${0:A:h}/启动联动.command" --open app-info
