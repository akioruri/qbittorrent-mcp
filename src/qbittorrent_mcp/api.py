import asyncio
import base64
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qsl

import httpx

# 搜索相关常量
SEARCH_MAX_RETRIES = 10
SEARCH_RETRY_DELAY_SECONDS = 1.0

LOGIN_FAILED = "Login failed, unable to get SID"
# 网络请求失败、响应解析失败、以及响应结构不符合预期时可能抛出的异常
API_ERRORS = (
    httpx.HTTPError,
    OSError,
    ValueError,
    TypeError,
    AttributeError,
    KeyError,
)
FORM_HEADERS = {
    "Accept": "*/*",
    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
}


async def login_to_qbittorrent(
    username: str, password: str, host: str
) -> httpx.Cookies | None:
    """
    Login to qBittorrent WebUI and get session cookie

    Args:
        username: Username
        password: Password
        host: qBittorrent WebUI host address

    Returns:
        Cookies containing the session on success, None on failure
    """
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{host}/api/v2/auth/login",
            data={"username": username, "password": password},
        )

        # qBittorrent v5.x 返回 204，v4.x 返回 200
        if response.status_code in (200, 204):
            return response.cookies
        return None


async def add_torrent_api(query: str, host: str, username: str, password: str) -> str:
    """
    Add torrent files to qBittorrent

    Args:
        query: Query string containing torrent file path
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Status and message of the add operation
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        try:
            data = json.loads(query)
        except json.JSONDecodeError:
            # If not valid JSON, assume single file path
            file_paths = [query.strip()]
        else:
            if isinstance(data, list):
                file_paths = data
            elif isinstance(data, dict) and "file_paths" in data:
                file_paths = data["file_paths"]
            else:
                return (
                    "Error: JSON format not recognized, please provide required format"
                )

        if not file_paths:
            return "Error: No torrent file path provided"

        results = []
        async with httpx.AsyncClient() as client:
            for file_path in file_paths:
                if not os.path.exists(file_path):
                    results.append(f"File does not exist: {file_path}")
                    continue

                file_name = os.path.basename(file_path)
                try:
                    file_content = await asyncio.to_thread(Path(file_path).read_bytes)
                except OSError as e:
                    results.append(f"Error reading file {file_path}: {e!s}")
                    continue

                files = {
                    "torrents": (
                        file_name,
                        file_content,
                        "application/x-bittorrent",
                    )
                }
                # Explicitly set HTTP request headers
                headers = {
                    "Accept": "*/*",
                    "Host": host.replace("http://", "").replace("https://", ""),
                }

                response = await client.post(
                    f"{host}/api/v2/torrents/add",
                    files=files,
                    cookies=cookies,
                    headers=headers,
                )

                if response.status_code == 200:
                    results.append(f"Successfully added torrent file: {file_name}")
                elif response.status_code == 415:
                    results.append(f"Invalid torrent file: {file_name}")
                else:
                    results.append(
                        f"Failed to add torrent file {file_name}: status code {response.status_code}"
                    )

        return "\n".join(results)
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def add_magnet_api(magnet: str, host: str, username: str, password: str) -> str:
    """Submit a BitTorrent magnet link with qBittorrent's default settings."""
    query = magnet[len("magnet:?"):]
    if (
        not magnet.lower().startswith("magnet:?")
        or "magnet:?" in query.lower()
        or re.search(r"[\x00-\x20\x7f-\x9f\s#]|%(?![0-9a-fA-F]{2})", magnet)
    ):
        return "Error: Expected a single valid magnet:? link"

    # Decode only for validation. The original URI is sent to qBittorrent.
    torrent_ids = set()
    for key, value in parse_qsl(query):
        if key != "xt":
            continue
        match = re.fullmatch(
            r"urn:(?:btih:([0-9a-f]{40}|[a-z2-7]{32})|btmh:1220([0-9a-f]{64}))",
            value.lower(),
            flags=re.ASCII,
        )
        if not match:
            continue
        v1_hash, v2_hash = match.groups()
        if v2_hash:
            # qBittorrent uses a 20-byte torrent ID for a v2 info hash.
            torrent_ids.add(v2_hash[:40])
        elif len(v1_hash) == 32:
            torrent_ids.add(base64.b32decode(v1_hash, casefold=True).hex())
        else:
            torrent_ids.add(v1_hash)
    if not torrent_ids:
        return "Error: Magnet link must contain a valid BitTorrent hash in xt"

    try:
        cookies = await login_to_qbittorrent(username, password, host)
        if not cookies:
            return LOGIN_FAILED

        async with httpx.AsyncClient(cookies=cookies) as client:
            response = await client.post(
                f"{host}/api/v2/torrents/add",
                files={"urls": (None, magnet)},
            )
            response.raise_for_status()
            if response.status_code == 202 and response.text.strip() != "Fails.":
                return await _check_pending_magnet(client, host, torrent_ids)
    except httpx.HTTPStatusError as error:
        return f"Error: qBittorrent returned HTTP {error.response.status_code}"
    except API_ERRORS:
        return "Error: Could not submit the magnet link to qBittorrent"

    if response.text.strip() == "Ok." or _magnet_receipt_succeeded(response):
        return (
            "qBittorrent accepted the magnet link. "
            "Metadata retrieval and download start are unconfirmed."
        )
    return "Error: qBittorrent did not accept the magnet link"


