#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

MOD_WORDS = (
    r"(?:public|protected|private|static|final|abstract|synchronized|"
    r"native|volatile|transient|strictfp|default)"
)
CLASS_START_RE = re.compile(
    rf"^(?:{MOD_WORDS}\s+)*(?:class|interface|enum|@interface)\s+\w+"
)
CLASS_RE = re.compile(
    rf"^\s*((?:{MOD_WORDS}\s+)*)(class|interface|enum|@interface)\s+(\w+)"
    rf"(?:<[^>]*>)?(?:\s+extends\s+([\w.<>,\s]+?))?(?:\s+implements\s+([\w.<>,\s]+?))?\s*\{{"
)
METHOD_RE = re.compile(
    rf"^\s*((?:{MOD_WORDS}\s+)*)([\w<>\[\]?.,\s]+?)\s+(\w+)\s*\(([^)]*)\)"
    rf"(?:\s+throws\s+[\w.,\s]+)?\s*(?:\{{|;)"
)
FIELD_RE = re.compile(
    rf"^\s*((?:{MOD_WORDS}\s+)*)([\w<>\[\]?.,\s]+?)\s+(\w+)(?:\s*=\s*.*)?;"
)
FIELD_INIT_BRACE_RE = re.compile(
    rf"^\s*((?:{MOD_WORDS}\s+)*)([\w<>\[\]?.,\s]+?)\s+(\w+)\s*=\s*"
)
TL_CONSTRUCTOR_RE = re.compile(
    r"public\s+static\s+final\s+int\s+constructor\s*=\s*(0x[0-9a-fA-F]+|-?\d+)\s*;"
)
SKIP_NAMES = {
    "if", "for", "while", "switch", "catch", "try", "return", "new",
    "throw", "else", "synchronized", "case", "do",
}
SKIP_TYPES = {"return", "throw", "package", "import", "break", "continue", "new", "else", "case"}


