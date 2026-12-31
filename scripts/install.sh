#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dest_dir="${1:-$HOME/.gemini/config/skills/exteragram-plugins}"
skill_name="$(basename "$dest_dir")"

mkdir -p "$dest_dir/scripts"
rm -rf "$dest_dir/references" "$dest_dir/scripts/tests" "$dest_dir/scripts/__pycache__"
cp -a "$repo_dir/references" "$dest_dir/references"
find "$dest_dir/references" -name "__pycache__" -type d -exec rm -rf {} +

cp -a "$repo_dir/scripts/validate_plugin.py" "$dest_dir/scripts/validate_plugin.py"
cp -a "$repo_dir/scripts/package_elyx.py" "$dest_dir/scripts/package_elyx.py"
cp -a "$repo_dir/scripts/java_index.py" "$dest_dir/scripts/java_index.py"

python3 - "$repo_dir/SKILL.md" "$dest_dir/SKILL.md" "$skill_name" "$dest_dir/scripts" <<'EOF'
import sys
from pathlib import Path

src, dst, skill_name, scripts_dir = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
txt = src.read_text(encoding="utf-8")
txt = txt.replace("name: plugins\n", f"name: {skill_name}\n", 1)
txt = txt.replace("python3 scripts/validate_plugin.py", f"python3 {scripts_dir}/validate_plugin.py")
txt = txt.replace("python3 scripts/package_elyx.py", f"python3 {scripts_dir}/package_elyx.py")
dst.write_text(txt, encoding="utf-8")
EOF