def _magnet_receipt_succeeded(response: httpx.Response) -> bool:
    try:
        receipt = response.json()
    except ValueError:
        return False
    return (
        isinstance(receipt, dict)
        and type(receipt.get("success_count")) is int
        and receipt["success_count"] == 1
        and receipt.get("failure_count", 0) == 0
        and receipt.get("pending_count", 0) == 0
    )


async def _check_pending_magnet(
    client: httpx.AsyncClient, host: str, torrent_ids: set[str]
) -> str:
    pending = "qBittorrent is still processing the magnet link. Torrent creation is unconfirmed."
    try:
        response = await client.get(
            f"{host}/api/v2/torrents/info",
            params={"hashes": "|".join(sorted(torrent_ids))},
        )
        response.raise_for_status()
        torrents = response.json()
    except API_ERRORS:
        return pending
    if isinstance(torrents, list) and any(
        isinstance(torrent, dict)
        and str(torrent.get("hash", "")).lower() in torrent_ids
        for torrent in torrents
    ):
        return "qBittorrent torrent created. Metadata retrieval and download start are unconfirmed."
    return pending


async def delete_torrent_api(
    hashes: str,
    delete_files: bool = False,
    host: str = "",
    username: str = "",
    password: str = "",
) -> str:
    """
    Delete torrents from qBittorrent

    Args:
        hashes: Torrent hash values to delete, multiple hashes separated by |, or use 'all' to delete all torrents
        delete_files: If True, also delete downloaded files
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of delete operation
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        data = {"hashes": hashes, "deleteFiles": str(delete_files).lower()}

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/delete",
                data=data,
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                if hashes == "all":
                    return "Successfully deleted all torrents"
                return f"Successfully deleted specified torrent: {hashes}"

            try:
                body = response.json()
            except ValueError:
                body = response.text
            return f"Failed to delete torrent, HTTP status code: {response.status_code}, response body: {body}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def pause_torrent_api(
    hashes: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Pause torrents

    Args:
        hashes: Torrent hash values to pause, multiple hashes separated by |, or use 'all' to pause all torrents
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of pause operation
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/stop",
                data={"hashes": hashes},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                if hashes == "all":
                    return "Successfully paused all torrents"
                return f"Successfully paused specified torrent: {hashes}"
            return f"Failed to pause torrent: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def resume_torrent_api(
    hashes: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Resume torrents

    Args:
        hashes: Torrent hash values to resume, multiple hashes separated by |, or use 'all' to resume all torrents
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of resume operation
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/start",
                data={"hashes": hashes},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                if hashes == "all":
                    return "Successfully resumed all torrents"
                return f"Successfully resumed specified torrent: {hashes}"
            return f"Failed to resume torrent: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def get_torrent_trackers_urls(
    hash: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Get torrent trackers

    Args:
        hash: Torrent hash value to get trackers for
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Formatted string containing torrent trackers
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{host}/api/v2/torrents/trackers",
                params={"hash": hash},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code != 200:
                return f"Failed to get torrent trackers: status code {response.status_code}"

            trackers = response.json()
            if not trackers:
                return "This torrent has no trackers"

            # Exclude DHT, PeX, LSD and other special trackers, only get actual URLs
            tracker_urls = [
                url
                for tracker in trackers
                if (url := tracker.get("url")) and not url.startswith("** [")
            ]

            if not tracker_urls:
                return "This torrent has no valid tracker URLs"

            return ",".join(tracker_urls)
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def set_global_download_limit_api(
    limit: int, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Set global download speed limit

    Args:
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of setting speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/transfer/setDownloadLimit",
                data={"limit": limit},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                return f"Successfully set speed limit: {limit}"
            return f"Failed to set speed limit: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def set_global_upload_limit_api(
    limit: int, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Set global upload speed limit

    Args:
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of setting speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/transfer/setUploadLimit",
                data={"limit": limit},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                return f"Successfully set speed limit: {limit}"
            return f"Failed to set speed limit: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def get_application_version_api(
    host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Get qBittorrent version

    Returns:
        qBittorrent version
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{host}/api/v2/app/version",
                cookies=cookies,
                headers={"Accept": "*/*"},
            )

            if response.status_code == 200:
                return response.text.strip()
            return (
                f"Failed to get qBittorrent version: status code {response.status_code}"
            )
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def rename_torrent_api(
    hash: str, name: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Rename a torrent (the name shown in qBittorrent)

    Args:
        hash: Torrent hash value
        name: New torrent name
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of renaming the torrent
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/rename",
                data={"hash": hash, "name": name},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                return f"Successfully renamed torrent: {hash} -> {name}"
            return f"Failed to rename torrent: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def get_torrent_files_api(
    hash: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    List files inside a torrent

    Args:
        hash: Torrent hash value
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Formatted list of files, including index (used as id for set_file_priority),
        name (used as old_path for rename_torrent_file), size, progress and priority
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/files",
                data={"hash": hash},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code != 200:
                return (
                    f"Failed to get torrent files: status code {response.status_code}"
                )

            files = response.json()
            if not files:
                return "This torrent has no files"

            lines = []
            for f in files:
                progress = f.get("progress", 0) * 100
                size_mb = f.get("size", 0) / (1024**2)
                lines.append(
                    f"[{f.get('index')}] {f.get('name')}\n"
                    f"  Size: {size_mb:.2f} MB | Progress: {progress:.1f}% | Priority: {f.get('priority')}"
                )
            return "\n\n".join(lines)
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def rename_torrent_file_api(
    hash: str,
    old_path: str,
    new_path: str,
    host: str = "",
    username: str = "",
    password: str = "",
) -> str:
    """
    Rename a file inside a torrent

    Args:
        hash: Torrent hash value
        old_path: Current file path inside the torrent, as returned by the torrent contents API (relative to the torrent root)
        new_path: New file path inside the torrent (relative to the torrent root)
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of renaming the file
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/renameFile",
                data={"hash": hash, "oldPath": old_path, "newPath": new_path},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                return f"Successfully renamed file in torrent {hash}: {old_path} -> {new_path}"
            return f"Failed to rename file: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def rename_torrent_folder_api(
    hash: str,
    old_path: str,
    new_path: str,
    host: str = "",
    username: str = "",
    password: str = "",
) -> str:
    """
    Rename a folder inside a torrent

    Args:
        hash: Torrent hash value
        old_path: Current folder path inside the torrent (relative to the torrent root)
        new_path: New folder path inside the torrent (relative to the torrent root)
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of renaming the folder
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/renameFolder",
                data={"hash": hash, "oldPath": old_path, "newPath": new_path},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                return f"Successfully renamed folder in torrent {hash}: {old_path} -> {new_path}"
            return f"Failed to rename folder: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def batch_rename_api(
    hash: str, renames: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Rename multiple files and folders inside a torrent in one batch

    Args:
        hash: Torrent hash value
        renames: JSON array of rename operations, each item is an object with
            old_path, new_path and optional type ("file" or "folder", defaults to "file").
            Operations are executed sequentially in the given order, because renaming
            a folder changes the paths of everything inside it.
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Summary with per-item results; a failed item does not stop the rest
    """
    try:
        operations = json.loads(renames)
    except json.JSONDecodeError as e:
        return f"Error: invalid renames JSON: {e!s}"

    if not isinstance(operations, list) or not operations:
        return "Error: renames must be a non-empty JSON array"

    parsed = []
    for i, op in enumerate(operations):
        if not isinstance(op, dict):
            return f"Error: renames[{i}] must be an object"
        old_path = op.get("old_path")
        new_path = op.get("new_path")
        kind = op.get("type", "file")
        if not isinstance(old_path, str) or not old_path:
            return f"Error: renames[{i}].old_path must be a non-empty string"
        if not isinstance(new_path, str) or not new_path:
            return f"Error: renames[{i}].new_path must be a non-empty string"
        if kind not in ("file", "folder"):
            return f"Error: renames[{i}].type must be 'file' or 'folder'"
        parsed.append((old_path, new_path, kind))

    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    results = []
    succeeded = 0
    try:
        async with httpx.AsyncClient() as client:
            for old_path, new_path, kind in parsed:
                endpoint = "renameFolder" if kind == "folder" else "renameFile"
                try:
                    response = await client.post(
                        f"{host}/api/v2/torrents/{endpoint}",
                        data={"hash": hash, "oldPath": old_path, "newPath": new_path},
                        cookies=cookies,
                        headers=FORM_HEADERS,
                    )
                except API_ERRORS as e:
                    results.append(f"[FAIL] {kind} {old_path} -> {new_path}: {e!s}")
                    continue

                if response.status_code == 200:
                    succeeded += 1
                    results.append(f"[OK] {kind} {old_path} -> {new_path}")
                else:
                    results.append(
                        f"[FAIL] {kind} {old_path} -> {new_path}: status code {response.status_code}"
                    )
    except API_ERRORS as e:
        results.append(f"[ABORTED] remaining operations skipped: {e!s}")

    summary = f"Batch rename finished: {succeeded}/{len(parsed)} succeeded"
    return summary + "\n" + "\n".join(results)


