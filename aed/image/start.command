#!/bin/zsh -f
# 在用户自己的终端内运行，关闭终端即结束本次本机回环服务
umask 077
if ! command -v python3 >/dev/null; then
    print -u2 "需要原生 64 位 Python 3.10 或更新版本"
    exit 1
fi
python3 -IB "${0:A:h}/.program/aed/image/launch.py" "$@"
result=$?
if [[ $result != 0 && $result != 130 && -t 0 ]]; then
    read -rk 1 '?按任意键关闭终端'
fi
exit $result
