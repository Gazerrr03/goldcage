# 可选的固定 IPv4 出口

这个工具适用于使用 Docker Compose 的个人单实例。假设你的供应商提供带用户名和密码的 SOCKS5 服务，且连接地址与预期的公网 IPv4 相同。比如符合这两个条件的 IPRoyal 静态代理。轮换地址、域名入口、连接地址与出口不同的服务都不在支持范围内。

运行时，GoldCage 的网络容器先连接已有的 SOCKS5 代理，再由它连接静态代理。保留原来的路由和 DNS 规则。桌面容器共享网络，不直接挂载代理文件。构建镜像时的 HTTP 代理仍由 `PROXY_URL` 决定。

## 首次配置

在仓库根目录执行命令。先按 README 完成基础配置并验证桌面可用，保存桌面工作。需要 Python 3.9+ 和 Docker Compose v2。

1. 运行 `python3 -B tools/isp_exit.py create`，依次输入出口 IPv4、端口、用户名、密码。用户名和密码输入时不显示。工具读取 `proxy/sing-box.json`，生成 `~/.config/goldcage/isp.json`，已有同名文件时会停止。
2. 将生成文件的**绝对路径**写入本机 `.env` 的 `SINGBOX_CONFIG`，一共只保留一行该设置。例如 `SINGBOX_CONFIG=/Users/yourname/.config/goldcage/isp.json`。请保存原来的设置以备回退。
3. 运行下列命令重建服务并检查出口，保留原来的数据卷。使用自定义项目名时，请确保所有命令都使用相同的 Compose 环境。

```sh
docker compose up -d --force-recreate --no-build --pull never net desktop
python3 -B tools/isp_exit.py verify
```

## 怎样看结果

检查从正在运行的桌面发出三个 HTTPS 请求，分别访问 AWS Check IP、ipify 和 Cloudflare Trace。这些第三方服务会看到出口 IP。工具仅显示各站是否匹配。

| 退出码 | 含义 |
| --- | --- |
| 0 | 至少两家返回预期地址，且没有不同地址 |
| 1 | 任意一家返回不同地址，请先检查当前配置 |
| 2 | 有效响应不足或配置异常，请检查代理、Docker 和桌面状态 |

检查只代表当时的连接。默认启动程序不会自动运行它。如果需要启动前核对，可把 `verify` 放在桌面服务就绪之后、浏览器打开之前，仅在返回 0 时打开浏览器。该工具不会持续监控或关闭已有连接。

## 私密信息与维护

- 代理文件在本机以明文保存，目录权限为 0700，文件权限为 0600。不要共享或提交这个文件。只使用可信的中转服务，SOCKS5 用户名和密码认证自身不提供加密。
- 生成的文件是当时配置的副本。更换本地端口或代理凭据后，先把原文件移到同一个私有目录下的备份文件名，再重新生成并重建两个服务。
- 恢复原配置时，将 `.env` 中的 `SINGBOX_CONFIG` 改回之前的值。原先没有这一行就移除这一行。重建服务即可，不需要删除数据卷。
- 运行离线测试可用 `python3 -B -m unittest discover -s tools -p 'test_isp_exit.py'`。本分支保留上游[许可证和署名](../LICENSE)，仅供许可范围内的非商业用途。