async def set_file_priority_api(
    hash: str,
    id: str,
    priority: int,
    host: str = "",
    username: str = "",
    password: str = "",
) -> str:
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
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/filePrio",
                data={"hash": hash, "id": id, "priority": priority},
                cookies=cookies,
                headers=FORM_HEADERS,
            )

            if response.status_code == 200:
                return f"Successfully set file priority: {hash}:{id}:{priority}"
            return f"Failed to set file priority: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def set_torrent_download_limit_api(
    hash: str, limit: int, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Set torrent download speed limit

    Args:
        hash: Torrent hash value
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of setting torrent download speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/setDownloadLimit",
                data={"hashes": hash, "limit": limit},
                cookies=cookies,
                headers={
                    "Accept": "*/*",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )

            if response.status_code == 200:
                return f"Successfully set torrent download speed limit: {hash}:{limit}"
            return f"Failed to set torrent download speed limit: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def set_torrent_upload_limit_api(
    hash: str, limit: int, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Set torrent upload speed limit

    Args:
        hash: Torrent hash value
        limit: Speed limit value, in bytes/second
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Returns:
        Result message of setting torrent upload speed limit
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/setUploadLimit",
                data={"hashes": hash, "limit": limit},
                cookies=cookies,
                headers={
                    "Accept": "*/*",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )

            if response.status_code == 200:
                return f"Successfully set torrent upload speed limit: {hash}:{limit}"
            return f"Failed to set torrent upload speed limit: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def add_trackers_to_torrent_api(
    hash: str, trackers: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Add trackers to torrent

    Args:
        hash: Torrent hash value
        trackers: Tracker URLs as a string. Multiple URLs should be separated by the literal string "%0A" (URL-encoded newline)
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Example:
        hash=8c212779b4abde7c6bc608063a0d008b7e40ce32&urls=http://192.168.0.1/announce%0Audp://192.168.0.1:3333/dummyAnnounce

    Returns:
        Result message of adding trackers
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/addTrackers",
                data={"hash": hash, "urls": trackers},
                cookies=cookies,
                headers={
                    "Accept": "*/*",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )

            if response.status_code == 200:
                return f"Successfully added trackers: {hash}:{trackers}"
            return f"Failed to add trackers: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def add_torrent_tags_api(
    hash: str, tags: str, host: str = "", username: str = "", password: str = ""
) -> str:
    """
    Add torrent tags

    Args:
        hash: Torrent hash value (or multiple hashes separated by |)
        tags: Tags as a comma-separated string (e.g., "TagName1,TagName2")
        host: qBittorrent WebUI host address
        username: Username
        password: Password

    Example:
        hashes=8c212779b4abde7c6bc608063a0d008b7e40ce32|284b83c9c7935002391129fd97f43db5d7cc2ba0&tags=TagName1,TagName2

    Returns:
        Result message of adding torrent tags
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return LOGIN_FAILED

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{host}/api/v2/torrents/addTags",
                data={"hashes": hash, "tags": tags},
                cookies=cookies,
                headers={
                    "Accept": "*/*",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )

            if response.status_code == 200:
                return f"Successfully added torrent tags: {hash}:{tags}"
            return f"Failed to add torrent tags: status code {response.status_code}"
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def _torrent_metadata_request(
    endpoint: str,
    host: str,
    username: str,
    password: str,
    *,
    data: dict[str, str] | None = None,
    success: str = "",
) -> str:
    try:
        cookies = await login_to_qbittorrent(username, password, host)
        if not cookies:
            return LOGIN_FAILED

        url = f"{host}/api/v2/torrents/{endpoint}"
        async with httpx.AsyncClient(cookies=cookies) as client:
            if data is None:
                response = await client.get(url)
            else:
                response = await client.post(url, data=data, headers=FORM_HEADERS)
            response.raise_for_status()
            if data is None:
                return json.dumps(response.json(), ensure_ascii=False)
            return success
    except httpx.HTTPStatusError as error:
        detail = error.response.text.strip()
        status = f"HTTP {error.response.status_code}"
        return f"Error: {status}: {detail}" if detail else f"Error: {status}"
    except API_ERRORS as error:
        return f"Error: {error!s}"


async def get_tags_api(host: str, username: str, password: str) -> str:
    return await _torrent_metadata_request("tags", host, username, password)


async def create_tags_api(tags: str, host: str, username: str, password: str) -> str:
    return await _torrent_metadata_request(
        "createTags", host, username, password,
        data={"tags": tags}, success=f"Tag creation request accepted: {tags}",
    )


async def delete_tags_api(tags: str, host: str, username: str, password: str) -> str:
    return await _torrent_metadata_request(
        "deleteTags", host, username, password,
        data={"tags": tags}, success=f"Tag deletion request accepted: {tags}",
    )


async def remove_torrent_tags_api(
    hashes: str, tags: str, host: str, username: str, password: str
) -> str:
    return await _torrent_metadata_request(
        "removeTags", host, username, password,
        data={"hashes": hashes, "tags": tags}, success="Tag removal request accepted",
    )


async def get_categories_api(host: str, username: str, password: str) -> str:
    return await _torrent_metadata_request("categories", host, username, password)


async def create_category_api(
    category: str, save_path: str, host: str, username: str, password: str
) -> str:
    return await _torrent_metadata_request(
        "createCategory", host, username, password,
        data={"category": category, "savePath": save_path},
        success=f"Created category: {category}",
    )


async def edit_category_api(
    category: str, save_path: str, host: str, username: str, password: str
) -> str:
    return await _torrent_metadata_request(
        "editCategory", host, username, password,
        data={"category": category, "savePath": save_path},
        success=f"Updated save path for category: {category}",
    )


async def remove_categories_api(
    categories: list[str], host: str, username: str, password: str
) -> str:
    if not categories or any(not name.strip() or "\n" in name for name in categories):
        return "Error: Provide one or more non-empty category names without newlines"

    return await _torrent_metadata_request(
        "removeCategories", host, username, password,
        data={"categories": "\n".join(categories)},
        success="Category removal request accepted",
    )


async def set_torrent_category_api(
    hashes: str, category: str, host: str, username: str, password: str
) -> str:
    return await _torrent_metadata_request(
        "setCategory", host, username, password,
        data={"hashes": hashes, "category": category},
        success="Torrent category change request accepted",
    )


async def get_torrent_list_api(
    host: str = "",
    username: str = "",
    password: str = "",
    *,
    category: str | None = None,
    tag: str | None = None,
) -> str:
    """
    Get torrent list
    """
    try:
        cookies = await login_to_qbittorrent(username, password, host)
        if not cookies:
            return LOGIN_FAILED

        params = {
            key: value
            for key, value in (("category", category), ("tag", tag))
            if value is not None
        }
        async with httpx.AsyncClient(cookies=cookies) as client:
            response = await client.get(
                f"{host}/api/v2/torrents/info",
                params=params,
                headers={"Accept": "*/*"},
            )

            if response.status_code != 200:
                return f"Failed to get torrent list: status code {response.status_code}"

            torrents = response.json()
            if not torrents:
                return "No torrents found"

            results = []
            for t in torrents:
                name = t.get("name", "Unknown")
                state = t.get("state", "unknown")
                progress = t.get("progress", 0) * 100
                dlspeed = t.get("dlspeed", 0)
                upspeed = t.get("upspeed", 0)
                size = t.get("size", 0)
                hash_val = t.get("hash", "")
                size_gb = size / (1024**3)
                dl_kb = dlspeed / 1024
                up_kb = upspeed / 1024
                results.append(
                    f"[{state}] {name}\n"
                    f"  Progress: {progress:.1f}% | Size: {size_gb:.2f} GB\n"
                    f"  DL: {dl_kb:.1f} KB/s | UP: {up_kb:.1f} KB/s\n"
                    f"  Hash: {hash_val}\n"
                    f"  Category: {t.get('category') or '(uncategorized)'}\n"
                    f"  Tags: {t.get('tags') or '(untagged)'}"
                )
            return "\n\n".join(results)
    except API_ERRORS as e:
        return f"Error: {e!s}"


async def search_torrents_api(
    pattern: str,
    category: str = "all",
    plugins: str = "all",
    max_size_gb: float = 5.0,
    limit: int = 100,
    offset: int = 0,
    host: str = "",
    username: str = "",
    password: str = "",
) -> str:
    """
    搜索种子

    Args:
        pattern: 搜索关键词
        category: 搜索类别 (all, movies, anime, books, tv, software等)，默认为all
        plugins: 搜索插件 (all或特定插件)，默认为all
        max_size_gb: 最大文件大小限制(GB)，默认为5GB
        limit: 内部参数，控制API返回的结果数量，默认为100
        offset: 内部参数，控制结果偏移量，默认为0
        host: qBittorrent WebUI主机地址
        username: 用户名
        password: 密码

    Returns:
        搜索结果的JSON字符串，包含过滤和排序后的top 10结果
    """
    cookies = await login_to_qbittorrent(username, password, host)
    if not cookies:
        return json.dumps({"error": "登录失败，无法获取SID"})

    try:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        }

        async with httpx.AsyncClient() as client:
            # Step 1: 启动搜索
            response = await client.post(
                f"{host}/api/v2/search/start",
                data={"pattern": pattern, "category": category, "plugins": plugins},
                cookies=cookies,
                headers=headers,
            )

            if response.status_code != 200:
                return json.dumps(
                    {
                        "error": f"启动搜索失败: 状态码 {response.status_code}",
                        "response": response.text,
                    }
                )

            search_id = response.json().get("id")
            if not search_id:
                return json.dumps(
                    {"error": "未能获取搜索ID", "response": response.json()}
                )

            # Step 2: 轮询获取搜索结果，带超时机制
            torrents = []
            status = None

            for attempt in range(SEARCH_MAX_RETRIES):
                response = await client.post(
                    f"{host}/api/v2/search/results",
                    data={"id": search_id, "limit": limit, "offset": offset},
                    cookies=cookies,
                    headers=headers,
                )

                if response.status_code != 200:
                    return json.dumps(
                        {
                            "error": f"获取搜索结果失败: 状态码 {response.status_code}",
                            "response": response.text,
                        }
                    )

                results = response.json()
                status = results.get("status")
                torrents = results.get("results", [])

                # 搜索完成，或已有结果且尝试多次，则结束轮询
                if status == "Stopped":
                    break
                if torrents and attempt >= 2:
                    break

                if attempt < SEARCH_MAX_RETRIES - 1:
                    await asyncio.sleep(SEARCH_RETRY_DELAY_SECONDS)

            if not torrents and status != "Stopped":
                return json.dumps(
                    {
                        "error": "搜索超时，未能获取到结果",
                        "search_id": search_id,
                        "status": status,
                    }
                )

            # Step 3: 过滤大于max_size_gb的文件
            max_size_bytes = max_size_gb * 1024 * 1024 * 1024
            filtered_torrents = [
                torrent
                for torrent in torrents
                if torrent.get("fileSize", 0) <= max_size_bytes
            ]

            # Step 4: 按nbSeeders降序排序，Step 5: 返回top 10
            sorted_torrents = sorted(
                filtered_torrents, key=lambda x: x.get("nbSeeders", 0), reverse=True
            )

            return json.dumps(
                {
                    "search_id": search_id,
                    "pattern": pattern,
                    "total_results": len(torrents),
                    "filtered_results": len(filtered_torrents),
                    "results": sorted_torrents[:10],
                },
                ensure_ascii=False,
                indent=2,
            )

    except API_ERRORS as e:
        return json.dumps({"error": f"错误: {e!s}"})
