"""Tests for exteraGram plugin static validation and .elyx packaging."""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate_plugin  # noqa: E402


def _write_plugin(tmp_path: Path, body: str, name: str = "sample.plugin") -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def _messages(findings, severity: str | None = None):
    return [f.message for f in findings if severity is None or f.severity == severity]


# ---------------------------------------------------------------------------
# 1. Unregistered hook promotion (ERROR when on_plugin_load is defined)
# ---------------------------------------------------------------------------


def test_unregistered_send_message_hook_is_error_when_on_plugin_load_defined(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin, HookResult

__id__ = "unreg_send"
__name__ = "Unregistered Send"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        pass

    def on_send_message_hook(self, account, params):
        try:
            return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    errors = _messages(findings, "ERROR")
    assert any("on_send_message_hook" in m for m in errors), findings


def test_unregistered_tl_hook_is_error_when_on_plugin_load_defined(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin, HookResult

__id__ = "unreg_tl"
__name__ = "Unregistered TL"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        pass

    def pre_request_hook(self, request_name, account, request):
        try:
            return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    errors = _messages(findings, "ERROR")
    assert any("pre_request_hook" in m for m in errors), findings


def test_unregistered_hook_stays_warn_without_on_plugin_load(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin, HookResult

__id__ = "legacy_mixin"
__name__ = "Legacy Mixin"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_send_message_hook(self, account, params):
        try:
            return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    assert not _messages(findings, "ERROR"), findings
    assert any("on_send_message_hook" in m for m in _messages(findings, "WARN")), findings


def test_send_message_hook_registered_via_add_hook_has_no_unregistered_finding(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin, HookResult
from com.exteragram.messenger.plugins import PluginsConstants

__id__ = "reg_send"
__name__ = "Registered Send"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_hook(PluginsConstants.SEND_MESSAGE_HOOK)

    def on_send_message_hook(self, account, params):
        try:
            return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    assert not any("on_send_message_hook" in f.message for f in findings), findings


# ---------------------------------------------------------------------------
# 2. Blocking requests calls inside hooks
# ---------------------------------------------------------------------------


def test_blocking_requests_directly_in_event_hook_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
import requests
from base_plugin import BasePlugin, HookResult

__id__ = "blocking_req"
__name__ = "Blocking Req"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()

    def on_send_message_hook(self, account, params):
        try:
            requests.get("https://example.com/api", timeout=5)
            return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("requests.get" in m and "hook" in m.lower() for m in warns), findings


def test_blocking_requests_directly_in_method_hook_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
import requests
from base_plugin import BasePlugin, MethodHook

__id__ = "blocking_java_hook"
__name__ = "Blocking Java Hook"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyHook(MethodHook):
    def before_hooked_method(self, param):
        try:
            requests.post("https://example.com/ping", timeout=5)
        except Exception:
            pass

class MyPlugin(BasePlugin):
    pass
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("requests.post" in m and "hook" in m.lower() for m in warns), findings


def test_requests_in_nested_worker_inside_hook_does_not_warn_blocking(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
import requests
from base_plugin import BasePlugin, HookResult
from client_utils import run_on_queue, PLUGINS_QUEUE

__id__ = "off_thread_req"
__name__ = "Off Thread Req"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()

    def on_send_message_hook(self, account, params):
        try:
            def _worker():
                requests.get("https://example.com/api", timeout=5)
            run_on_queue(_worker, PLUGINS_QUEUE)
            run_on_queue(lambda: requests.head("https://example.com/ok", timeout=5))
            return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert not any("requests" in m.lower() for m in warns), findings


# ---------------------------------------------------------------------------
# 3. async def definitions
# ---------------------------------------------------------------------------


def test_async_def_in_plugin_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin

__id__ = "async_plugin"
__name__ = "Async Plugin"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    async def fetch(self):
        return 1
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("async def" in m for m in warns), findings


# ---------------------------------------------------------------------------
# 4. >0x7FFFFFFF integer literals passed to Java calls
# ---------------------------------------------------------------------------


def test_large_int_literal_passed_to_java_call_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin
from android.graphics import Paint

__id__ = "argb_overflow"
__name__ = "ARGB Overflow"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def apply_color(self, paint):
        paint.setColor(0xFFFF0000)
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("0x7FFFFFFF" in m or "32-bit" in m for m in warns), findings


def test_large_int_literal_in_long_wrapper_or_python_builtin_does_not_warn(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin
from java.lang import Long
from java import jlong

__id__ = "safe_longs"
__name__ = "Safe Longs"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def lookup(self, mc):
        a = Long(1001234567890)
        b = jlong(0x100000000)
        c = Long.valueOf(1001234567890)
        d = hex(0xFFFFFFFF)
        e = int(0xFFFFFFFF)
        return mc.getChat(a), b, c, d, e
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert not any("0x7FFFFFFF" in m or "32-bit" in m for m in warns), findings


# ---------------------------------------------------------------------------
# 5. Event hooks that can exit without returning HookResult
# ---------------------------------------------------------------------------


def test_event_hook_implicit_fallthrough_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin, HookResult

__id__ = "fallthrough_hook"
__name__ = "Fallthrough Hook"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()

    def on_send_message_hook(self, account, params):
        try:
            if getattr(params, "message", None):
                return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("HookResult" in m and "on_send_message_hook" in m for m in warns), findings


def test_event_hook_bare_return_or_return_none_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin, HookResult

__id__ = "none_return_hook"
__name__ = "None Return Hook"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_hook("TL_messages_sendMessage")

    def pre_request_hook(self, request_name, account, request):
        try:
            if not request:
                return None
            return HookResult()
        except Exception:
            return
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("HookResult" in m and "pre_request_hook" in m for m in warns), findings


def test_event_hook_all_paths_returning_passes(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin, HookResult, HookStrategy

__id__ = "complete_hook"
__name__ = "Complete Hook"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()

    def on_send_message_hook(self, account, params):
        try:
            if getattr(params, "message", "") == ".stop":
                return HookResult(strategy=HookStrategy.CANCEL)
            return self._delegate(params)
        except Exception:
            return HookResult()

    def _delegate(self, params):
        return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert not any("HookResult" in m for m in warns), findings


# ---------------------------------------------------------------------------
# 6. .elyx folder and archive validation in validate_plugin.py
# ---------------------------------------------------------------------------


def _create_sample_elyx_dir(root: Path, *, plugin_id: str = "sample_elyx") -> Path:
    proj = root / plugin_id
    proj.mkdir(parents=True)
    (proj / "refmap.yml").write_text(
        "main: main.py\nmetainfo: metainfo.yml\nassets: assets\nstrings: strings\nwheels: wheels\n",
        encoding="utf-8",
    )
    (proj / "metainfo.yml").write_text(
        f"id: {plugin_id}\n"
        "name: Sample Elyx\n"
        "version: 1.0.0\n"
        "author: '@tester'\n"
        "description: '{desc}'\n"
        "sdk_version: '>=1.4.6.5'\n",
        encoding="utf-8",
    )
    (proj / "main.py").write_text(
        '''
from base_plugin import BasePlugin, HookResult
from helper import greet

class SampleElyxPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()

    def on_send_message_hook(self, account, params):
        try:
            _ = greet()
            return HookResult()
        except Exception:
            return HookResult()
''',
        encoding="utf-8",
    )
    (proj / "helper.py").write_text(
        "def greet():\n    return 'hi'\n",
        encoding="utf-8",
    )
    (proj / "assets").mkdir()
    (proj / "assets" / "logo.txt").write_text("logo", encoding="utf-8")
    (proj / "strings").mkdir()
    (proj / "strings" / "strings_en.yml").write_text("desc: Sample description\n", encoding="utf-8")
    (proj / "wheels").mkdir()
    return proj


def test_valid_elyx_folder_passes_without_single_file_metadata_errors(tmp_path: Path):
    proj = _create_sample_elyx_dir(tmp_path)
    findings, metadata = validate_plugin.validate_target(proj)
    assert not _messages(findings, "ERROR"), findings
    assert not _messages(findings, "WARN"), findings
    assert metadata.get("id") == "sample_elyx"


def test_elyx_archive_missing_explicit_dir_entry_errors(tmp_path: Path):
    proj = _create_sample_elyx_dir(tmp_path)
    archive = tmp_path / "broken.elyx"
    with zipfile.ZipFile(archive, "w") as zf:
        # Write files WITHOUT explicit 'assets/' or 'wheels/' directory entries
        for file_path in sorted(proj.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(proj).as_posix())

    findings, _ = validate_plugin.validate_target(archive)
    errors = _messages(findings, "ERROR")
    assert any("assets/" in m for m in errors), findings
    assert any("wheels/" in m for m in errors), findings


def test_elyx_invalid_id_and_requires_and_c_ext_errors(tmp_path: Path):
    proj = _create_sample_elyx_dir(tmp_path, plugin_id="bad_meta")
    (proj / "metainfo.yml").write_text(
        "id: bad-id!\n"
        "name: Bad Meta\n"
        "version: 1.0.0\n"
        "requirements: 'numpy>=1.0'\n"
        "requires:\n"
        "  'bad-dep!': 'https://example.com/dep'\n",
        encoding="utf-8",
    )
    findings, _ = validate_plugin.validate_target(proj)
    errors = _messages(findings, "ERROR")
    assert any("id" in m.lower() and "2-32" in m for m in errors), findings
    assert any("requires" in m.lower() for m in errors), findings
    assert any("numpy" in m.lower() for m in errors), findings


def test_elyx_opaque_binaries_and_bad_wheel_flagged(tmp_path: Path):
    proj = _create_sample_elyx_dir(tmp_path, plugin_id="bin_audit")
    (proj / "assets" / "engine.dex").write_bytes(b"dex\n035\x00")
    (proj / "orphan.pyc").write_bytes(b"\x00\x00\x00\x00")
    bad_whl = proj / "wheels" / "demo-1.0-cp311-cp311-linux_x86_64.whl"
    with zipfile.ZipFile(bad_whl, "w") as wzf:
        wzf.writestr("../escape.py", "x = 1\n")

    findings, _ = validate_plugin.validate_target(proj)
    audits = _messages(findings, "AUDIT")
    warns = _messages(findings, "WARN")
    errors = _messages(findings, "ERROR")
    assert any("engine.dex" in m for m in audits), findings
    assert any("orphan.pyc" in m for m in audits), findings
    assert any("pure-python" in m.lower() or "wheel" in m.lower() for m in warns), findings
    assert any("traversal" in m.lower() for m in errors), findings


def test_elyx_missing_base_plugin_in_main_errors(tmp_path: Path):
    proj = _create_sample_elyx_dir(tmp_path, plugin_id="no_base")
    (proj / "main.py").write_text("x = 1\n", encoding="utf-8")
    findings, _ = validate_plugin.validate_target(proj)
    errors = _messages(findings, "ERROR")
    assert any("BasePlugin" in m for m in errors), findings


def test_elyx_json_manifests_nested_layout_passes(tmp_path: Path):
    proj = tmp_path / "nested_proj"
    (proj / "pkg" / "src").mkdir(parents=True)
    (proj / "pkg" / "res").mkdir(parents=True)
    (proj / "refmap.json").write_text(
        '{"main": "pkg/src/main.py", "metainfo": "pkg/meta.yml", "assets": "pkg/res"}',
        encoding="utf-8",
    )
    (proj / "pkg" / "meta.yml").write_text(
        "id: nested_elyx\nname: Nested Elyx\nversion: 1.0.0\nauthor: '@tester'\ndescription: Ok\n",
        encoding="utf-8",
    )
    (proj / "pkg" / "src" / "main.py").write_text(
        "from base_plugin import BasePlugin\nclass NestedPlugin(BasePlugin):\n    pass\n",
        encoding="utf-8",
    )
    findings, meta = validate_plugin.validate_target(proj)
    assert not _messages(findings, "ERROR"), findings
    assert meta.get("id") == "nested_elyx"


# ---------------------------------------------------------------------------
# 7. package_elyx.py archive builder
# ---------------------------------------------------------------------------


def test_package_elyx_builds_valid_archive_and_strips_junk(tmp_path: Path):
    import package_elyx

    proj = _create_sample_elyx_dir(tmp_path, plugin_id="pack_demo")
    (proj / "__pycache__").mkdir()
    (proj / "__pycache__" / "main.cpython-311.pyc").write_bytes(b"junk")
    (proj / ".DS_Store").write_bytes(b"junk")

    out_archive = tmp_path / "pack_demo.elyx"
    exit_code = package_elyx.main([str(proj), "-o", str(out_archive)])
    assert exit_code == 0
    assert out_archive.is_file()

    with zipfile.ZipFile(out_archive, "r") as zf:
        names = set(zf.namelist())
        assert "assets/" in names
        assert "wheels/" in names
        assert "strings/" in names
        assert "main.py" in names
        assert not any("__pycache__" in n or ".DS_Store" in n for n in names)

    findings, meta = validate_plugin.validate_target(out_archive)
    assert not _messages(findings, "ERROR"), findings
    assert not _messages(findings, "WARN"), findings
    assert meta.get("id") == "pack_demo"


def test_package_elyx_refuses_invalid_project(tmp_path: Path):
    import package_elyx

    proj = _create_sample_elyx_dir(tmp_path, plugin_id="invalid_pack")
    (proj / "main.py").unlink()
    out_archive = tmp_path / "invalid_pack.elyx"
    exit_code = package_elyx.main([str(proj), "-o", str(out_archive)])
    assert exit_code != 0
    assert not out_archive.exists()


# ---------------------------------------------------------------------------
# 8. Edge cases (from-imports, find_class symbols, encrypted .elyx, CLI)
# ---------------------------------------------------------------------------


def test_blocking_from_requests_import_inside_hook_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from requests import get as http_get
from base_plugin import BasePlugin, HookResult

__id__ = "from_req"
__name__ = "From Req"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_on_send_message_hook()

    def on_send_message_hook(self, account, params):
        try:
            http_get("https://example.com/x", timeout=5)
            return HookResult()
        except Exception:
            return HookResult()
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("http_get" in m and "hook" in m.lower() for m in warns), findings


def test_large_int_literal_on_find_class_java_symbol_warns(tmp_path: Path):
    plugin = _write_plugin(
        tmp_path,
        '''
from base_plugin import BasePlugin
from hook_utils import find_class

__id__ = "find_cls_int"
__name__ = "Find Class Int"
__version__ = "1.0.0"
__description__ = "Test"
__author__ = "@tester"

class MyPlugin(BasePlugin):
    def check(self):
        Color = find_class("android.graphics.Color")
        return Color.alpha(0xFFFF0000)
''',
    )
    findings, _ = validate_plugin.validate_file(plugin)
    warns = _messages(findings, "WARN")
    assert any("0x7FFFFFFF" in m for m in warns), findings


def test_elyx_cli_main_validates_archive_and_prints_metadata(tmp_path: Path, capsys):
    import package_elyx

    proj = _create_sample_elyx_dir(tmp_path, plugin_id="cli_elyx")
    out_archive = tmp_path / "cli_elyx.elyx"
    assert package_elyx.main([str(proj), "-o", str(out_archive)]) == 0
    capsys.readouterr()

    exit_code = validate_plugin.main(["validate_plugin.py", str(out_archive)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "id='cli_elyx'" in out
    assert "OK:" in out


def test_elyx_encrypted_archive_emits_audit_without_crashing(tmp_path: Path):
    archive = tmp_path / "locked.elyx"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("main.py", b"encrypted-bytes")
    # Set bit 0 (encrypted) in both local file header and central directory header
    raw = bytearray(archive.read_bytes())
    local_idx = raw.index(b"PK\x03\x04")
    raw[local_idx + 6] |= 1
    cd_idx = raw.index(b"PK\x01\x02")
    raw[cd_idx + 8] |= 1
    archive.write_bytes(bytes(raw))

    findings, _ = validate_plugin.validate_target(archive)
    assert not _messages(findings, "ERROR"), findings
    assert any("encrypted" in m.lower() for m in _messages(findings, "AUDIT")), findings

