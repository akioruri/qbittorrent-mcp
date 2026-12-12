# qbittorrent-mcp

[English](README.md) | 简体中文

一个基于 [MCP](https://modelcontextprotocol.io) 的服务器，通过 qBittorrent WebUI API 管理种子。接入后，AI 助手可以直接添加、暂停、限速、重命名种子，以及搜索资源。

## 功能

| 类别       | 工具                                                                                                             |
| ---------- | ---------------------------------------------------------------------------------------------------------------- |
| 种子管理   | `add_magnet`、`add_torrent`、`delete_torrent`、`pause_torrent`、`resume_torrent`、`get_torrent_list`             |
| 种子详情   | `get_torrent_trackers`、`add_trackers_to_torrent`                                                               |
| 标签       | `get_tags`、`create_tags`、`delete_tags`、`add_torrent_tags`、`remove_torrent_tags`                              |
| 下载分类   | `get_categories`、`create_category`、`edit_category`、`remove_categories`、`set_torrent_category`               |
| 文件管理   | `get_torrent_files`、`rename_torrent`、`rename_torrent_file`、`rename_torrent_folder`、`batch_rename`            |
| 文件优先级 | `set_file_priority`                                                                                              |
| 限速       | `set_global_download_limit`、`set_global_upload_limit`、`set_torrent_download_limit`、`set_torrent_upload_limit` |
| 搜索与信息 | `search_torrents`、`get_application_version`                                                                     |

## 环境要求

- Python 3.14 及以上
- [uv](https://docs.astral.sh/uv/)
- 已开启 WebUI 的 qBittorrent，且运行本服务器的机器能访问到它
- 使用 `search_torrents` 时，需要在 qBittorrent 中启用搜索插件

## 安装

```bash
git clone <repository-url>
cd qbittorrent-mcp
uv sync
```

## 配置

通过环境变量设置以下配置，例如写入 shell 配置文件，或放在 MCP 客户端的 `env` 配置中：

```bash
export QBITTORRENT_HOST=http://127.0.0.1:8080
export QBITTORRENT_USERNAME=admin
export QBITTORRENT_PASSWORD=adminadmin
```

| 变量                   | 说明                       | 默认值                  |
| ---------------------- | -------------------------- | ----------------------- |
| `QBITTORRENT_HOST`     | WebUI 地址，包括协议和端口 | `http://127.0.0.1:8080` |
| `QBITTORRENT_USERNAME` | WebUI 用户名               | `admin`                 |
| `QBITTORRENT_PASSWORD` | WebUI 密码                 | `adminadmin`            |

未设置的变量使用上表中的默认值。

## 运行

服务器使用 stdio 传输，通常由 MCP 客户端启动，无需手动运行。如需本地检查：

```bash
uv run qbittorrent-mcp
```

## 接入 MCP 客户端

以支持 `mcpServers` 配置格式的客户端（如 Claude Desktop）为例：

```json
{
  "mcpServers": {
    "qbittorrent": {
      "command": "/absolute/path/to/qbittorrent-mcp/.venv/bin/qbittorrent-mcp"
    }
  }
}
```

将路径替换为本项目 `.venv/bin/qbittorrent-mcp` 的绝对路径（需先运行 `uv sync` 创建虚拟环境）。如需传入凭据，可在服务器配置中添加 `env` 字段：

```json
{
  "mcpServers": {
    "qbittorrent": {
      "command": "/absolute/path/to/qbittorrent-mcp/.venv/bin/qbittorrent-mcp",
      "env": {
        "QBITTORRENT_HOST": "http://127.0.0.1:8080",
        "QBITTORRENT_USERNAME": "admin",
        "QBITTORRENT_PASSWORD": "adminadmin"
      }
    }
  }
}
```

## 使用示例

直接用自然语言描述需求即可，例如：

- “把这个磁力链接添加到 qBittorrent”，并附上完整的 `magnet:?` 链接
- "列出所有正在下载的种子"
- "暂停哈希为 `xxx` 的种子"
- "把全局上传限速设为 1 MB/s"
- "查看某个种子的文件列表，把第一个文件改名为 `movie.mkv`"
- "搜索 Ubuntu 24.04，列出做种数最多的前几个结果"
- “列出 `Linux` 下载分类下带 `review` 标签的种子”

## 注意事项

- `add_magnet(magnet)` 每次接受一条 `xt` 中含有效 BitTorrent 哈希的 `magnet:?` 链接。工具拒绝原始换行和控制字符，原样传递磁链，保存目录和启动行为沿用 qBittorrent 默认设置。收到 HTTP 202 后，工具按 info hash 查询任务，查到匹配项才报告已创建。元数据和下载状态可在种子列表中查看。
- 本地 `.torrent` 文件使用 `add_torrent(query)`。
- `get_tags` 和 `get_categories` 以 JSON 返回全局标签和下载分类。`get_torrent_list(category, tag)` 显示每个种子的分类和标签。省略某个筛选参数表示不限该字段，传空字符串可查找未分类或无标签的种子。
- 标签工具接收逗号分隔的标签名。`remove_torrent_tags` 解除指定种子的标签，`tags` 为空字符串时清空这些种子的所有标签。`delete_tags` 会从全局删除指定标签。
- `create_category` 可指定 qBittorrent 主机上的 `save_path`。`edit_category` 修改保存路径，`remove_categories` 接收分类名称数组。`set_torrent_category` 的 `category` 传空字符串可以清除种子分类。使用自动种子管理时，修改种子分类或分类保存路径可能会移动文件。
- `delete_torrent` 设置 `delete_files=True` 时会永久删除已下载的文件；`hashes` 为 `all` 时会删除全部种子。执行前请确认。
- `rename_torrent_file` 的 `old_path` 必须与种子内的相对路径完全一致（包括目录），可先用 `get_torrent_files` 获取。
- `rename_torrent_folder` 用于重命名种子内的文件夹，需要 qBittorrent v4.4.0 及以上版本；`old_path` 必须是种子内已存在的文件夹相对路径。
- `batch_rename` 接收 `{old_path, new_path, type}` 对象组成的 JSON 数组（`type` 为 `file` 或 `folder`，默认 `file`），按给定顺序串行执行。重命名文件夹会改变其内部所有内容的路径，请据此安排操作顺序。单条失败不会中断其余操作。
- `search_torrents` 结果会过滤掉超过 `max_size_gb`（默认 5 GB）的文件，并返回做种数最多的前 10 条。
- 限速单位为字节/秒。
- 所有工具的错误信息都以字符串返回给客户端，不会导致服务器退出。

## 验证工具发现

部署后，让 Friday 重新连接更新后的 MCP 服务并刷新工具列表。MCP `tools/list` 响应应包含 `add_magnet`，且有一个名为 `magnet` 的必填字符串参数。列出工具不会提交下载任务。

## 项目结构

```
src/qbittorrent_mcp/
├── api.py     # 调用 qBittorrent WebUI API 的异步函数
└── mcp.py     # MCP 服务器与工具注册，入口为 main()
```

## 许可证

见 [LICENSE](LICENSE)。