def strip_comments(src: str) -> str:
    out: list[str] = []
    i = 0
    n = len(src)
    in_str = False
    in_char = False
    while i < n:
        c = src[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
        elif in_char:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(src[i + 1])
                i += 2
                continue
            if c == "'":
                in_char = False
            i += 1
        elif c == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                i += 1
        elif c == "/" and i + 1 < n and src[i + 1] == "*":
            i += 2
            while i + 1 < n and not (src[i] == "*" and src[i + 1] == "/"):
                if src[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
        else:
            if c == '"':
                in_str = True
            elif c == "'":
                in_char = True
            out.append(c)
            i += 1
    return "".join(out)


def clean_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip())


def parse_java(src: str) -> tuple[str, list[dict]]:
    code = strip_comments(src)
    pkg_m = re.search(r"^\s*package\s+([\w.]+)\s*;", code, re.MULTILINE)
    pkg = pkg_m.group(1) if pkg_m else ""
    lines = code.splitlines()

    stack: list[dict] = []
    depth = 0
    types: list[dict] = []
    pending = ""

    for raw in lines:
        line = re.sub(r"@\w+(?:\([^)]*\))?\s*", "", raw).strip()
        if not line:
            continue

        if pending:
            line = f"{pending} {line}"
            pending = ""

        cur_depth = stack[-1]["depth"] if stack else 0

        if stack and depth == cur_depth:
            if CLASS_START_RE.match(line) and "{" not in line and ";" not in line:
                pending = line
                continue
            if (
                not line.startswith(("return ", "throw ", "if ", "for ", "while ", "switch ", "else", "}", "case "))
                and not CLASS_START_RE.match(line)
                and "(" not in line
                and "=" not in line
                and "{" not in line
                and "}" not in line
                and ";" not in line
                and re.match(rf"^(?:{MOD_WORDS}\s+)+[\w<>\[\]?.,\s]+$", line)
            ):
                pending = line
                continue
            if (
                not line.startswith(("return ", "throw ", "if ", "for ", "while ", "switch ", "else", "}", "case "))
                and not CLASS_START_RE.match(line)
                and "(" in line
                and ")" not in line
                and "=" not in line.split("(")[0]
                and line.count("{") == 0
                and ";" not in line
            ):
                pending = line
                continue
            if (
                not line.startswith(("return ", "throw ", "if ", "for ", "while ", "switch ", "else", "}", "case "))
                and not CLASS_START_RE.match(line)
                and "(" in line
                and ")" in line
                and "{" not in line
                and ";" not in line
                and "=" not in line.split("(")[0]
            ):
                pending = line
                continue

        if not stack and CLASS_START_RE.match(line) and "{" not in line and ";" not in line:
            pending = line
            continue

        if stack and depth == cur_depth:
            t = stack[-1]
            if not line.startswith(("return ", "throw ", "if ", "for ", "while ", "switch ", "else", "}", "case ")):
                cm = re.match(
                    rf"^((?:(?:public|protected|private)\s+)*){re.escape(t['name'])}\s*\(([^)]*)\)"
                    rf"(?:\s+throws\s+[\w.,\s]+)?\s*\{{",
                    line,
                )
                if cm:
                    mods = clean_ws(cm.group(1))
                    params = clean_ws(cm.group(2))
                    t["ctors"].append(f"{mods + ' ' if mods else ''}{t['name']}({params})")
                else:
                    mm = METHOD_RE.match(line)
                    if (
                        mm
                        and mm.group(3) not in SKIP_NAMES
                        and "=" not in line.split("(")[0]
                        and mm.group(3) != t["name"]
                    ):
                        mods = clean_ws(mm.group(1))
                        ret = clean_ws(mm.group(2))
                        name = mm.group(3)
                        params = clean_ws(mm.group(4))
                        if ret and ret.split()[0] not in SKIP_TYPES:
                            t["methods"].append(f"{mods + ' ' if mods else ''}{ret} {name}({params})")
                    elif not CLASS_START_RE.match(line):
                        lhs = line.split("=", 1)[0]
                        if "(" not in lhs:
                            fm = FIELD_RE.match(line) or FIELD_INIT_BRACE_RE.match(line)
                            if fm:
                                mods = clean_ws(fm.group(1))
                                ftype = clean_ws(fm.group(2))
                                fname = fm.group(3)
                                if ftype and ftype.split()[0] not in SKIP_TYPES and fname not in SKIP_NAMES:
                                    if "=" in line and "{" in line.split("=", 1)[1]:
                                        t["fields"].append(f"{mods + ' ' if mods else ''}{ftype} {fname}")
                                    elif line.endswith(";"):
                                        t["fields"].append(f"{mods + ' ' if mods else ''}{ftype} {fname}")

        clm = CLASS_RE.match(line)
        if clm and depth == cur_depth:
            kind = clm.group(2)
            name = clm.group(3)
            extends = clean_ws(clm.group(4)) if clm.group(4) else ""
            impl = clean_ws(clm.group(5)) if clm.group(5) else ""
            full_name = "$".join([s["name"] for s in stack] + [name])
            refl = f"{pkg}.{full_name}" if pkg else full_name
            entry = {
                "kind": kind,
                "name": name,
                "full_name": full_name,
                "refl": refl,
                "extends": extends,
                "impl": impl,
                "ctors": [],
                "fields": [],
                "methods": [],
                "depth": depth + 1,
            }
            types.append(entry)
            stack.append(entry)

        depth += line.count("{") - line.count("}")
        while stack and depth < stack[-1]["depth"]:
            stack.pop()

    return pkg, types


def render_class(title: str, rel: str, types: list[dict], ver: str, commit: str) -> str:
    short = commit[:7]
    parts = [
        f"# {title}\n\n",
        f"Generated by `scripts/java_index.py` from exteraGram {ver} (`{short}`, ",
        f"[exteraSquad/exteraGram](https://github.com/exteraSquad/exteraGram/tree/{commit})). ",
        "Names come from source; the release APK can lack some (R8). Before hooking, check with ",
        "`get_method` / `get_field` and fall back if they return `None`. Types are simple names; ",
        "`get_method` needs fully qualified ones (`java.lang.CharSequence`, `org.telegram.tgnet.TLRPC$User`, `int`).\n\n",
        f"Source: [{rel}](https://github.com/exteraSquad/exteraGram/blob/{commit}/TMessagesProj/src/main/java/{rel})\n",
    ]
    for t in types:
        meta = [t["refl"]]
        if t["extends"]:
            meta.append(f"extends {t['extends']}")
        if t["impl"]:
            meta.append(f"implements {t['impl']}")
        parts.append(f"\n## {t['kind']} `{t['full_name']}`\n")
        parts.append(" · ".join(meta) + f"\nReflection name: `{t['refl']}`\n")
        if t["ctors"]:
            parts.append(f"\n**Constructors ({len(t['ctors'])})**\n")
            for c in t["ctors"]:
                parts.append(f"- `{c}`\n")
        if t["fields"]:
            fields = sorted(dict.fromkeys(t["fields"]))
            parts.append(f"\n**Fields ({len(fields)})**\n")
            for f in fields:
                parts.append(f"- `{f}`\n")
        if t["methods"]:
            methods = sorted(dict.fromkeys(t["methods"]))
            parts.append(f"\n**Methods ({len(methods)})**\n")
            for m in methods:
                parts.append(f"- `{m}`\n")
    return "".join(parts)


def parse_tl_file(src: str) -> list[str]:
    code = strip_comments(src)
    lines = code.splitlines()
    entries: list[str] = []
    stack: list[dict] = []
    depth = 0
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        cur_depth = stack[-1]["depth"] if stack else 0
        if stack and depth == cur_depth:
            t = stack[-1]
            cm = TL_CONSTRUCTOR_RE.search(line)
            if cm:
                t["cid"] = cm.group(1)
            elif line.endswith(";") and "(" not in line.split("=", 1)[0]:
                fm = FIELD_RE.match(line)
                if fm and fm.group(3) != "constructor":
                    ftype = clean_ws(fm.group(2))
                    fname = fm.group(3)
                    if ftype.split()[0] not in SKIP_TYPES and "static" not in fm.group(1):
                        t["fields"].append(f"{fname}: {ftype}")
        clm = CLASS_RE.match(line)
        if clm and (len(stack) <= 1) and depth == cur_depth:
            name = clm.group(3)
            extends = clean_ws(clm.group(4)) if clm.group(4) else ""
            if len(stack) == 0 and name.startswith(("TLRPC", "TL_")):
                entry = {"name": name, "extends": extends, "cid": "", "fields": [], "depth": depth + 1, "root": True}
                stack.append(entry)
            elif len(stack) == 1:
                entry = {"name": name, "extends": extends, "cid": "", "fields": [], "depth": depth + 1, "root": False}
                stack.append(entry)
        depth += line.count("{") - line.count("}")
        while stack and depth < stack[-1]["depth"]:
            popped = stack.pop()
            if not popped["root"]:
                head = f"`{popped['name']}`"
                if popped["extends"]:
                    head += f" extends {popped['extends']}"
                if popped["cid"]:
                    head += f" {popped['cid']}"
                if popped["fields"]:
                    head += ": " + ", ".join(popped["fields"][:30])
                entries.append(f"- {head}\n")
    return entries


def render_tlrpc(java_root: Path, ver: str, commit: str) -> str:
    short = commit[:7]
    parts = [
        "# TLRPC\n\n",
        f"> **exteraGram {ver} (`{short}`) note:** Many TL constructors and request methods moved to build-time generated ",
        "`org.telegram.tlgen.*` (`TLGen_*`, `TLMethod_*`) and `org.telegram.tgnet.TLEnumObject`. ",
        "exteraGram keeps `org.telegram.tlgen.**` in `proguard-rules.pro` (`-keep class org.telegram.tlgen.** { *; }`), ",
        "though generated `flags` fields are `private` by default unless declared `public flags` in `.tlgen`. ",
        "SDK `1.4.7.2` installs `extera_utils._tl_compat` at runtime to alias legacy `TLRPC.*` / `org.telegram.tgnet.tl.*` names ",
        "and warn on deprecated event hooks (see upstream `Tools/old_method_names.txt`).\n\n",
        f"Generated by `scripts/java_index.py` from exteraGram {ver} (`{short}`, ",
        f"[exteraSquad/exteraGram](https://github.com/exteraSquad/exteraGram/tree/{commit})).\n",
    ]
    tl_files = [java_root / "org/telegram/tgnet/TLRPC.java"]
    tl_files.extend(sorted((java_root / "org/telegram/tgnet/tl").rglob("*.java")))
    for path in tl_files:
        if not path.exists():
            continue
        rel = path.relative_to(java_root).as_posix()
        fqn = rel[:-5].replace("/", ".")
        entries = parse_tl_file(path.read_text(encoding="utf-8", errors="replace"))
        parts.append(
            f"\n## `{fqn}` ([source](https://github.com/exteraSquad/exteraGram/blob/{commit}/TMessagesProj/src/main/java/{rel}))\n\n"
        )
        parts.extend(entries)
    return "".join(parts)


def update_classes_index_sizes(classes_md: Path, classes_dir: Path) -> None:
    text = classes_md.read_text(encoding="utf-8")

    def _replace(match: re.Match[str]) -> str:
        prefix = match.group(1)
        filename = match.group(2)
        target = classes_dir / filename
        if not target.exists():
            return match.group(0)
        kib = max(1, round(target.stat().st_size / 1024))
        return f"{prefix}{kib} KB |"

    updated = re.sub(
        r"(\|\s*\[`[^`]+`\]\(classes/([^)]+\.md)\)\s*\|[^|]+·\s*)\d+\s*KB\s*\|",
        _replace,
        text,
    )
    classes_md.write_text(updated, encoding="utf-8")


def detect_repo_meta(repo: Path) -> tuple[str, str]:
    commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    ver = "unknown"
    props = repo / "gradle.properties"
    if props.exists():
        m = re.search(r"^APP_VERSION_NAME=(.+)$", props.read_text(encoding="utf-8"), re.MULTILINE)
        if m:
            ver = m.group(1).strip()
    return ver, commit


def main() -> int:
    parser = argparse.ArgumentParser(description="Regenerate references/classes/*.md from an exteraGram checkout.")
    parser.add_argument("repo", type=Path, help="Path to exteraGram repository root")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "references",
        help="Path to skill references/ directory",
    )
    args = parser.parse_args()

    java_root = args.repo / "TMessagesProj/src/main/java"
    classes_dir = args.out / "classes"
    classes_md = args.out / "classes.md"
    ver, commit = detect_repo_meta(args.repo)

    targets: list[tuple[str, Path, str]] = []
    for md in sorted(classes_dir.glob("*.md")):
        if md.name == "TLRPC.md":
            continue
        m = re.search(r"Source: \[([^\]]+)\]", md.read_text(encoding="utf-8"))
        if m:
            targets.append((md.stem, md, m.group(1)))

    for title, md_path, rel in targets:
        java_path = java_root / rel
        if not java_path.exists():
            continue
        _, types = parse_java(java_path.read_text(encoding="utf-8", errors="replace"))
        md_path.write_text(render_class(title, rel, types, ver, commit), encoding="utf-8")

    (classes_dir / "TLRPC.md").write_text(render_tlrpc(java_root, ver, commit), encoding="utf-8")
    update_classes_index_sizes(classes_md, classes_dir)
    print(f"Regenerated {len(targets)} class indexes + TLRPC.md for exteraGram {ver} ({commit[:7]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
