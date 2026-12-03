"""将 my_photos/<本地目录>/ 中的原图按相册映射压缩同步到 photos/<随机码>/，并生成各自 manifest.json。"""

import argparse
import json
import secrets
import string
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageOps

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR / "my_photos"
OUT_DIR = BASE_DIR / "photos"
ALBUMS_MAP_PATH = SRC_DIR / "albums.json"
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
SLUG_CHARS = string.ascii_lowercase + string.digits
MAX_LONG_EDGE = 1920
JPEG_QUALITY = 94
DEFAULT_TITLE = "Merry Christmas"


def load_albums_map() -> dict[str, str]:
    """读取本地目录名到线上随机码的映射表。"""
    if ALBUMS_MAP_PATH.is_file():
        data = json.loads(ALBUMS_MAP_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    return {}


def save_albums_map(mapping: dict[str, str]) -> None:
    """保存映射表到 my_photos/albums.json（本地保留，不提交仓库）。"""
    ALBUMS_MAP_PATH.write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def generate_unique_slug(used_slugs: set[str], length: int = 5) -> str:
    """生成未冲突的 5 位小写字母+数字随机码。"""
    while True:
        slug = "".join(secrets.choice(SLUG_CHARS) for _ in range(length))
        if slug not in used_slugs:
            used_slugs.add(slug)
            return slug


def resolve_album_title(src_album: Path, out_manifest: Path) -> str:
    """读取相册标题：优先 title.txt，其次保留旧 manifest.json 中的标题，否则使用默认标题。"""
    title_file = src_album / "title.txt"
    if title_file.is_file():
        for line in title_file.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if text:
                return text

    if out_manifest.is_file():
        try:
            old_data = json.loads(out_manifest.read_text(encoding="utf-8"))
            if isinstance(old_data, dict):
                old_title = str(old_data.get("title", "")).strip()
                if old_title:
                    return old_title
        except Exception:
            pass

    return DEFAULT_TITLE


def sync_album(src_album: Path, slug: str) -> int:
    """同步单个相册目录到 photos/<slug>/，返回导出的图片数量。"""
    out_album = OUT_DIR / slug
    out_manifest = out_album / "manifest.json"
    out_album.mkdir(parents=True, exist_ok=True)

    # 逐个清理旧的输出图片，避免目录递归删除
    for old_file in out_album.iterdir():
        if old_file.is_file() and old_file.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            old_file.unlink()

    src_files = sorted(
        p for p in src_album.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )

    photo_urls: list[str] = []
    for idx, src_path in enumerate(src_files, start=1):
        out_name = f"{idx:02d}.jpg"
        out_path = out_album / out_name
        with Image.open(src_path) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            w, h = img.size
            if max(w, h) > MAX_LONG_EDGE:
                img.thumbnail((MAX_LONG_EDGE, MAX_LONG_EDGE), Image.Resampling.LANCZOS)
            img.save(out_path, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        photo_urls.append(f"./photos/{slug}/{out_name}")

    title = resolve_album_title(src_album, out_manifest)
    manifest_data = {
        "title": title,
        "photos": photo_urls,
    }
    out_manifest.write_text(
        json.dumps(manifest_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"本地目录 my_photos/{src_album.name} -> 线上相册 ?album={slug} (共 {len(photo_urls)} 张)")
    return len(photo_urls)


def sync_all_albums() -> int:
    """扫描 my_photos/ 下全部非隐藏子目录并同步。"""
    SRC_DIR.mkdir(exist_ok=True)
    OUT_DIR.mkdir(exist_ok=True)

    mapping = load_albums_map()
    used_slugs = set(mapping.values())
    map_changed = False

    album_dirs = sorted(
        p for p in SRC_DIR.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )
    if not album_dirs:
        print("提示：my_photos/ 下没有相册子目录，请先放入以相册命名的文件夹。")
        return 0

    total = 0
    for album_dir in album_dirs:
        slug = mapping.get(album_dir.name)
        if not slug:
            slug = generate_unique_slug(used_slugs)
            mapping[album_dir.name] = slug
            map_changed = True
        total += sync_album(album_dir, slug)

    if map_changed or not ALBUMS_MAP_PATH.exists():
        save_albums_map(mapping)
    return total


def git_push_photos() -> None:
    """将 photos/ 变更提交并推送到当前远端仓库。"""
    subprocess.run(["git", "add", "-A", "photos/"], cwd=BASE_DIR, check=True)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=BASE_DIR)
    if diff.returncode == 0:
        print("photos/ 没有新增或修改，无需推送。")
        return
    subprocess.run(["git", "commit", "-m", "Update photos"], cwd=BASE_DIR, check=True)
    subprocess.run(["git", "push"], cwd=BASE_DIR, check=True)
    print("已推送到 GitHub 私有仓库，Cloudflare Pages 将在 1 分钟左右自动更新生效。")


def main() -> None:
    parser = argparse.ArgumentParser(description="按相册目录压缩并同步圣诞树展示照片")
    parser.add_argument("--push", action="store_true", help="同步后自动 git commit 并 push")
    args = parser.parse_args()

    sync_all_albums()
    if args.push:
        git_push_photos()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"执行失败: {exc}", file=sys.stderr)
        sys.exit(1)
