"""发布 GitHub Release：python release.py

直接调用 GitHub API 上传 dist/ 里的产物，不依赖 gh CLI，也不执行 git push。
代理默认取 HTTPS_PROXY，取不到时用本机 127.0.0.1:7897（Clash）。

令牌顺序：GH_TOKEN / GITHUB_TOKEN / NEKOSCOPE_TOKEN，最后回退到
git credential fill（只读取已保存的凭据，不做任何 git 操作）。

用法：
    python release.py --dry-run     # 只检查令牌、产物和连通性
    python release.py               # 创建 / 复用 v{版本} Release 并上传
    python release.py --tag v0.3.2  # 指定 tag
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
API = "https://api.github.com"
UPLOAD = "https://uploads.github.com"
DEFAULT_REPO = "1772631792/Monitor"
DEFAULT_PROXY = "http://127.0.0.1:7897"
TOKEN_ENV = ("GH_TOKEN", "GITHUB_TOKEN", "NEKOSCOPE_TOKEN")


class ReleaseError(RuntimeError):
    pass


def read_version() -> str:
    from monitor import __version__

    return __version__


def find_token() -> tuple[str, str]:
    for name in TOKEN_ENV:
        value = os.environ.get(name, "").strip()
        if value:
            return value, name
    # 只读凭据：等价于 git 在 push 时自己做的事，不产生提交或推送。
    try:
        result = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ReleaseError(f"读取 git 凭据失败：{exc}") from exc
    for line in result.stdout.splitlines():
        if line.startswith("password="):
            value = line.split("=", 1)[1].strip()
            if value:
                return value, "git credential"
    raise ReleaseError(
        "未找到 GitHub 令牌：设置 GH_TOKEN，或先在本机完成一次 GitHub 登录 / push。"
    )


def build_opener(proxy: str | None) -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = []
    if proxy:
        handlers.append(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    return urllib.request.build_opener(*handlers)


def request(
    opener: urllib.request.OpenerDirector,
    method: str,
    url: str,
    token: str,
    payload: dict | bytes | None = None,
    content_type: str = "application/json",
    timeout: float = 600,
) -> tuple[int, dict | list]:
    if payload is None:
        body = None
    elif isinstance(payload, bytes):
        body = payload
    else:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "NekoScope-release")
    if body is not None:
        req.add_header("Content-Type", content_type)
    try:
        with opener.open(req, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise ReleaseError(f"{method} {url} -> HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ReleaseError(f"{method} {url} 连接失败：{exc.reason}") from exc


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_assets(version: str) -> list[Path]:
    exe = DIST / "NekoScope.exe"
    bundle = DIST / f"NekoScope_v{version}_win64_onedir.zip"
    missing = [str(path) for path in (exe, bundle) if not path.exists()]
    if missing:
        raise ReleaseError(
            "缺少发布产物：\n  " + "\n  ".join(missing) + "\n先运行 python build.py 与 python build_fast.py。"
        )
    sums = DIST / "SHA256SUMS.txt"
    lines = [f"{sha256_of(path)}  {path.name}" for path in (exe, bundle)]
    sums.write_text("\n".join(lines) + "\n", encoding="ascii")
    return [exe, bundle, sums]


def release_body(version: str, assets: list[Path]) -> str:
    rows = "\n".join(
        f"| `{path.name}` | {path.stat().st_size / (1024 * 1024):.1f} MB |"
        for path in assets
        if path.suffix != ".txt"
    )
    return f"""**NekoScope v{version}** — 猫耳报文监视器：帧级时序、发送频率、请求 / 响应配对与异常定位。

### 本次更新
- 交互：移除与「导入 CSV」重复的「CSV 离线」数据源入口，导入后继续离线查看与编辑标记
- CAN / SLCAN：`t/T/r/R/d/D` 行分帧，标准 / 扩展帧、远程帧与 CAN FD，按 CAN ID 统计周期
- 模拟模式按协议生成 Modbus / CompoWay/F / FINS / CAN 流量，含异常响应、校验错与断帧
- CompoWay/F 请求响应识别与 BCC / 结束码；FINS/TCP 节点握手、DM 读写与请求配对
- 周期面板分组定位、地址筛选、最近一帧预览；CSV 保留人工标记与分组
- 稳定性：CSV 导入 64 MB / 30000 帧上限、`crash.log`、回显表与分帧缓冲上限
- 猫耳图标、空格暂停、可配置快捷键、双主题与报文表 / HEX 字号调整

### 下载
| 文件 | 大小 |
| --- | --- |
{rows}

