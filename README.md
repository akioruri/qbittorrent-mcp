# qbittorrent-mcp

English | [简体中文](README.zh.md)

An [MCP](https://modelcontextprotocol.io) server that manages torrents through the qBittorrent WebUI API. Once connected, an AI assistant can add, pause, rate-limit and rename torrents directly, and search for resources.

## Features

| Category           | Tools                                                                                                            |
| ------------------ | ---------------------------------------------------------------------------------------------------------------- |
| Torrent management | `add_magnet`, `add_torrent`, `delete_torrent`, `pause_torrent`, `resume_torrent`, `get_torrent_list`             |
| Torrent details    | `get_torrent_trackers`, `add_trackers_to_torrent`                                                               |
| Tags               | `get_tags`, `create_tags`, `delete_tags`, `add_torrent_tags`, `remove_torrent_tags`                              |
| Download categories | `get_categories`, `create_category`, `edit_category`, `remove_categories`, `set_torrent_category`               |
| File management    | `get_torrent_files`, `rename_torrent`, `rename_torrent_file`, `rename_torrent_folder`, `batch_rename`            |
| File priority      | `set_file_priority`                                                                                              |
| Speed limits       | `set_global_download_limit`, `set_global_upload_limit`, `set_torrent_download_limit`, `set_torrent_upload_limit` |
| Search and info    | `search_torrents`, `get_application_version`                                                                     |

## Requirements

- Python 3.14 or later
- [uv](https://docs.astral.sh/uv/)
- qBittorrent with the WebUI enabled, reachable from the machine running this server
- For `search_torrents`, a search plugin enabled in qBittorrent

## Installation

```bash
git clone <repository-url>
cd qbittorrent-mcp
uv sync
```

## Configuration

Set the following environment variables, for example in your shell profile or in the MCP client's `env` configuration:

```bash
export QBITTORRENT_HOST=http://127.0.0.1:8080
export QBITTORRENT_USERNAME=admin
export QBITTORRENT_PASSWORD=adminadmin
```

| Variable               | Description                                | Default                 |
| ---------------------- | ------------------------------------------ | ----------------------- |
| `QBITTORRENT_HOST`     | WebUI address, including protocol and port | `http://127.0.0.1:8080` |
| `QBITTORRENT_USERNAME` | WebUI username                             | `admin`                 |
| `QBITTORRENT_PASSWORD` | WebUI password                             | `adminadmin`            |

If a variable is not set, the default shown above is used.

## Running

The server uses the stdio transport and is normally launched by an MCP client, so you do not need to run it manually. For a local check:

```bash
uv run qbittorrent-mcp
```

## Connecting an MCP client

Example using the `mcpServers` configuration format (such as Claude Desktop):

```json
{
  "mcpServers": {
    "qbittorrent": {
      "command": "/absolute/path/to/qbittorrent-mcp/.venv/bin/qbittorrent-mcp"
    }
  }
}
```

Replace the path with the absolute path to this project's `.venv/bin/qbittorrent-mcp` (run `uv sync` first to create it). To pass credentials, add an `env` block to the server entry:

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

## Usage examples

Describe what you need in natural language, for example:

- "Add this magnet link to qBittorrent" followed by the full `magnet:?` link
- "List all torrents that are downloading"
- "Pause the torrent with hash `xxx`"
- "Set the global upload limit to 1 MB/s"
- "Show the files of a torrent and rename the first one to `movie.mkv`"
- "Search for Ubuntu 24.04 and list the results with the most seeders"
- "List torrents in the `Linux` download category with the `review` tag"

## Notes

- `add_magnet(magnet)` takes one `magnet:?` URI with a valid BitTorrent hash in `xt`. It rejects raw newlines and control characters and passes the original URI to qBittorrent with its default save location and start settings. If qBittorrent returns HTTP 202, the tool checks for the torrent by info hash and confirms creation only when it finds a match. Check the torrent list for metadata and download status.
- Use `add_torrent(query)` for local `.torrent` files.
- `get_tags` and `get_categories` return the global tags and download categories as JSON. `get_torrent_list(category, tag)` shows each torrent's category and tags. Omit a filter to match any value, or pass an empty string to find uncategorized or untagged torrents.
- Tag tools take comma-separated names. `remove_torrent_tags` removes assignments from the selected torrents, with an empty `tags` value clearing all their tags. `delete_tags` removes the named tags globally.
- `create_category` accepts an optional `save_path` on the qBittorrent host. `edit_category` updates that path, and `remove_categories` accepts an array of category names. Use `set_torrent_category` with an empty `category` to clear a torrent's category. Changing a category or its save path can move files when Automatic Torrent Management applies.
- `delete_torrent` with `delete_files=True` permanently deletes downloaded files, and `hashes` set to `all` deletes every torrent. Double-check before running.
- The `old_path` of `rename_torrent_file` must exactly match the file's relative path inside the torrent, including directories. Use `get_torrent_files` to get it.
- `rename_torrent_folder` renames a folder inside a torrent and requires qBittorrent v4.4.0 or later. `old_path` must be an existing folder path relative to the torrent root.
- `batch_rename` takes a JSON array of `{old_path, new_path, type}` items (`type` is `file` or `folder`, defaults to `file`) and executes them sequentially in the given order. Renaming a folder changes the paths of everything inside it, so order operations accordingly. A failed item does not stop the rest.
- `search_torrents` filters out results larger than `max_size_gb` (default 5 GB) and returns the top 10 by seeders.
- Speed limits are in bytes per second.
- Tool errors are returned to the client as strings and do not stop the server.

## Verifying tool discovery

After deployment, reconnect Friday to the updated MCP server and refresh its tool list. The MCP `tools/list` response should include `add_magnet` with one required string argument named `magnet`. Listing tools does not submit a download.

## Project structure

```
src/qbittorrent_mcp/
├── api.py     # Async functions that call the qBittorrent WebUI API
└── mcp.py     # MCP server and tool registration; entry point is main()
```

## License

See [LICENSE](LICENSE).
