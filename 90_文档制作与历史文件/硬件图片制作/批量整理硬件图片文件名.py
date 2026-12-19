from pathlib import Path
import re

image_dir = Path(__file__).resolve().parents[2] / "03_硬件资料与开发指南/硬件部件高清图片"
renames = {}

for source in image_dir.iterdir():
    if not source.is_file():
        continue
    new_name = re.sub(r"^\d+_", "", source.name)
    new_name = re.sub(r"_[^_]*图(\.[^.]+)$", r"\1", new_name)
    if new_name != source.name:
        renames[source] = image_dir / new_name

targets = list(renames.values())
if len(targets) != len(set(targets)):
    raise RuntimeError("多个文件将重命名为同一文件名，已停止。")

for source, target in renames.items():
    if target.exists():
        raise FileExistsError(f"目标文件已存在，禁止覆盖：{target}")

for source, target in renames.items():
    source.rename(target)

for reference_name in ("manifest.json", "图片清单与来源.md"):
    reference_file = image_dir / reference_name
    if not reference_file.is_file():
        continue
    text = reference_file.read_text(encoding="utf-8")
    for source, target in renames.items():
        text = text.replace(source.name, target.name)
    reference_file.write_text(text, encoding="utf-8")

for source, target in renames.items():
    print(f"{source.name} -> {target.name}")
