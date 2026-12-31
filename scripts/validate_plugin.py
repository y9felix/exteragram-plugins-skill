#!/usr/bin/env python3
"""Static validator and responsibility auditor for exteraGram .plugin and .elyx plugins.

Checks for single-file .plugin / .py files:
  1. Python 3.11 syntax (ast.parse)
  2. Static AST literal metadata (__id__, __name__, __version__, etc.)
  3. Pure-Python __requirements__ (flags known C-extension packages)
  4. exteraGram SDK & Chaquopy runtime traps:
     - Unregistered event hooks (ERROR when on_plugin_load is defined without
       add_hook / add_on_send_message_hook; WARN otherwise)
     - Blocking requests.* calls directly inside hooks (ignores nested workers)
     - async def definitions in synchronous Chaquopy plugins
     - >0x7FFFFFFF integer literals passed to Java-looking calls
     - Event hooks that can exit without returning a HookResult
     - Missing on_plugin_unload cleanup and try/except fail-open guards
     - Primitive wrappers passed to Method.invoke and android_utils.R misuse
  5. Security and responsibility audit (eval/exec, DEX loaders, subprocess,
     hardcoded URLs, sensitive Telegram auth strings, external network calls)

Checks for .elyx / .eaf archives and unpacked Elyx directories:
  1. refmap (.yml/.yaml/.json) and metainfo (.yml/.yaml/.json) schemas
  2. elyxcore validation rules (id and requires regex, main entry point,
     explicit assets/ and wheels/ zip directory entries, strings parsing)
  3. Bundled wheel path traversal and non-pure-Python wheel tag checks
  4. Opaque binary artifact audits (.pyc without source, .dex, .so, encryption)
  5. Shared Python AST validation across all .py sources inside the plugin

Exit codes:
  0 -> No ERROR findings (WARN/AUDIT items may still be present for review)
  1 -> One or more ERROR findings or unreadable target
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None

REQUIRED_METADATA = ("__id__", "__name__")
RECOMMENDED_METADATA = ("__version__", "__description__", "__author__")
PLUGIN_ID_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]{1,31}$")
PLUGIN_ICON_STICKER_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*/\d{1,9}$")
PLUGIN_ICON_EMOJI_RE = re.compile(r"^\d{1,19}$")
ALL_STATIC_METADATA = {
    "__id__",
    "__name__",
    "__description__",
    "__author__",
    "__version__",
    "__category__",
    "__icon__",
    "__min_version__",
    "__app_version__",
    "__sdk_version__",
    "__requirements__",
}

C_EXTENSION_PACKAGES = {
    "numpy",
    "pandas",
    "scipy",
    "cryptography",
    "opencv-python",
    "opencv-python-headless",
    "cv2",
    "pillow",
    "pil",
    "lxml",
    "torch",
    "tensorflow",
    "scikit-learn",
    "sklearn",
    "aiohttp",
    "pydantic-core",
    "uvloop",
    "pynacl",
    "bcrypt",
    "grpcio",
    "protobuf",
    "cffi",
}

EVENT_HOOK_METHODS: Dict[str, Tuple[str, ...]] = {
    "on_send_message_hook": ("add_on_send_message_hook", "add_hook"),
    "pre_request_hook": ("add_hook",),
    "post_request_hook": ("add_hook",),
    "on_update_hook": ("add_hook",),
    "on_updates_hook": ("add_hook",),
}
ALL_HOOK_CALLBACK_NAMES = set(EVENT_HOOK_METHODS) | {"on_app_event"}

SENSITIVE_PATTERNS = [
    (re.compile(r"tgnet\.dat|userconfing\.xml|auth_key|session_string", re.I), "References Telegram session/auth storage"),
    (re.compile(r"\bbot\d{6,}:[A-Za-z0-9_-]{20,}\b"), "Possible hardcoded Telegram Bot API token"),
    (re.compile(r"discord(?:app)?\.com/api/webhooks/", re.I), "Contains Discord webhook URL"),
]

URL_PATTERN = re.compile(r"https?://[^\s'\"`<>)]+", re.I)
XML_NAMESPACE_HOSTS = {
    "www.w3.org",
    "w3.org",
    "schemas.android.com",
    "schemas.xmlsoap.org",
    "ns.adobe.com",
}
PRIMITIVE_WRAPPERS = {
    "jint",
    "jlong",
    "jboolean",
    "jbyte",
    "jshort",
    "jfloat",
    "jdouble",
    "jchar",
}
METHOD_HOOK_BASES = {"MethodHook", "MethodReplacement"}
METHOD_HOOK_CALLBACKS = {"before_hooked_method", "after_hooked_method", "replace_hooked_method"}
RESOURCE_ACQUIRE_LEAVES = {
    "hook_method",
    "hook_all_methods",
    "hook_all_constructors",
    "hook_call_site",
    "hook_field_read",
    "hook_field_write",
    "hook_string_constant",
    "hook_return_value",
    "add_menu_item",
    "SimpleSettingFactory",
}
JAVA_HOOK_ACQUIRE_LEAVES = {
    "hook_method",
    "hook_all_methods",
    "hook_all_constructors",
    "hook_call_site",
    "hook_field_read",
    "hook_field_write",
    "hook_string_constant",
    "hook_return_value",
}
JAVA_UNHOOK_LEAVES = {"unhook_method", "unhook_all_methods", "unhook_partial", "unhook"}
DEX_CLASS_LOADERS = {
    "DexClassLoader",
    "InMemoryDexClassLoader",
    "DelegateLastClassLoader",
    "PathClassLoader",
}
REQ_SPEC_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_.-]*(?:\[[^\]]+\])?"
    r"(?:\s*(?:===|==|!=|<=|>=|~=|<>|<|>)\s*[^\s,;]+"
    r"(?:\s*,\s*(?:===|==|!=|<=|>=|~=|<>|<|>)\s*[^\s,;]+)*)?"
)
ANDROID_R_NAMESPACES = {
    "drawable",
    "id",
    "raw",
    "string",
    "layout",
    "color",
    "dimen",
    "attr",
    "style",
    "anim",
    "mipmap",
    "xml",
    "plurals",
}

JAVA_IMPORT_ROOTS = {
    "android",
    "androidx",
    "com",
    "dalvik",
    "de",
    "java",
    "javax",
    "org",
}
PYTHON_BUILTIN_OR_SAFE_CALLS = {
    "abs",
    "bin",
    "bool",
    "bytearray",
    "bytes",
    "chr",
    "divmod",
    "float",
    "format",
    "hex",
    "int",
    "len",
    "log",
    "max",
    "min",
    "oct",
    "ord",
    "pow",
    "print",
    "range",
    "repr",
    "round",
    "str",
    "sum",
}
LONG_SAFE_CALL_LEAVES = {
    "Long",
    "jlong",
    "getChat",
    "getUser",
    "getInputPeer",
    "getDialog",
    "getEncryptedChat",
    "getMessage",
    "getHistory",
    "putLong",
    "getLong",
    "setLong",
    "sleep",
    "postDelayed",
    "send_text",
    "send_message",
    "send_photo",
    "send_document",
    "send_video",
    "send_audio",
    "run_on_queue",
    "run_on_ui_thread",
}
LONG_SAFE_FULL_CALLS = {
    "Long",
    "jlong",
    "java.lang.Long",
    "Long.valueOf",
    "java.lang.Long.valueOf",
    "Long.toString",
    "Long.toHexString",
    "Long.compare",
    "Long.hashCode",
    "Thread.sleep",
    "time.sleep",
}

JAVA_INT_MAX = 0x7FFFFFFF

# Elyx constants matching elyxcore/_plugin.py (SDK 1.4.7.2)
ELYX_REFMAP_FILES = ("refmap.yaml", "refmap.yml", "refmap.json")
ELYX_METAINFO_FILES = ("metainfo.yaml", "metainfo.yml", "metainfo.json")
ELYX_ALLOWED_METAINFO = {
    "name",
    "description",
    "version",
    "icon",
    "id",
    "author",
    "min_version",
    "app_version",
    "sdk_version",
    "requires",
    "requirements",
    "category",
}
ELYX_ID_RE = re.compile(r"^[a-zA-Z0-9_]{2,32}$")
ELYX_REQUIRES_KEY_RE = re.compile(r"^[a-zA-Z0-9_]{2,32}(?:\s*\(\d+(?:\.\d+)*\))?$")
ELYX_IGNORED_DIRS = {"__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".venv", "venv"}
OPAQUE_BINARY_SUFFIXES = (".dex", ".dex.gz", ".so")


@dataclass
class Finding:
    severity: str  # ERROR, WARN, AUDIT
    line: int
    message: str
    file: str = ""


def is_static_literal(node: ast.AST) -> bool:
    """Verify an AST value is statically evaluable without runtime code."""
    try:
        ast.literal_eval(node)
        return True
    except Exception:
        return False


def get_call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        parts = [func.attr]
        cur = func.value
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def normalize_pkg_name(spec: str) -> str:
    return re.split(r"[<>=!~;\[\s,]", spec.strip(), maxsplit=1)[0].lower()


def iter_requirement_specs(val: object) -> List[str]:
    raw_items = [val] if isinstance(val, str) else (val if isinstance(val, list) else [])
    specs: List[str] = []
    for item in raw_items:
        if isinstance(item, str):
            specs.extend(REQ_SPEC_PATTERN.findall(item))
    return specs


def _iter_direct_nodes(stmts: Iterable[ast.stmt]) -> Iterable[ast.AST]:
    """Yield AST nodes within a function body without entering nested scopes."""
    stack: List[ast.AST] = list(stmts)
    while stack:
        node = stack.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                continue
            stack.append(child)


def _iter_child_scopes(stmts: Iterable[ast.stmt]) -> Iterable[ast.AST]:
    stack: List[ast.AST] = list(stmts)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            yield node
            continue
        for child in ast.iter_child_nodes(node):
            stack.append(child)


def _is_none_return(node: ast.Return) -> bool:
    if node.value is None:
        return True
    return isinstance(node.value, ast.Constant) and node.value.value is None


def _contains_break_in_current_loop(stmts: Iterable[ast.stmt]) -> bool:
    """Check whether a loop body contains a break belonging to that loop."""
    stack: List[ast.AST] = list(stmts)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Break):
            return True
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.For, ast.AsyncFor, ast.While, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            stack.append(child)
    return False


def _stmt_list_always_exits(stmts: List[ast.stmt]) -> bool:
    """Conservatively check if every normal path exits via return or raise."""
    for stmt in stmts:
        if _stmt_always_exits(stmt):
            return True
    return False


def _stmt_always_exits(stmt: ast.stmt) -> bool:
    if isinstance(stmt, (ast.Return, ast.Raise)):
        return True
    if isinstance(stmt, ast.If):
        return bool(stmt.orelse) and _stmt_list_always_exits(stmt.body) and _stmt_list_always_exits(stmt.orelse)
    if isinstance(stmt, (ast.With, ast.AsyncWith)):
        return _stmt_list_always_exits(stmt.body)
    if isinstance(stmt, ast.Try) or (hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar)):
        if stmt.finalbody and _stmt_list_always_exits(stmt.finalbody):
            return True
        normal_exits = _stmt_list_always_exits(stmt.body) or (bool(stmt.orelse) and _stmt_list_always_exits(stmt.orelse))
        handlers_exit = all(_stmt_list_always_exits(h.body) for h in stmt.handlers) if stmt.handlers else True
        return normal_exits and handlers_exit
    if isinstance(stmt, ast.While):
        if (
            isinstance(stmt.test, ast.Constant)
            and stmt.test.value is True
            and not _contains_break_in_current_loop(stmt.body)
        ):
            return True
        return False
    if hasattr(ast, "Match") and isinstance(stmt, ast.Match):
        has_irrefutable = any(
            isinstance(c.pattern, ast.MatchAs) and c.pattern.pattern is None and c.guard is None
            for c in stmt.cases
        )
        return has_irrefutable and all(_stmt_list_always_exits(c.body) for c in stmt.cases)
    return False


def _is_camel_case_java_method(name: str) -> bool:
    return bool(name) and name[0].islower() and any(ch.isupper() for ch in name[1:]) and "_" not in name


def _is_java_like_call(call: ast.Call, cname: str, java_symbols: Set[str]) -> bool:
    if not cname:
        return False
    leaf = cname.rsplit(".", 1)[-1]
    root = cname.split(".", 1)[0]
    if cname in LONG_SAFE_FULL_CALLS or leaf in LONG_SAFE_CALL_LEAVES:
        return False
    if cname in PYTHON_BUILTIN_OR_SAFE_CALLS or leaf in PYTHON_BUILTIN_OR_SAFE_CALLS:
        return False
    if root in java_symbols:
        return True
    if isinstance(call.func, ast.Attribute) and _is_camel_case_java_method(call.func.attr):
        return True
    if leaf == "jint":
        return True
    return False


def _extract_large_int_literal(expr: ast.AST) -> Optional[int]:
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.UAdd):
        expr = expr.operand
    if isinstance(expr, ast.Constant) and type(expr.value) is int and expr.value > JAVA_INT_MAX:
        return expr.value
    return None


def _is_valid_plugin_icon(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, int):
        return val > 0 and len(str(val)) <= 19
    if isinstance(val, str):
        s = val.strip()
        if "/" in s:
            return bool(PLUGIN_ICON_STICKER_RE.match(s))
        if PLUGIN_ICON_EMOJI_RE.match(s):
            return int(s) > 0
    return False


def _jint_has_truncate_true(call: ast.Call) -> bool:
    leaf = get_call_name(call).rsplit(".", 1)[-1]
    if leaf not in {"jint", "jlong"}:
        return False
    for kw in call.keywords:
        if kw.arg == "truncate" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
            return True
    return False


def validate_source(
    source: str,
    filename: str = "<string>",
    *,
    require_metadata: bool = True,
    require_base_plugin: bool = True,
    base_plugin_severity: str = "WARN",
    rel_path: str = "",
) -> Tuple[List[Finding], Dict[str, object]]:
    findings: List[Finding] = []
    metadata: Dict[str, object] = {}

    def add_finding(severity: str, line: int, message: str) -> None:
        findings.append(Finding(severity=severity, line=line, message=message, file=rel_path))

    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        add_finding("ERROR", exc.lineno or 0, f"Python syntax error: {exc.msg}")
        return findings, metadata

    # 1. Inspect top-level metadata assignments
    for node in tree.body:
        targets: List[Tuple[str, ast.AST]] = []
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in ALL_STATIC_METADATA:
                    targets.append((t.id, node.value))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id in ALL_STATIC_METADATA and node.value is not None:
                add_finding(
                    "WARN",
                    node.lineno,
                    f"Metadata '{node.target.id}' uses a type annotation (AnnAssign); metadata_parser.py only parses plain unannotated assignments.",
                )
                targets.append((node.target.id, node.value))

        for name, val_node in targets:
            if not is_static_literal(val_node):
                add_finding(
                    "ERROR",
                    node.lineno,
                    f"Metadata '{name}' must be a static literal (loader parses via AST).",
                )
            else:
                val = ast.literal_eval(val_node)
                metadata[name] = val
                if name == "__id__" and (not isinstance(val, str) or not PLUGIN_ID_RE.match(val)):
                    add_finding(
                        "ERROR",
                        node.lineno,
                        f"Metadata '__id__' value {val!r} must match ^[a-zA-Z][a-zA-Z0-9_-]{{1,31}}$ (PythonPluginsEngine).",
                    )
                if name == "__icon__" and not _is_valid_plugin_icon(val):
                    add_finding(
                        "WARN",
                        node.lineno,
                        f"Metadata '__icon__' value {val!r} does not match PluginIcon.kt (sticker 'pack/index' with 1-9 digits, or custom emoji ID > 0 with 1-19 digits).",
                    )
                if name == "__requirements__":
                    for req in iter_requirement_specs(val):
                        pkg = normalize_pkg_name(req)
                        if pkg in C_EXTENSION_PACKAGES:
                            add_finding(
                                "ERROR",
                                node.lineno,
                                f"__requirements__ includes C-extension package '{req}' (only pure-Python wheels work on Chaquopy).",
                            )

    if require_metadata:
        for req_key in REQUIRED_METADATA:
            if req_key not in metadata:
                add_finding("ERROR", 1, f"Missing required top-level metadata constant: {req_key}")
        for rec_key in RECOMMENDED_METADATA:
            if rec_key not in metadata:
                add_finding("WARN", 1, f"Missing recommended metadata constant: {rec_key}")

    # 2. Inspect BasePlugin subclasses & lifecycle hygiene
    plugin_classes: List[ast.ClassDef] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            base_names = {
                b.id if isinstance(b, ast.Name) else (b.attr if isinstance(b, ast.Attribute) else "")
                for b in node.bases
            }
            if "BasePlugin" in base_names:
                plugin_classes.append(node)

    if require_base_plugin and not plugin_classes:
        add_finding(
            base_plugin_severity,
            1,
            "No top-level class directly inheriting from BasePlugin found.",
        )

    hook_functions: List[Tuple[str, ast.FunctionDef]] = []

    for cls in plugin_classes:
        methods: Dict[str, ast.FunctionDef] = {
            n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)
        }
        load_fn = methods.get("on_plugin_load")
        unload_fn = methods.get("on_plugin_unload")

        cls_calls: Set[str] = set()
        for sub in ast.walk(cls):
            if isinstance(sub, ast.Call):
                cls_calls.add(get_call_name(sub))

        # Check explicit hook registration, try/except fail-open guard, and HookResult return paths
        for hook_method, accepted_regs in EVENT_HOOK_METHODS.items():
            if hook_method in methods:
                fn = methods[hook_method]
                hook_functions.append((hook_method, fn))

                if not any(reg in c for c in cls_calls for reg in accepted_regs):
                    severity = "ERROR" if load_fn is not None else "WARN"
                    reg_desc = " or ".join(f"'{r}(...)'" for r in accepted_regs)
                    add_finding(
                        severity,
                        fn.lineno,
                        f"Defines '{hook_method}' without calling {reg_desc} in class.",
                    )

                has_try = any(isinstance(stmt, ast.Try) for stmt in fn.body)
                if not has_try:
                    add_finding(
                        "WARN",
                        fn.lineno,
                        f"Hook '{hook_method}' lacks a top-level try/except fail-open guard.",
                    )

                for direct_node in _iter_direct_nodes(fn.body):
                    if isinstance(direct_node, ast.Return) and _is_none_return(direct_node):
                        add_finding(
                            "WARN",
                            direct_node.lineno,
                            f"Event hook '{hook_method}' returns None instead of a HookResult.",
                        )

                if not _stmt_list_always_exits(fn.body):
                    add_finding(
                        "WARN",
                        fn.lineno,
                        f"Event hook '{hook_method}' can exit without returning a HookResult.",
                    )

        if "on_app_event" in methods:
            hook_functions.append(("on_app_event", methods["on_app_event"]))

        # Check resource acquisition vs on_plugin_unload cleanup
        acquires_resources: List[Tuple[int, str]] = []
        acquires_java_hooks: List[Tuple[int, str]] = []
        for sub in ast.walk(cls):
            if isinstance(sub, ast.Call):
                cname = get_call_name(sub)
                leaf = cname.rsplit(".", 1)[-1]
                if leaf in RESOURCE_ACQUIRE_LEAVES:
                    acquires_resources.append((sub.lineno, cname))
                if leaf in JAVA_HOOK_ACQUIRE_LEAVES:
                    acquires_java_hooks.append((sub.lineno, cname))

        if acquires_resources and unload_fn is None:
            line, cname = acquires_resources[0]
            add_finding(
                "WARN",
                line,
                f"Acquires hook/menu/factory ('{cname}') without implementing 'on_plugin_unload' cleanup.",
            )
        elif acquires_java_hooks and unload_fn is not None:
            cls_call_leaves = {c.rsplit(".", 1)[-1] for c in cls_calls if c}
            if not (cls_call_leaves & JAVA_UNHOOK_LEAVES):
                line, cname = acquires_java_hooks[0]
                add_finding(
                    "WARN",
                    line,
                    f"Acquires Java hook ('{cname}') without calling 'unhook_method', 'unhook_all_methods', 'unhook_partial', or 'unhook()' in class.",
                )

    # 2b. Check MethodHook / MethodReplacement callbacks for fail-open guards and blocking calls
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            base_names = {
                b.id if isinstance(b, ast.Name) else (b.attr if isinstance(b, ast.Attribute) else "")
                for b in node.bases
            }
            if base_names & METHOD_HOOK_BASES:
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name in METHOD_HOOK_CALLBACKS:
                        hook_functions.append((f"{node.name}.{item.name}", item))
                        if not any(isinstance(stmt, ast.Try) for stmt in item.body):
                            add_finding(
                                "WARN",
                                item.lineno,
                                f"Hook callback '{item.name}' in '{node.name}' lacks a top-level try/except fail-open guard.",
                            )

    # 2c. Collect module-level and scope-local import aliases & Java symbols
    module_java_symbols: Set[str] = set()
    requests_module_aliases: Set[str] = {"requests"}
    requests_fn_aliases: Set[str] = set()
    requests_callable_names = {"get", "post", "put", "delete", "patch", "head", "options", "request", "Session"}
    classes_overriding_add_hook: Set[str] = set()

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "add_hook":
                    classes_overriding_add_hook.add(node.name)

    def _collect_scope_symbols(stmts: List[ast.stmt]) -> Tuple[Set[str], Set[str], Set[str]]:
        j_syms: Set[str] = set()
        au_r: Set[str] = set()
        tg_r: Set[str] = set()
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            for n in _iter_direct_nodes([stmt]):
                if isinstance(n, ast.Import):
                    for alias in n.names:
                        root = alias.name.split(".")[0]
                        if root in JAVA_IMPORT_ROOTS:
                            j_syms.add(alias.asname or root)
                        if alias.name == "requests":
                            requests_module_aliases.add(alias.asname or "requests")
                        if alias.name.startswith("org.telegram.tgnet.TLRPC") or alias.name.startswith("org.telegram.tgnet.tl."):
                            add_finding(
                                "WARN",
                                n.lineno,
                                f"Imports legacy TL class '{alias.name}': many TL types moved to org.telegram.tlgen.* in exteraGram 13.5.0 (aliased by _tl_compat).",
                            )
                elif isinstance(n, ast.ImportFrom) and n.module:
                    root = n.module.split(".")[0]
                    if root in JAVA_IMPORT_ROOTS:
                        for alias in n.names:
                            j_syms.add(alias.asname or alias.name)
                    if n.module == "org.telegram.tgnet.TLRPC" or n.module.startswith("org.telegram.tgnet.TLRPC.") or n.module.startswith("org.telegram.tgnet.tl."):
                        add_finding(
                            "WARN",
                            n.lineno,
                            f"Imports from legacy TL module '{n.module}': many TL types moved to org.telegram.tlgen.* in exteraGram 13.5.0 (aliased by _tl_compat).",
                        )
                    if n.module == "requests":
                        for alias in n.names:
                            if alias.name in requests_callable_names:
                                requests_fn_aliases.add(alias.asname or alias.name)
                    elif n.module == "android_utils":
                        for alias in n.names:
                            if alias.name == "R":
                                au_r.add(alias.asname or alias.name)
                    elif n.module == "org.telegram.messenger":
                        for alias in n.names:
                            if alias.name == "R":
                                tg_r.add(alias.asname or alias.name)
                elif isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
                    rhs_leaf = get_call_name(n.value).rsplit(".", 1)[-1]
                    if rhs_leaf in {"find_class", "jclass", "java_class"}:
                        for target in n.targets:
                            if isinstance(target, ast.Name):
                                j_syms.add(target.id)
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and isinstance(n.value, ast.Call):
                    rhs_leaf = get_call_name(n.value).rsplit(".", 1)[-1]
                    if rhs_leaf in {"find_class", "jclass", "java_class"}:
                        j_syms.add(n.target.id)
        return j_syms, au_r, tg_r

    module_java_symbols, module_au_r, module_tg_r = _collect_scope_symbols(tree.body)

    def _expr_stmts(exprs: Iterable[Optional[ast.expr]]) -> List[ast.stmt]:
        return [ast.Expr(value=e) for e in exprs if e is not None]

    def _scope_header_stmts(node: ast.AST) -> List[ast.stmt]:
        exprs: List[Optional[ast.expr]] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            exprs.extend(node.decorator_list)
            exprs.extend(node.args.defaults)
            exprs.extend(node.args.kw_defaults)
            exprs.append(node.returns)
            for arg in (
                list(node.args.posonlyargs)
                + list(node.args.args)
                + list(node.args.kwonlyargs)
                + ([node.args.vararg] if node.args.vararg else [])
                + ([node.args.kwarg] if node.args.kwarg else [])
            ):
                exprs.append(arg.annotation)
        elif isinstance(node, ast.ClassDef):
            exprs.extend(node.decorator_list)
            exprs.extend(node.bases)
            exprs.extend(kw.value for kw in node.keywords)
        elif isinstance(node, ast.Lambda):
            exprs.extend(node.args.defaults)
            exprs.extend(node.args.kw_defaults)
        return _expr_stmts(exprs)

    def _walk_scope(
        stmts: List[ast.stmt],
        parent_j: Set[str],
        parent_au_r: Set[str],
        parent_tg_r: Set[str],
        current_class: str = "",
    ) -> None:
        local_j, local_au_r, local_tg_r = _collect_scope_symbols(stmts)
        j_syms = parent_j | local_j
        au_r = (parent_au_r | local_au_r) - (parent_tg_r | local_tg_r)
        tg_r = parent_tg_r | local_tg_r
        local_defs = {
            s.name for s in stmts if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }
        j_syms = j_syms - local_defs

        direct_stmts = [s for s in stmts if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        for node in _iter_direct_nodes(direct_stmts):
            if isinstance(node, ast.AsyncFunctionDef):
                add_finding(
                    "WARN",
                    node.lineno,
                    f"Uses 'async def {node.name}': exteraGram hooks and callbacks run synchronously without a managed asyncio loop.",
                )

            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                if node.value.id in au_r and node.attr in ANDROID_R_NAMESPACES:
                    add_finding(
                        "WARN",
                        node.lineno,
                        f"Accesses '{node.value.id}.{node.attr}' on android_utils.R (a Java Runnable wrapper); use org.telegram.messenger.R for Android resources.",
                    )

            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                for url in URL_PATTERN.findall(node.value):
                    host_match = re.match(r"^https?://([^/:?#]+)", url, re.I)
                    host = host_match.group(1).lower() if host_match else ""
                    if host in XML_NAMESPACE_HOSTS:
                        continue
                    add_finding("AUDIT", node.lineno, f"Contains hardcoded URL: {url[:100]}")

            if isinstance(node, ast.Call):
                cname = get_call_name(node)
                leaf = cname.rsplit(".", 1)[-1]

                if isinstance(node.func, ast.Attribute) and node.func.attr == "invoke":
                    for arg in node.args:
                        if isinstance(arg, ast.Call):
                            arg_cname = get_call_name(arg)
                            arg_leaf = arg_cname.rsplit(".", 1)[-1]
                            if arg_leaf in PRIMITIVE_WRAPPERS:
                                add_finding(
                                    "WARN",
                                    node.lineno,
                                    f"Passes primitive wrapper '{arg_cname}(...)' to invoke(...): Java Method.invoke expects boxed objects (use java.lang.Integer or Python int).",
                                )

                if _is_java_like_call(node, cname, j_syms) and not _jint_has_truncate_true(node):
                    arg_exprs = list(node.args) + [kw.value for kw in node.keywords]
                    for arg_expr in arg_exprs:
                        large_val = _extract_large_int_literal(arg_expr)
                        if large_val is not None:
                            add_finding(
                                "WARN",
                                getattr(arg_expr, "lineno", node.lineno),
                                f"Integer literal {hex(large_val)} ({large_val}) exceeds signed 32-bit Java int max (0x7FFFFFFF) in '{cname}(...)'; convert to signed 32-bit int (val - 0x100000000) or wrap in java.lang.Long if a long is expected.",
                            )

                if leaf in {"find_class", "jclass", "java_class"} and node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        if first.value.startswith("org.telegram.tgnet.TLRPC") or first.value.startswith("org.telegram.tgnet.tl."):
                            add_finding(
                                "WARN",
                                node.lineno,
                                f"Looks up legacy TL class '{first.value}': many TL types moved to org.telegram.tlgen.* in exteraGram 13.5.0 (aliased by _tl_compat).",
                            )

                if leaf == "add_hook" and current_class not in classes_overriding_add_hook and node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        is_sub = any(
                            kw.arg == "match_substring" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                            for kw in node.keywords
                        )
                        if first.value.startswith("TL_"):
                            add_finding(
                                "WARN",
                                node.lineno,
                                f"Event hook '{first.value}' uses legacy TL name; verify against exteraGram 13.5.0 / _tl_compat deprecation warnings.",
                            )
                        elif is_sub and first.value:
                            add_finding(
                                "WARN",
                                node.lineno,
                                f"Substring event hook '{first.value}' (match_substring=True) may match legacy TL names in exteraGram 13.5.0; verify against _tl_compat.",
                            )

                if leaf in {"hook_call_site", "hook_field_read", "hook_field_write", "hook_string_constant", "hook_return_value"}:
                    for kw in node.keywords:
                        if kw.arg == "occurrence":
                            ov = None
                            if isinstance(kw.value, ast.Constant):
                                ov = kw.value.value
                            elif (
                                isinstance(kw.value, ast.UnaryOp)
                                and isinstance(kw.value.op, ast.USub)
                                and isinstance(kw.value.operand, ast.Constant)
                                and type(kw.value.operand.value) is int
                            ):
                                ov = -kw.value.operand.value
                            if isinstance(ov, bool) or (isinstance(ov, int) and ov < -1):
                                add_finding(
                                    "ERROR",
                                    node.lineno,
                                    f"Partial hook '{leaf}' requires occurrence to be -1 or a non-negative int (not bool), got {ov!r}.",
                                )
                    if leaf == "hook_string_constant":
                        text_node = node.args[1] if len(node.args) >= 2 else None
                        for kw in node.keywords:
                            if kw.arg == "text":
                                text_node = kw.value
                        if isinstance(text_node, ast.Constant) and text_node.value is None:
                            add_finding(
                                "ERROR",
                                node.lineno,
                                "hook_string_constant text cannot be None (SDK 1.4.7.2 returns None).",
                            )

                if leaf == "throw_to_caller" and node.args:
                    if isinstance(node.args[0], ast.Constant) and node.args[0].value is None:
                        add_finding(
                            "ERROR",
                            node.lineno,
                            "PartialChain.throw_to_caller(None) raises TypeError in SDK 1.4.7.2.",
                        )

                if cname in {"eval", "exec", "compile", "__import__"}:
                    add_finding("AUDIT", node.lineno, f"Dynamic execution call '{cname}(...)': inspect carefully.")
                if leaf in DEX_CLASS_LOADERS:
                    add_finding("AUDIT", node.lineno, f"Dynamic DEX class loader '{cname}(...)': inspect opaque bytecode carefully.")
                if cname.startswith(("subprocess.", "os.system", "os.popen")) or leaf == "ProcessBuilder":
                    add_finding("AUDIT", node.lineno, f"Shell/process execution call '{cname}(...)': inspect carefully.")
                if isinstance(node.func, ast.Attribute) and node.func.attr == "exec" and isinstance(node.func.value, ast.Call):
                    if get_call_name(node.func.value).endswith("getRuntime"):
                        add_finding("AUDIT", node.lineno, "Shell/process execution call 'Runtime.getRuntime().exec(...)': inspect carefully.")

                for kw in node.keywords:
                    if kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                        add_finding("WARN", node.lineno, "Disables TLS verification (verify=False).")

                if any(
                    cname.startswith(prefix)
                    for prefix in ("requests.", "urllib.request.", "http.client.", "httpx.", "socket.", "websocket.")
                ):
                    add_finding("AUDIT", node.lineno, f"External network call '{cname}(...)': verify user consent and off-UI-thread execution.")

        for node in _iter_child_scopes(stmts):
            if isinstance(node, ast.AsyncFunctionDef):
                add_finding(
                    "WARN",
                    node.lineno,
                    f"Uses 'async def {node.name}': exteraGram hooks and callbacks run synchronously without a managed asyncio loop.",
                )
            hdr_stmts = _scope_header_stmts(node)
            if hdr_stmts:
                _walk_scope(hdr_stmts, j_syms, au_r, tg_r, current_class=current_class)
            if isinstance(node, ast.Lambda):
                _walk_scope([ast.Expr(value=node.body)], j_syms, au_r, tg_r, current_class=current_class)
            else:
                cls_name = node.name if isinstance(node, ast.ClassDef) else current_class
                _walk_scope(node.body, j_syms, au_r, tg_r, current_class=cls_name)

    # 3. Walk scopes for Java/Chaquopy traps, async def, 13.5.0 checks & security audit signals
    _walk_scope(tree.body, module_java_symbols, module_au_r, module_tg_r)

    # 2d. Blocking requests calls directly inside hooks (after scope walk collects local aliases)
    for hook_label, fn in hook_functions:
        for direct_node in _iter_direct_nodes(fn.body):
            if isinstance(direct_node, ast.Call):
                cname = get_call_name(direct_node)
                root = cname.split(".", 1)[0]
                is_req_call = (
                    ("." in cname and root in requests_module_aliases)
                    or cname in requests_fn_aliases
                )
                if is_req_call:
                    add_finding(
                        "WARN",
                        direct_node.lineno,
                        f"Blocking network call '{cname}(...)' directly inside hook '{hook_label}'; offload via client_utils.run_on_queue(..., PLUGINS_QUEUE).",
                    )

    # 4. Regex scan over raw source for tokens, webhooks, and session strings
    for lineno, line_text in enumerate(source.splitlines(), start=1):
        for pattern, desc in SENSITIVE_PATTERNS:
            if pattern.search(line_text):
                add_finding("AUDIT", lineno, f"{desc}: {line_text.strip()[:100]}")

    return _dedupe_and_sort(findings), metadata


def _dedupe_and_sort(findings: List[Finding]) -> List[Finding]:
    seen = set()
    unique: List[Finding] = []
    for f in findings:
        key = (f.severity, f.file, f.line, f.message)
        if key not in seen:
            seen.add(key)
            unique.append(f)
    unique.sort(key=lambda f: ({"ERROR": 0, "WARN": 1, "AUDIT": 2}[f.severity], f.file, f.line))
    return unique


def validate_file(path: Path) -> Tuple[List[Finding], Dict[str, object]]:
    try:
        source = path.read_text(encoding="utf-8")
    except Exception as exc:
        return [Finding("ERROR", 0, f"Cannot read file: {exc}")], {}
    return validate_source(source, filename=str(path))


# ---------------------------------------------------------------------------
# Elyx (.elyx / .eaf archive and unpacked folder) validation
# ---------------------------------------------------------------------------


def _parse_data_text(text: str, filename: str) -> Any:
    suffix = Path(filename).suffix.lower()
    if suffix == ".json":
        return json.loads(text)
    if suffix in (".yaml", ".yml"):
        if yaml is None:
            raise RuntimeError("PyYAML is required to parse YAML manifests; install python3-yaml or pyyaml.")
        data = yaml.safe_load(text)
        return {} if data is None else data
    raise ValueError(f"Unsupported manifest extension for '{filename}'.")


def _is_unsafe_zip_member(name: str) -> bool:
    norm = name.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return True
    parts = [p for p in norm.split("/") if p]
    return ".." in parts


def _audit_wheel_bytes(whl_name: str, data: bytes, rel_path: str, findings: List[Finding]) -> None:
    if not whl_name.endswith("-none-any.whl"):
        findings.append(
            Finding(
                "WARN",
                0,
                f"Bundled wheel '{whl_name}' is not a pure-Python wheel (-none-any.whl) and may fail on Android/Chaquopy.",
                file=rel_path,
            )
        )
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as wzf:
            for entry in wzf.infolist():
                if _is_unsafe_zip_member(entry.filename):
                    findings.append(
                        Finding(
                            "ERROR",
                            0,
                            f"Path traversal entry '{entry.filename}' inside bundled wheel '{whl_name}'.",
                            file=rel_path,
                        )
                    )
    except Exception as exc:
        findings.append(
            Finding("ERROR", 0, f"Corrupt bundled wheel '{whl_name}': {exc}", file=rel_path)
        )


def _validate_elyx_metainfo(
    metainfo: Dict[str, Any],
    metainfo_file: str,
    findings: List[Finding],
    *,
    via_refmap: bool,
) -> Dict[str, Any]:
    if not isinstance(metainfo, dict) or not metainfo:
        findings.append(Finding("ERROR", 0, "Elyx metainfo is missing or empty.", file=metainfo_file))
        return {}

    normalized: Dict[str, Any] = {}
    for raw_key, val in metainfo.items():
        clean_key = str(raw_key).replace("__", "")
        if clean_key not in ELYX_ALLOWED_METAINFO:
            if via_refmap:
                findings.append(
                    Finding(
                        "WARN",
                        0,
                        f"Metainfo key '{raw_key}' is not in elyxcore ALLOWED_METAINFO and is ignored when loaded via refmap.",
                        file=metainfo_file,
                    )
                )
        else:
            normalized[clean_key] = val

    plugin_id = normalized.get("id")
    plugin_name = normalized.get("name")
    if not isinstance(plugin_id, str) or not plugin_id.strip():
        findings.append(Finding("ERROR", 0, "Metainfo must contain non-empty 'id'.", file=metainfo_file))
    elif not ELYX_ID_RE.match(plugin_id):
        findings.append(
            Finding(
                "ERROR",
                0,
                f"Invalid plugin id '{plugin_id}': must be 2-32 characters containing only letters, numbers, and underscores.",
                file=metainfo_file,
            )
        )

    if not isinstance(plugin_name, str) or not plugin_name.strip():
        findings.append(Finding("ERROR", 0, "Metainfo must contain non-empty 'name'.", file=metainfo_file))

    icon_val = normalized.get("icon")
    if icon_val is not None and not _is_valid_plugin_icon(icon_val):
        findings.append(
            Finding(
                "WARN",
                0,
                f"Metainfo 'icon' value {icon_val!r} does not match PluginIcon.kt (sticker 'pack/index' with 1-9 digits, or custom emoji ID > 0 with 1-19 digits).",
                file=metainfo_file,
            )
        )

    reqs = normalized.get("requirements")
    if reqs:
        req_specs = (
            [r.strip() for r in re.split(r",(?!\s*[<>=!~(])", reqs) if r.strip()]
            if isinstance(reqs, str)
            else iter_requirement_specs(reqs)
        )
        for req in req_specs:
            pkg = normalize_pkg_name(req)
            if pkg in C_EXTENSION_PACKAGES:
                findings.append(
                    Finding(
                        "ERROR",
                        0,
                        f"Metainfo 'requirements' includes C-extension package '{req}' (only pure-Python wheels work on Chaquopy).",
                        file=metainfo_file,
                    )
                )

    requires = normalized.get("requires")
    if requires is not None:
        if not isinstance(requires, dict):
            findings.append(Finding("ERROR", 0, "Metainfo 'requires' must be a mapping of plugin_id to download URL.", file=metainfo_file))
        else:
            for dep_key in requires:
                if not isinstance(dep_key, str) or not ELYX_REQUIRES_KEY_RE.match(dep_key):
                    findings.append(
                        Finding(
                            "ERROR",
                            0,
                            f"Invalid 'requires' entry '{dep_key}': expected 'plugin_id' or 'plugin_id (min_version)' with 2-32 char id.",
                            file=metainfo_file,
                        )
                    )

    return normalized


def _audit_elyx_builder_config(text: str, rel_path: str, findings: List[Finding]) -> None:
    try:
        cfg = _parse_data_text(text, rel_path)
    except Exception:
        return
    if isinstance(cfg, dict):
        obf = cfg.get("obfuscationConfig")
        if isinstance(obf, dict) and any(bool(v) for v in obf.values()):
            findings.append(
                Finding(
                    "AUDIT",
                    0,
                    f"ElyxBuilder config enables obfuscation options: {[k for k, v in obf.items() if v]}.",
                    file=rel_path,
                )
            )


def _validate_elyx_strings(
    strings_entries: List[Tuple[str, str]],
    findings: List[Finding],
) -> None:
    for rel_path, content in strings_entries:
        try:
            data = _parse_data_text(content, rel_path)
            if not isinstance(data, dict):
                findings.append(Finding("ERROR", 0, "Locale strings file must parse to a key/value mapping.", file=rel_path))
        except Exception as exc:
            findings.append(Finding("ERROR", 0, f"Invalid strings file: {exc}", file=rel_path))


def validate_elyx_dir(root: Path) -> Tuple[List[Finding], Dict[str, object]]:
    findings: List[Finding] = []
    if not root.is_dir():
        return [Finding("ERROR", 0, f"Not a directory: {root}")], {}

    if yaml is None and any((root / f).is_file() for f in ("refmap.yaml", "refmap.yml", "metainfo.yaml", "metainfo.yml")):
        return [Finding("ERROR", 0, "PyYAML is required to validate YAML-based Elyx manifests; install python-yaml or pyyaml.")], {}

    # 1. Load refmap if present
    refmap: Dict[str, Any] = {}
    refmap_file = ""
    for candidate in ELYX_REFMAP_FILES:
        p = root / candidate
        if p.is_file():
            refmap_file = candidate
            try:
                parsed = _parse_data_text(p.read_text(encoding="utf-8"), candidate)
                if not isinstance(parsed, dict):
                    findings.append(Finding("ERROR", 0, "refmap must be a key/value mapping.", file=candidate))
                else:
                    refmap = parsed
            except Exception as exc:
                findings.append(Finding("ERROR", 0, f"Failed to parse refmap: {exc}", file=candidate))
            break

    # 2. Load metainfo
    metainfo_raw: Dict[str, Any] = {}
    metainfo_file = ""
    via_refmap = False
    if "metainfo" in refmap and isinstance(refmap["metainfo"], str):
        via_refmap = True
        metainfo_file = refmap["metainfo"]
        mp = root / metainfo_file
        if not mp.is_file():
            findings.append(Finding("ERROR", 0, f"Metainfo file '{metainfo_file}' declared in refmap not found.", file=refmap_file))
        else:
            try:
                metainfo_raw = _parse_data_text(mp.read_text(encoding="utf-8"), metainfo_file)
            except Exception as exc:
                findings.append(Finding("ERROR", 0, f"Failed to parse metainfo: {exc}", file=metainfo_file))
    else:
        for candidate in ELYX_METAINFO_FILES:
            p = root / candidate
            if p.is_file():
                metainfo_file = candidate
                try:
                    metainfo_raw = _parse_data_text(p.read_text(encoding="utf-8"), candidate)
                except Exception as exc:
                    findings.append(Finding("ERROR", 0, f"Failed to parse metainfo: {exc}", file=candidate))
                break

    metadata = _validate_elyx_metainfo(metainfo_raw, metainfo_file or refmap_file or "metainfo", findings, via_refmap=via_refmap)

    # 3. Validate main, assets, strings, wheels paths
    main_rel = refmap.get("main") if isinstance(refmap.get("main"), str) else ("main.py" if (root / "main.py").is_file() else "")
    if not main_rel:
        findings.append(Finding("ERROR", 0, "Main Python entry file not found (declare 'main' in refmap or add main.py).", file=refmap_file))
    else:
        main_rel = main_rel.replace("\\", "/").lstrip("./")
        if not (root / main_rel).is_file():
            findings.append(Finding("ERROR", 0, f"Main file '{main_rel}' not found.", file=refmap_file or main_rel))

    if "assets" in refmap:
        assets_rel = str(refmap["assets"]).strip("/")
        if not (root / assets_rel).is_dir():
            findings.append(Finding("ERROR", 0, f"Assets directory '{assets_rel}' declared in refmap not found.", file=refmap_file))

    if "wheels" in refmap:
        wheels_rel = str(refmap["wheels"]).strip("/")
        wheels_dir = root / wheels_rel
        if not wheels_dir.is_dir():
            findings.append(Finding("ERROR", 0, f"Wheels directory '{wheels_rel}' declared in refmap not found.", file=refmap_file))
        else:
            for whl in sorted(wheels_dir.glob("*.whl")):
                _audit_wheel_bytes(whl.name, whl.read_bytes(), whl.relative_to(root).as_posix(), findings)

    strings_entries: List[Tuple[str, str]] = []
    if "strings" in refmap:
        strings_rel = str(refmap["strings"]).strip("/")
        strings_path = root / strings_rel
        if not strings_path.exists():
            findings.append(Finding("ERROR", 0, f"Strings path '{strings_rel}' declared in refmap not found.", file=refmap_file))
        elif strings_path.is_file():
            strings_entries.append((strings_rel, strings_path.read_text(encoding="utf-8")))
        elif strings_path.is_dir():
            for sf in sorted(strings_path.iterdir()):
                if sf.is_file() and sf.suffix.lower() in (".json", ".yaml", ".yml"):
                    strings_entries.append((sf.relative_to(root).as_posix(), sf.read_text(encoding="utf-8")))
    _validate_elyx_strings(strings_entries, findings)

    # 4. Walk project files for opaque binaries, builder config, and Python AST validation
    all_files: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in ELYX_IGNORED_DIRS)
        for fname in sorted(filenames):
            all_files.append(Path(dirpath) / fname)

    rel_set = {p.relative_to(root).as_posix() for p in all_files}
    for fpath in all_files:
        rel = fpath.relative_to(root).as_posix()
        lower = rel.lower()
        if lower.endswith(OPAQUE_BINARY_SUFFIXES):
            findings.append(Finding("AUDIT", 0, f"Contains opaque binary artifact '{rel}': cannot verify from Python source alone.", file=rel))
        elif lower.endswith(".pyc"):
            matching_py = rel[:-1]
            if matching_py not in rel_set:
                findings.append(Finding("AUDIT", 0, f"Contains compiled bytecode '{rel}' without matching .py source.", file=rel))
        elif rel.endswith(".elyxbuilder/config.yml") or rel.endswith(".elyxbuilder/config.yaml"):
            _audit_elyx_builder_config(fpath.read_text(encoding="utf-8"), rel, findings)
        elif lower.endswith(".py"):
            is_main = rel == main_rel
            try:
                src = fpath.read_text(encoding="utf-8")
            except Exception as exc:
                findings.append(Finding("ERROR", 0, f"Cannot read Python file: {exc}", file=rel))
                continue
            py_findings, _ = validate_source(
                src,
                filename=str(fpath),
                require_metadata=False,
                require_base_plugin=is_main,
                base_plugin_severity="ERROR",
                rel_path=rel,
            )
            findings.extend(py_findings)

    return _dedupe_and_sort(findings), metadata


def validate_elyx_archive(archive_path: Path) -> Tuple[List[Finding], Dict[str, object]]:
    findings: List[Finding] = []
    try:
        zf_ctx = zipfile.ZipFile(archive_path, "r")
    except Exception as exc:
        return [Finding("ERROR", 0, f"Cannot open .elyx archive: {exc}")], {}

    with zf_ctx as zf:
        infos = zf.infolist()
        if not infos:
            return [Finding("ERROR", 0, "Elyx archive is empty.")], {}

        entries: Dict[str, zipfile.ZipInfo] = {}
        encrypted = False
        for info in infos:
            entries[info.filename] = info
            if _is_unsafe_zip_member(info.filename):
                findings.append(Finding("ERROR", 0, f"Unsafe zip member path (path traversal): '{info.filename}'.", file=info.filename))
            if not info.is_dir() and (info.flag_bits & 1):
                encrypted = True

        if encrypted:
            findings.append(Finding("AUDIT", 0, "Archive contains encrypted entries and cannot be statically inspected without a password."))
            return _dedupe_and_sort(findings), {}

        def read_text(name: str) -> str:
            return zf.read(name).decode("utf-8")

        if yaml is None and any(
            name in entries and not entries[name].is_dir()
            for name in ("refmap.yaml", "refmap.yml", "metainfo.yaml", "metainfo.yml")
        ):
            findings.append(Finding("ERROR", 0, "PyYAML is required to validate YAML-based Elyx manifests; install python-yaml or pyyaml."))
            return _dedupe_and_sort(findings), {}

        # 1. Load refmap
        refmap: Dict[str, Any] = {}
        refmap_file = ""
        for candidate in ELYX_REFMAP_FILES:
            if candidate in entries and not entries[candidate].is_dir():
                refmap_file = candidate
                try:
                    parsed = _parse_data_text(read_text(candidate), candidate)
                    if not isinstance(parsed, dict):
                        findings.append(Finding("ERROR", 0, "refmap must be a key/value mapping.", file=candidate))
                    else:
                        refmap = parsed
                except Exception as exc:
                    findings.append(Finding("ERROR", 0, f"Failed to parse refmap: {exc}", file=candidate))
                break

        # 2. Load metainfo
        metainfo_raw: Dict[str, Any] = {}
        metainfo_file = ""
        via_refmap = False
        if "metainfo" in refmap and isinstance(refmap["metainfo"], str):
            via_refmap = True
            metainfo_file = refmap["metainfo"]
            if metainfo_file not in entries or entries[metainfo_file].is_dir():
                findings.append(Finding("ERROR", 0, f"Metainfo file '{metainfo_file}' declared in refmap not found in archive.", file=refmap_file))
            else:
                try:
                    metainfo_raw = _parse_data_text(read_text(metainfo_file), metainfo_file)
                except Exception as exc:
                    findings.append(Finding("ERROR", 0, f"Failed to parse metainfo: {exc}", file=metainfo_file))
        else:
            for candidate in ELYX_METAINFO_FILES:
                if candidate in entries and not entries[candidate].is_dir():
                    metainfo_file = candidate
                    try:
                        metainfo_raw = _parse_data_text(read_text(candidate), candidate)
                    except Exception as exc:
                        findings.append(Finding("ERROR", 0, f"Failed to parse metainfo: {exc}", file=candidate))
                    break

        metadata = _validate_elyx_metainfo(metainfo_raw, metainfo_file or refmap_file or "metainfo", findings, via_refmap=via_refmap)

        # 3. Validate main, assets/, wheels/, strings
        main_rel = refmap.get("main") if isinstance(refmap.get("main"), str) else ("main.py" if "main.py" in entries else "")
        if not main_rel:
            findings.append(Finding("ERROR", 0, "Main Python entry file not found in archive.", file=refmap_file))
        else:
            main_rel = main_rel.replace("\\", "/").lstrip("./")
            if main_rel not in entries or entries[main_rel].is_dir():
                findings.append(Finding("ERROR", 0, f"Main file '{main_rel}' not found in archive.", file=refmap_file or main_rel))

        # elyxcore/_plugin.py checks `structure.assets + "/" in files` and `structure.wheels_path + "/" in files`
        if "assets" in refmap:
            assets_rel = str(refmap["assets"]).strip("/")
            assets_dir_entry = f"{assets_rel}/"
            if assets_dir_entry not in entries:
                findings.append(
                    Finding(
                        "ERROR",
                        0,
                        f"Archive is missing explicit directory entry '{assets_dir_entry}' required by elyxcore validation.",
                        file=refmap_file,
                    )
                )

        if "wheels" in refmap:
            wheels_rel = str(refmap["wheels"]).strip("/")
            wheels_dir_entry = f"{wheels_rel}/"
            if wheels_dir_entry not in entries:
                findings.append(
                    Finding(
                        "ERROR",
                        0,
                        f"Archive is missing explicit directory entry '{wheels_dir_entry}' required by elyxcore validation.",
                        file=refmap_file,
                    )
                )
            for name, info in entries.items():
                if not info.is_dir() and name.startswith(wheels_dir_entry) and name.endswith(".whl"):
                    _audit_wheel_bytes(Path(name).name, zf.read(name), name, findings)

        strings_entries: List[Tuple[str, str]] = []
        if "strings" in refmap:
            strings_rel = str(refmap["strings"]).strip("/")
            prefix = f"{strings_rel}/"
            if strings_rel in entries and not entries[strings_rel].is_dir():
                strings_entries.append((strings_rel, read_text(strings_rel)))
            else:
                matched = [
                    name
                    for name, info in entries.items()
                    if not info.is_dir()
                    and name.startswith(prefix)
                    and "/" not in name[len(prefix):]
                    and Path(name).suffix.lower() in (".json", ".yaml", ".yml")
                ]
                if not matched and prefix not in entries:
                    findings.append(Finding("ERROR", 0, f"Strings path '{strings_rel}' declared in refmap not found in archive.", file=refmap_file))
                for name in sorted(matched):
                    strings_entries.append((name, read_text(name)))
        _validate_elyx_strings(strings_entries, findings)

        # 4. Audit opaque artifacts & run Python AST validator on all .py files
        file_names = {name for name, info in entries.items() if not info.is_dir()}
        for name in sorted(file_names):
            lower = name.lower()
            if lower.endswith(OPAQUE_BINARY_SUFFIXES):
                findings.append(Finding("AUDIT", 0, f"Contains opaque binary artifact '{name}': cannot verify from Python source alone.", file=name))
            elif lower.endswith(".pyc"):
                if name[:-1] not in file_names:
                    findings.append(Finding("AUDIT", 0, f"Contains compiled bytecode '{name}' without matching .py source.", file=name))
            elif name.endswith(".elyxbuilder/config.yml") or name.endswith(".elyxbuilder/config.yaml"):
                _audit_elyx_builder_config(read_text(name), name, findings)
            elif lower.endswith(".py"):
                is_main = name == main_rel
                try:
                    src = read_text(name)
                except Exception as exc:
                    findings.append(Finding("ERROR", 0, f"Cannot decode Python file '{name}': {exc}", file=name))
                    continue
                py_findings, _ = validate_source(
                    src,
                    filename=f"{archive_path}:{name}",
                    require_metadata=False,
                    require_base_plugin=is_main,
                    base_plugin_severity="ERROR",
                    rel_path=name,
                )
                findings.extend(py_findings)

    return _dedupe_and_sort(findings), metadata


def validate_target(path: Path) -> Tuple[List[Finding], Dict[str, object]]:
    path = Path(path)
    if not path.exists():
        return [Finding("ERROR", 0, f"Path does not exist: {path}")], {}
    if path.is_dir():
        return validate_elyx_dir(path)
    if path.suffix.lower() in (".elyx", ".eaf"):
        return validate_elyx_archive(path)
    if path.suffix.lower() not in (".plugin", ".py") and zipfile.is_zipfile(path):
        return validate_elyx_archive(path)
    return validate_file(path)


def _format_metadata_summary(metadata: Dict[str, object]) -> str:
    single_keys = ("__id__", "__name__", "__version__", "__author__")
    elyx_keys = ("id", "name", "version", "author")
    keys = single_keys if any(k in metadata for k in single_keys) else elyx_keys
    return ", ".join(f"{k}={metadata[k]!r}" for k in keys if k in metadata)


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="validate_plugin.py",
        description="Static validator and responsibility auditor for exteraGram .plugin and .elyx plugins.",
    )
    parser.add_argument(
        "targets",
        nargs="+",
        metavar="TARGET",
        help="Path to a .plugin/.py file, .elyx/.eaf archive, or unpacked Elyx directory",
    )
    args = parser.parse_args(argv[1:])

    has_errors = False
    for raw_path in args.targets:
        path = Path(raw_path)
        findings, metadata = validate_target(path)

        print(f"=== {path} ===")
        summary = _format_metadata_summary(metadata)
        if summary:
            print(f"Metadata: {summary}")

        if not findings:
            print("OK: No errors, warnings, or audit flags.")
            continue

        for f in findings:
            if f.file and f.line:
                loc = f"{f.file}:L{f.line}"
            elif f.file:
                loc = f.file
            elif f.line:
                loc = f"L{f.line}"
            else:
                loc = "-"
            print(f"[{f.severity}] ({loc}) {f.message}")
            if f.severity == "ERROR":
                has_errors = True

    return 1 if has_errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
