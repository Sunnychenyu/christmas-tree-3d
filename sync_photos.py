"""将 my_photos/ 中的原图压缩摆正后同步到 photos/，并生成 manifest.json。"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageOps

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR / "my_photos"
OUT_DIR = BASE_DIR / "photos"
MANIFEST_PATH = OUT_DIR / "manifest.json"
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_LONG_EDGE = 1024
JPEG_QUALITY = 85


def sync_photos() -> int:
    """清理旧输出图并重新压缩导出 my_photos/ 下的图片，返回导出数量。"""
    SRC_DIR.mkdir(exist_ok=True)
    OUT_DIR.mkdir(exist_ok=True)

    # 逐个清理旧的图片文件，避免使用目录递归删除
    for old_file in OUT_DIR.iterdir():
        if old_file.is_file() and old_file.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            old_file.unlink()

    src_files = sorted(
        p for p in SRC_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )

    manifest: list[str] = []
    for idx, src_path in enumerate(src_files, start=1):
        out_name = f"{idx:02d}.jpg"
        out_path = OUT_DIR / out_name
        with Image.open(src_path) as img:
            # 根据手机 EXIF 方向标签自动摆正，再转为 RGB 兼容透明图/WebP
            img = ImageOps.exif_transpose(img).convert("RGB")
            w, h = img.size
            if max(w, h) > MAX_LONG_EDGE:
                img.thumbnail((MAX_LONG_EDGE, MAX_LONG_EDGE), Image.Resampling.LANCZOS)
            img.save(out_path, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        manifest.append(f"./photos/{out_name}")
        print(f"已处理: {src_path.name} -> photos/{out_name} ({img.size[0]}x{img.size[1]})")

    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"已更新 manifest.json，共 {len(manifest)} 张照片。")
    return len(manifest)


def git_push_photos() -> None:
    """将 photos/ 变更提交并推送到当前远端仓库。"""
    subprocess.run(["git", "add", "photos/"], cwd=BASE_DIR, check=True)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=BASE_DIR)
    if diff.returncode == 0:
        print("photos/ 没有新增或修改，无需推送。")
        return
    subprocess.run(["git", "commit", "-m", "Update photos"], cwd=BASE_DIR, check=True)
    subprocess.run(["git", "push"], cwd=BASE_DIR, check=True)
    print("已推送到 GitHub，等待 1~2 分钟生效即可。")


def main() -> None:
    parser = argparse.ArgumentParser(description="压缩并同步圣诞树展示照片")
    parser.add_argument("--push", action="store_true", help="同步后自动 git commit 并 push")
    args = parser.parse_args()

    count = sync_photos()
    if count == 0:
        print("提示：my_photos/ 目录目前为空，已生成空清单 []。")
    if args.push:
        git_push_photos()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"执行失败: {exc}", file=sys.stderr)
        sys.exit(1)
