import os

from mcp.server.mcpserver import MCPServer

from .api import (
    add_magnet_api,
    add_torrent_api,
    add_torrent_tags_api,
    add_trackers_to_torrent_api,
    batch_rename_api,
    create_category_api,
    create_tags_api,
    delete_tags_api,
    delete_torrent_api,
    edit_category_api,
    get_application_version_api,
    get_categories_api,
    get_tags_api,
    get_torrent_files_api,
    get_torrent_list_api,
    get_torrent_trackers_urls,
    pause_torrent_api,
    remove_categories_api,
    remove_torrent_tags_api,
    rename_torrent_api,
    rename_torrent_file_api,
    rename_torrent_folder_api,
    resume_torrent_api,
    search_torrents_api,
    set_file_priority_api,
    set_global_download_limit_api,
    set_global_upload_limit_api,
    set_torrent_category_api,
    set_torrent_download_limit_api,
    set_torrent_upload_limit_api,
)

# Define key parameters - 优先从环境变量读取，否则使用默认值
DEFAULT_HOST = os.environ.get("QBITTORRENT_HOST") or "http://127.0.0.1:8080"
DEFAULT_USERNAME = os.environ.get("QBITTORRENT_USERNAME") or "admin"
DEFAULT_PASSWORD = os.environ.get("QBITTORRENT_PASSWORD") or "adminadmin"

# Initialize FastMCP server
app = MCPServer("qbittorrent")


