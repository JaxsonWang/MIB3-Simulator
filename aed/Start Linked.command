#!/bin/zsh
# 终端承载本次联动的 4420 回环服务
cd "${0:A:h}/.." || exit 1
if ! python3 aed/linked.py "$@"; then
    read -rk 1 '?联动失败，按任意键关闭终端'
    exit 1
fi
