#!/bin/zsh
# 双击打开目录选择框，保留终端作为离线服务控制台
cd -- "${0:A:h}" || exit 1
python3 mib3.py hmi "$@" || { read -r "?按回车键退出"; exit 1; }