@app.tool()
async def add_torrent(query: str) -> str:
    """
    Add torrent files to qBittorrent

    Args:
        query: Query string containing torrent file path, supports the following formats:
               1. JSON string: "{\"file_paths\": [\"path/to/file1.torrent\", \"path/to/file2.torrent\"]}"
               2. JSON string: "[\"path/to/file1.torrent\", \"path/to/file2.torrent\"]"
               3. Single file path: "path/to/file.torrent"

    Returns:
        Status and message of the add operation
    """
    return await add_torrent_api(
        query, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def add_magnet(magnet: str) -> str:
    """Add one BitTorrent magnet:? link using qBittorrent's default settings.

    For a pending request, check for the torrent by its info hash.
    Metadata retrieval and download start are unconfirmed.
    """
    return await add_magnet_api(
        magnet, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def delete_torrent(hashes: str, delete_files: bool = False) -> str:
    """
    Delete torrents from qBittorrent

    Args:
        hashes: Torrent hash values to delete, multiple hashes separated by |, or use 'all' to delete all torrents
        delete_files: If True, also delete downloaded files

    Returns:
        Result message of delete operation
    """
    return await delete_torrent_api(
        hashes, delete_files, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def pause_torrent(hashes: str) -> str:
    """
    Pause torrents

    Args:
        hashes: Torrent hash values to pause, multiple hashes separated by |, or use 'all' to pause all torrents

    Returns:
        Result message of pause operation
    """
    return await pause_torrent_api(
        hashes, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def resume_torrent(hashes: str) -> str:
    """
    Resume torrents

    Args:
        hashes: Torrent hash values to resume, multiple hashes separated by |, or use 'all' to resume all torrents

    Returns:
        Result message of resume operation
    """
    return await resume_torrent_api(
        hashes, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def get_torrent_trackers(hash: str) -> str:
    """
    Get torrent trackers

    Args:
        hash: Torrent hash value

    Returns:
        String containing tracker information
    """
    return await get_torrent_trackers_urls(
        hash, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def set_global_download_limit(limit: int) -> str:
    """
    Set global download speed limit

    Args:
        limit: Speed limit value, in bytes/second

    Returns:
        Result message of setting speed limit
    """
    return await set_global_download_limit_api(
        limit, host=DEFAULT_HOST, username=DEFAULT_USERNAME, password=DEFAULT_PASSWORD
    )


@app.tool()
async def set_global_upload_limit(limit: int) -> str:
    """
    Set global upload speed limit

    Args:
        limit: Speed limit value, in bytes/second

    Returns:
        Result message of setting speed limit
    """
    return await set_global_upload_limit_api(
        limit, host=DEFAULT_HOST, username=DEFAULT_USERNAME, password=DEFAULT_PASSWORD
    )


@app.tool()
async def get_application_version() -> str:
    """
    Get qBittorrent version

    Returns:
        qBittorrent version
    """
    return await get_application_version_api(
        host=DEFAULT_HOST, username=DEFAULT_USERNAME, password=DEFAULT_PASSWORD
    )


@app.tool()
async def rename_torrent(hash: str, name: str) -> str:
    """
    Rename a torrent (the name shown in qBittorrent)

    Args:
        hash: Torrent hash value
        name: New torrent name

    Returns:
        Result message of renaming the torrent
    """
    return await rename_torrent_api(
        hash, name, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def get_torrent_files(hash: str) -> str:
    """
    List files inside a torrent

    Args:
        hash: Torrent hash value

    Returns:
        Formatted list of files with index (used as id for set_file_priority),
        name (used as old_path for rename_torrent_file), size, progress and priority
    """
    return await get_torrent_files_api(
        hash, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def rename_torrent_file(hash: str, old_path: str, new_path: str) -> str:
    """
    Rename a file inside a torrent

    Args:
        hash: Torrent hash value
        old_path: Current file path inside the torrent (relative to the torrent root, get it from the file list)
        new_path: New file path inside the torrent (relative to the torrent root, keep the same directory structure)

    Returns:
        Result message of renaming the file
    """
    return await rename_torrent_file_api(
        hash, old_path, new_path, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def rename_torrent_folder(hash: str, old_path: str, new_path: str) -> str:
    """
    Rename a folder inside a torrent (requires qBittorrent v4.4.0 or later)

    Args:
        hash: Torrent hash value
        old_path: Current folder path inside the torrent (relative to the torrent root)
        new_path: New folder path inside the torrent (relative to the torrent root, keep the same parent directory)

    Returns:
        Result message of renaming the folder
    """
    return await rename_torrent_folder_api(
        hash, old_path, new_path, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def batch_rename(hash: str, renames: str) -> str:
    """
    Rename multiple files and folders inside a torrent in one batch

    Args:
        hash: Torrent hash value
        renames: JSON array of rename operations, executed sequentially in the given order.
                 Each item: {"old_path": "current/path", "new_path": "new/path", "type": "file" or "folder"}
                 "type" is optional and defaults to "file".
                 Note: renaming a folder changes the paths of everything inside it,
                 so order the operations accordingly.

    Returns:
        Summary with per-item results; a failed item does not stop the rest
    """
    return await batch_rename_api(
        hash, renames, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def set_file_priority(hash: str, id: str, priority: int) -> str:
    """
    Set file priority

    Args:
        hash: Torrent hash value
        id: correspond to file position inside the array returned by torrent contents API, e.g. id=0 for first file, id=1 for second file, etc.
        priority:
        Value	Description
        0	Do not download
        1	Normal priority
        6	High priority
        7	Maximal priority

    Returns:
        Result message of setting file priority
        HTTP Status Code	Scenario
        400	Priority is invalid
        400	At least one file id is not a valid integer
        404	Torrent hash was not found
        409	Torrent metadata hasn't downloaded yet
        409	At least one file id was not found
        200	All other scenarios
    """
    return await set_file_priority_api(
        hash, id, priority, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def set_torrent_download_limit(hash: str, limit: int) -> str:
    """
    Set torrent download speed limit

    Args:
        hash: Torrent hash value
        limit: Speed limit value, in bytes/second

    Returns:
        Result message of setting torrent download speed limit
    """
    return await set_torrent_download_limit_api(
        hash, limit, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def set_torrent_upload_limit(hash: str, limit: int) -> str:
    """
    Set torrent upload speed limit

    Args:
        hash: Torrent hash value
        limit: Speed limit value, in bytes/second

    Returns:
        Result message of setting torrent upload speed limit
    """
    return await set_torrent_upload_limit_api(
        hash, limit, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def add_trackers_to_torrent(hash: str, trackers: str) -> str:
    """
    Add trackers to torrent

    Args:
        hash: Torrent hash value
        trackers: Tracker URL, multiple URLs separated by %0A

    Returns:
        Result message of adding trackers
    """
    return await add_trackers_to_torrent_api(
        hash, trackers, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def add_torrent_tags(hash: str, tags: str) -> str:
    """
    Add torrent tags

    Args:
        hash: One torrent hash, multiple hashes separated by |, or 'all'.
        tags: Tag names separated by commas.

    Returns:
        Result message of adding torrent tags
    """
    return await add_torrent_tags_api(
        hash, tags, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def get_tags() -> str:
    """List all qBittorrent tags as a JSON array."""
    return await get_tags_api(DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD)


@app.tool()
async def create_tags(tags: str) -> str:
    """Create global tags. Separate multiple tag names with commas."""
    return await create_tags_api(tags, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD)


@app.tool()
async def delete_tags(tags: str) -> str:
    """Delete global tags and remove them from every torrent. Separate names with commas."""
    return await delete_tags_api(tags, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD)


@app.tool()
async def remove_torrent_tags(hashes: str, tags: str) -> str:
    """
    Remove tag assignments from torrents.

    Args:
        hashes: One torrent hash, multiple hashes separated by |, or 'all'.
        tags: Tag names separated by commas. An empty string removes all tags from the selected torrents.
    """
    return await remove_torrent_tags_api(
        hashes, tags, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def get_categories() -> str:
    """List qBittorrent download categories and their settings as a JSON object."""
    return await get_categories_api(DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD)


@app.tool()
async def create_category(category: str, save_path: str = "") -> str:
    """
    Create a qBittorrent download category.

    Args:
        category: Name of the new category.
        save_path: Save path on the qBittorrent host. Leave empty for the default path.
    """
    return await create_category_api(
        category, save_path, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def edit_category(category: str, save_path: str) -> str:
    """
    Update a category's save path. Automatic Torrent Management may relocate files.

    Args:
        category: Name of the existing category.
        save_path: Save path on the qBittorrent host. Use an empty string to reset it.
    """
    return await edit_category_api(
        category, save_path, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def remove_categories(categories: list[str]) -> str:
    """Remove the named categories and clear their torrent assignments."""
    return await remove_categories_api(
        categories, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def set_torrent_category(hashes: str, category: str) -> str:
    """
    Set the download category of torrents. Automatic Torrent Management may relocate files.

    Args:
        hashes: One torrent hash, multiple hashes separated by |, or 'all'.
        category: Name of an existing category. Use an empty string to clear the category.
    """
    return await set_torrent_category_api(
        hashes, category, DEFAULT_HOST, DEFAULT_USERNAME, DEFAULT_PASSWORD
    )


@app.tool()
async def get_torrent_list(category: str | None = None, tag: str | None = None) -> str:
    """
    List torrents with their categories and tags.

    Args:
        category: Filter by download category. Use an empty string for uncategorized torrents.
        tag: Filter by tag. Use an empty string for untagged torrents.
    """
    return await get_torrent_list_api(
        host=DEFAULT_HOST, username=DEFAULT_USERNAME, password=DEFAULT_PASSWORD,
        category=category, tag=tag,
    )


@app.tool()
async def search_torrents(
    pattern: str, category: str = "all", plugins: str = "all", max_size_gb: float = 5.0
) -> str:
    """
    搜索种子

    Args:
        pattern: 搜索关键词
        category: 搜索类别 (all, movies, anime, books, tv, software等)，默认为all
        plugins: 搜索插件 (all或特定插件)，默认为all
        max_size_gb: 最大文件大小限制(GB)，默认为5GB。结果会过滤掉大于此大小的文件

    Returns:
        搜索结果的JSON字符串，包含过滤和排序后的top 10结果，按种子数(nbSeeders)降序排列
    """
    return await search_torrents_api(
        pattern=pattern,
        category=category,
        plugins=plugins,
        max_size_gb=max_size_gb,
        host=DEFAULT_HOST,
        username=DEFAULT_USERNAME,
        password=DEFAULT_PASSWORD,
    )


def main() -> None:
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