- `NekoScope.exe`：单文件，双击即用（启动时解压到临时目录，稍慢）
- `NekoScope_v{version}_win64_onedir.zip`：目录版，解压后运行 `NekoScope\\NekoScope.exe`，启动更快
- `SHA256SUMS.txt`：上面两个文件的校验值
"""


def ensure_release(
    opener: urllib.request.OpenerDirector,
    repo: str,
    tag: str,
    title: str,
    body: str,
    token: str,
) -> dict:
    url = f"{API}/repos/{repo}/releases"
    payload = {
        "tag_name": tag,
        "target_commitish": "main",
        "name": title,
        "body": body,
        "draft": False,
        "prerelease": False,
    }
    try:
        status, data = request(opener, "POST", url, token, payload)
        return data  # type: ignore[return-value]
    except ReleaseError as exc:
        text = str(exc)
        if "HTTP 422" not in text or "already_exists" not in text:
            raise
    status, data = request(opener, "GET", f"{API}/repos/{repo}/releases/tags/{tag}", token)
    if not isinstance(data, dict):
        raise ReleaseError("读取已存在的 Release 失败")
    print(f"Release {tag} 已存在，复用 #{data.get('id')}")
    return data


def delete_asset(
    opener: urllib.request.OpenerDirector,
    repo: str,
    release_id: int,
    name: str,
    token: str,
) -> None:
    status, assets = request(
        opener, "GET", f"{API}/repos/{repo}/releases/{release_id}/assets", token
    )
    if not isinstance(assets, list):
        return
    for asset in assets:
        if asset.get("name") == name:
            request(opener, "DELETE", asset["url"], token)
            print(f"  覆盖旧附件 {name}")


def upload_asset(
    opener: urllib.request.OpenerDirector,
    repo: str,
    release_id: int,
    path: Path,
    token: str,
    timeout: float = 600,
) -> dict:
    delete_asset(opener, repo, release_id, path.name, token)
    url = (
        f"{UPLOAD}/repos/{repo}/releases/{release_id}/assets?"
        + urllib.parse.urlencode({"name": path.name})
    )
    status, data = request(
        opener,
        "POST",
        url,
        token,
        path.read_bytes(),
        "application/octet-stream",
        timeout,
    )
    if not isinstance(data, dict):
        raise ReleaseError(f"上传 {path.name} 返回异常")
    return data


def uploaded_names(
    opener: urllib.request.OpenerDirector,
    repo: str,
    release_id: int,
    token: str,
) -> set[str]:
    status, assets = request(
        opener, "GET", f"{API}/repos/{repo}/releases/{release_id}/assets", token
    )
    if not isinstance(assets, list):
        return set()
    return {asset.get("name") for asset in assets if asset.get("state") == "uploaded"}


def main() -> None:
    parser = argparse.ArgumentParser(description="发布 NekoScope GitHub Release")
    parser.add_argument("--tag", help="Release tag，默认 v{版本}")
    parser.add_argument("--repo", default=os.environ.get("NEKOSCOPE_REPO", DEFAULT_REPO))
    parser.add_argument("--proxy", default=os.environ.get("HTTPS_PROXY") or DEFAULT_PROXY)
    parser.add_argument("--no-proxy", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="只检查，不创建")
    parser.add_argument("--skip-existing", action="store_true", help="跳过已上传的同名附件")
    parser.add_argument("--timeout", type=float, default=1800, help="单个附件上传超时秒数")
    parser.add_argument("--retries", type=int, default=3, help="附件上传失败重试次数")
    args = parser.parse_args()

    version = read_version()
    tag = args.tag or f"v{version}"
    title = f"NekoScope v{version}"
    proxy = None if args.no_proxy else args.proxy
    token, token_source = find_token()
    assets = collect_assets(version)

    print(f"仓库：{args.repo}")
    print(f"版本：{version}（tag {tag}）")
    print(f"代理：{proxy or '直连'}")
    print(f"令牌：来自 {token_source}（已隐藏）")
    for path in assets:
        print(f"附件：{path.name}  {path.stat().st_size / (1024 * 1024):.2f} MB")

    opener = build_opener(proxy)
    status, repo_info = request(opener, "GET", f"{API}/repos/{args.repo}", token)
    if not isinstance(repo_info, dict):
        raise ReleaseError("仓库信息读取失败")
    print(f"连通性：HTTP {status} · {repo_info.get('full_name')}")

    if args.dry_run:
        print("dry-run：未创建 Release，也未上传附件。")
        return

    release = ensure_release(opener, args.repo, tag, title, release_body(version, assets), token)
    release_id = int(release["id"])
    print(f"Release #{release_id} · {release.get('html_url')}")

    done = (
        uploaded_names(opener, args.repo, release_id, token)
        if args.skip_existing
        else set()
    )
    for path in assets:
        if path.name in done:
            print(f"  跳过已上传 {path.name}")
            continue
        for attempt in range(1, max(1, args.retries) + 1):
            try:
                data = upload_asset(
                    opener, args.repo, release_id, path, token, args.timeout
                )
            except ReleaseError as exc:
                if attempt >= args.retries:
                    raise
                print(f"  {path.name} 上传失败（{str(exc)[:120]}），第 {attempt} 次重试…")
                time.sleep(3)
            else:
                print(f"  已上传 {path.name}（{data.get('size', 0) / (1024 * 1024):.1f} MB）")
                break

    print(f"\n完成：{release.get('html_url')}")
    print("提示：Release 附件由 GitHub 直接托管，不需要 git push 产物文件。")


if __name__ == "__main__":
    try:
        main()
    except ReleaseError as exc:
        print(f"发布失败：{exc}", file=sys.stderr)
        sys.exit(1)
