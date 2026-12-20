# Ops

面向小米 NAS 宿主机的运维脚本，与具体插件无关。纯 POSIX sh，兼容 BusyBox ash，只依赖 NAS 自带的 `systemctl`、`sha256sum`、`df`、`sed`、`awk`。

前置：能通过 SSH 以 `root` 登录 NAS（固件升级后 2222 可能被停，先按 [固件升级与 root 恢复实录](../docs/nas/firmware-upgrade-and-root-recovery.md) 恢复）。

## 脚本

| 脚本 | 时机 | 作用 |
| --- | --- | --- |
| `minas-upgrade-check.sh` | 升级前 / 升级后复核 | **只读**：固件版本、第三方插件网页入口、备份 `SHA256SUMS` 校验、unit 清单状态、磁盘余量 |
| `minas-post-upgrade.sh` | 升级后 | 按清单把 inactive 的自定义 unit 拉起，等几秒后逐个复核（幂等） |

两个脚本都在本仓库 `ops/` 下，拷到 NAS 的 `/tmp` 运行即可（不需要安装）。

## 典型流程

```sh
# 1) 升级前：只读检查
sh /tmp/minas-upgrade-check.sh

# 2) OTA 升级、重启

# 3) 2222 不通 → 用 root 工具拿 root（见 docs/nas/firmware-upgrade-and-root-recovery.md §4）
#    在 root shell 里先恢复 2222：
systemctl start dropbear-remote.service

# 4) 回到 2222 的 SSH 后，拉起其余自定义 unit
sh /tmp/minas-post-upgrade.sh

# 5) 复核
sh /tmp/minas-upgrade-check.sh
```

## 参数

**`minas-upgrade-check.sh [-u units-file] [--no-verify]`**

- `-u FILE`：unit 清单，默认 `/data/minas-upgrade-units.txt`
- `--no-verify`：跳过 `sha256sum -c`，只检查 `SHA256SUMS` 是否存在
- 退出码：0 无 FAIL，1 有 FAIL，2 参数/环境错误

**`minas-post-upgrade.sh [-u units-file] [-w seconds]`**

- `-u FILE`：unit 清单，默认 `/data/minas-upgrade-units.txt`
- `-w SECONDS`：启动后等待复核的秒数，默认 5
- 退出码：0 全部 active，1 仍有非 active，2 参数/环境错误
- 只做 `systemctl start`；不改 unit 配置、不写文件

## unit 清单

默认路径 `/data/minas-upgrade-units.txt`，每行一个 unit，`#` 开头为注释。示例：

```text
# 常驻服务
dropbear-remote.service
minas-root-shell.service
caddy-tailscale.service
tailscaled-userspace.service
stash-mihomo.service
stash-new.service
clouddrive2-nas.service
manager-nas.service
# path / timer 触发
devicekeeper-keepalive.path
devicekeeper-host-probe.timer
# 定时器
dnspod-ddns.timer
duckdns-nas.timer
duckdns-cert-renew.timer
lzcylab-cert-renew.timer
manager-hosts-refresh.timer
stash-wildcard-cert-renew.timer
```

注意：`devicekeeper-keepalive.service` 由 `devicekeeper-keepalive.path` 触发，清单里放 `.path` 即可；`.timer` 直接写 timer 名。按自己机器上实际的自定义 unit 增删。
