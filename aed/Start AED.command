#!/bin/zsh
# 只启动项目专用的 AED 桌面，保留独立 HMI 的运行状态
cd "${0:A:h}/.." || exit 1
if ! python3 aed/run.py; then
    read -rk 1 '?启动失败，按任意键关闭终端'
    exit 1
fi
