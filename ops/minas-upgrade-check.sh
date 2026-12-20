#!/bin/sh
# minas-upgrade-check.sh — 小米 NAS 固件升级前只读检查（在 NAS 上以 root 运行）
#
# 用法: sh minas-upgrade-check.sh [-u units-file] [--no-verify]
#   -u FILE        自定义 unit 清单（每行一个 unit，忽略空行与 # 注释）
#   --no-verify    跳过备份文件的 sha256sum -c 校验（只检查 SHA256SUMS 是否存在）
#
# 只读：不写入、不启动/停止任何服务。退出码 0 = 无 FAIL，1 = 有 FAIL，2 = 参数/环境错误。
set -u

UNITS_FILE=/data/minas-upgrade-units.txt
VERIFY=1
while [ $# -gt 0 ]; do
    case "$1" in
        -u)
            [ $# -ge 2 ] || { echo "缺少 -u 的参数" >&2; exit 2; }
            UNITS_FILE=$2
            shift 2
            ;;
        --no-verify)
            VERIFY=0
            shift
            ;;
        -h|--help)
            awk 'NR>1 && /^#/ {sub(/^# ?/, ""); print; next} NR>1 {exit}' "$0"
            exit 0
            ;;
        *)
            echo "未知参数: $1" >&2
            exit 2
            ;;
    esac
done

if [ "$(id -u)" != "0" ]; then
    echo "需要以 root 运行" >&2
    exit 2
fi

FAIL=0
WARN=0
ok()   { echo "[ OK ] $*"; }
warn() { echo "[WARN] $*"; WARN=$((WARN + 1)); }
fail() { echo "[FAIL] $*"; FAIL=$((FAIL + 1)); }

clean_line() {
    printf '%s' "$1" | tr -d '\r' | sed 's/#.*//; s/^[[:space:]]*//; s/[[:space:]]*$//'
}

echo "== 1/5 固件版本 =="
if [ -f /etc/minas.version ]; then
    ver=$(grep -o '"version"[[:space:]]*:[[:space:]]*"[^"]*"' /etc/minas.version 2>/dev/null \
        | head -n 1 | sed 's/.*"\([^"]*\)"$/\1/')
    if [ -n "${ver:-}" ]; then
        ok "当前固件: $ver"
    else
        warn "/etc/minas.version 存在但未解析出版本号"
    fi
else
    warn "/etc/minas.version 不存在，无法读取固件版本"
fi
echo "       （升级前记下这里；升级后确认是否变成目标版本）"

echo "== 2/5 第三方插件网页入口（root 工具的借用前提）=="
entries=""
count=0
for f in /nas/pool*/u*/plugin/pluginsrc/*/ui/*.cgi; do
    [ -f "$f" ] || continue
    count=$((count + 1))
    entries="$entries $(basename "$f" .cgi)"
done
if [ "$count" -gt 0 ]; then
    ok "可用插件入口 $count 个:${entries}"
else
    fail "未找到 /nas/pool*/u*/plugin/pluginsrc/*/ui/*.cgi —— 请先在应用商店安装迅雷/百度网盘这类第三方插件"
fi

echo "== 3/5 备份与校验 =="
bcount=0
for d in /nas/pool*/u*/data/.nas-config-backups/*/; do
    [ -d "$d" ] || continue
    if [ ! -f "$d/SHA256SUMS" ]; then
        warn "备份目录缺少 SHA256SUMS: $d"
        continue
    fi
    bcount=$((bcount + 1))
    if [ "$VERIFY" = "1" ]; then
        if (cd "$d" && sha256sum -c SHA256SUMS >/dev/null 2>&1); then
            ok "备份校验通过: $d"
        else
            fail "备份校验失败: $d"
        fi
    else
        ok "备份存在（未校验）: $d"
    fi
done
[ "$bcount" -gt 0 ] || fail "未找到带 SHA256SUMS 的备份目录（.../.nas-config-backups/*/）"

echo "== 4/5 自定义 unit 状态 =="
if [ -f "$UNITS_FILE" ]; then
    total=0
    active=0
    down=""
    while IFS= read -r line; do
        unit=$(clean_line "$line")
        [ -n "$unit" ] || continue
        total=$((total + 1))
        if systemctl is-active --quiet "$unit" 2>/dev/null; then
            active=$((active + 1))
        else
            down="$down $unit"
        fi
    done < "$UNITS_FILE"
    ok "清单 $UNITS_FILE: 共 $total 个，active $active 个"
    [ -z "$down" ] || warn "当前 inactive:$down"
    [ "$total" -gt 0 ] || warn "清单 $UNITS_FILE 为空"
else
    warn "未找到 unit 清单 $UNITS_FILE（可选，见 ops/README.md）"
fi

echo "== 5/5 磁盘余量 =="
for m in /data /nas/pool0; do
    [ -d "$m" ] || continue
    line=$(df -Pk "$m" 2>/dev/null | awk 'NR==2 {printf "可用 %.1f GiB（已用 %d%%）", $4 / 1048576, $5}')
    if [ -n "$line" ]; then
        ok "$m: $line"
    else
        warn "$m: 无法读取 df"
    fi
done

echo "----------------------------------------"
echo "结果: FAIL=$FAIL WARN=$WARN"
[ "$FAIL" -eq 0 ] || exit 1
exit 0
