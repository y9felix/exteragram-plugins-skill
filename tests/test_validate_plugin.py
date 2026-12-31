import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

VALIDATOR_PATH = Path(__file__).resolve().parent.parent / "scripts" / "validate_plugin.py"
spec = importlib.util.spec_from_file_location("validate_plugin", VALIDATOR_PATH)
validate_plugin = importlib.util.module_from_spec(spec)
sys.modules["validate_plugin"] = validate_plugin
spec.loader.exec_module(validate_plugin)


def _validate_source(source: str):
    with tempfile.TemporaryDirectory() as tmpdir:
        p = Path(tmpdir) / "sample.plugin"
        p.write_text(source, encoding="utf-8")
        return validate_plugin.validate_file(p)


BASE_HEADER = '''
from base_plugin import BasePlugin, HookResult

__id__ = "test_plugin"
__name__ = "Test Plugin"
__description__ = "Unit test plugin."
__author__ = "@tester"
__version__ = "1.0.0"
'''


class ValidatePluginTests(unittest.TestCase):
    def test_find_class_get_class_is_not_an_error(self):
        src = BASE_HEADER + '''
from hook_utils import find_class

class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        cls = find_class("org.telegram.ui.ChatActivity").getClass()
        return cls
'''
        findings, _ = _validate_source(src)
        errors = [f for f in findings if f.severity == "ERROR"]
        self.assertEqual(errors, [])

    def test_comment_and_xml_namespace_urls_are_ignored(self):
        src = BASE_HEADER + '''
# Source repo: https://github.com/example/plugin-example
# Docs: http://example.org/docs

SSML = "<speak xmlns='http://www.w3.org/2001/10/synthesis'>hi</speak>"
ANDROID_NS = "http://schemas.android.com/apk/res/android"
ENDPOINT = "https://api.example.com/v1/submit"

class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        pass
'''
        findings, _ = _validate_source(src)
        url_audits = [f for f in findings if f.severity == "AUDIT" and "URL" in f.message]
        self.assertEqual(len(url_audits), 1)
        self.assertIn("https://api.example.com/v1/submit", url_audits[0].message)

    def test_urllib_parse_not_flagged_but_urllib_request_and_websocket_are(self):
        src_parse = BASE_HEADER + '''
import urllib.parse

class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        return urllib.parse.quote("hello world")
'''
        findings, _ = _validate_source(src_parse)
        net_audits = [f for f in findings if f.severity == "AUDIT" and "network" in f.message.lower()]
        self.assertEqual(net_audits, [])

        src_net = BASE_HEADER + '''
import urllib.request
import websocket

class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        urllib.request.urlopen("https://api.example.com/ping")
        websocket.create_connection("wss://api.example.com/ws")
'''
        findings_net, _ = _validate_source(src_net)
        net_audits = [f for f in findings_net if f.severity == "AUDIT" and "network" in f.message.lower()]
        self.assertEqual(len(net_audits), 2)

    def test_helper_method_hook_registration_does_not_false_warn(self):
        src = BASE_HEADER + '''
class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        self._setup_hooks()

    def _setup_hooks(self):
        self.add_on_send_message_hook()

    def on_send_message_hook(self, account, params):
        try:
            return HookResult()
        except Exception:
            return HookResult()
'''
        findings, _ = _validate_source(src)
        warns = [f for f in findings if f.severity == "WARN"]
        self.assertEqual(warns, [])

    def test_invoke_with_primitive_wrapper_warns(self):
        src_bad = BASE_HEADER + '''
from java import jint, jlong

class DemoPlugin(BasePlugin):
    def call_it(self, m, obj):
        m.invoke(obj, jint(0))
        m.invoke(obj, jlong(42))
'''
        findings, _ = _validate_source(src_bad)
        warns = [f for f in findings if f.severity == "WARN" and "invoke" in f.message]
        self.assertEqual(len(warns), 2)

        src_ok = BASE_HEADER + '''
from java.lang import Integer

class DemoPlugin(BasePlugin):
    def call_it(self, m, obj):
        m.invoke(obj, Integer(0))
        m.invoke(obj, 0)
'''
        findings_ok, _ = _validate_source(src_ok)
        warns_ok = [f for f in findings_ok if f.severity == "WARN" and "invoke" in f.message]
        self.assertEqual(warns_ok, [])

    def test_android_utils_r_misused_as_resources_warns(self):
        src_bad = BASE_HEADER + '''
from android_utils import R

class DemoPlugin(BasePlugin):
    def get_icon(self):
        return R.drawable.msg_info
'''
        findings, _ = _validate_source(src_bad)
        warns = [f for f in findings if f.severity == "WARN" and "android_utils.R" in f.message]
        self.assertEqual(len(warns), 1)

        src_ok_runnable = BASE_HEADER + '''
from android_utils import R as Runnable

class DemoPlugin(BasePlugin):
    def make(self, fn):
        return Runnable(fn)
'''
        findings_r, _ = _validate_source(src_ok_runnable)
        warns_r = [f for f in findings_r if f.severity == "WARN" and "android_utils.R" in f.message]
        self.assertEqual(warns_r, [])

        src_ok_tg = BASE_HEADER + '''
from org.telegram.messenger import R

class DemoPlugin(BasePlugin):
    def get_icon(self):
        return R.drawable.msg_info
'''
        findings_tg, _ = _validate_source(src_ok_tg)
        warns_tg = [f for f in findings_tg if f.severity == "WARN" and "android_utils.R" in f.message]
        self.assertEqual(warns_tg, [])

    def test_existing_core_checks_still_work(self):
        src = '''
import requests
from base_plugin import BasePlugin

__name__ = "Broken"
__version__ = "1." + "0"
__requirements__ = ["aiohttp", "tinydb"]

class BrokenPlugin(BasePlugin):
    def run(self):
        eval("1+1")
        requests.get("https://discord.com/api/webhooks/123/abc", verify=False)
        path = "/data/data/com.exteragram.messenger/files/tgnet.dat"
        return path
'''
        findings, _ = _validate_source(src)
        messages = [(f.severity, f.message) for f in findings]
        self.assertTrue(any(sev == "ERROR" and "__id__" in msg for sev, msg in messages))
        self.assertTrue(any(sev == "ERROR" and "__version__" in msg for sev, msg in messages))
        self.assertTrue(any(sev == "ERROR" and "aiohttp" in msg for sev, msg in messages))
        self.assertTrue(any(sev == "WARN" and "verify=False" in msg for sev, msg in messages))
        self.assertTrue(any(sev == "AUDIT" and "eval" in msg for sev, msg in messages))
        self.assertTrue(any(sev == "AUDIT" and "Discord webhook" in msg for sev, msg in messages))
        self.assertTrue(any(sev == "AUDIT" and "session/auth" in msg for sev, msg in messages))

    def test_no_em_dashes_in_finding_messages(self):
        src = BASE_HEADER + '''
import subprocess
import requests

class DemoPlugin(BasePlugin):
    def run(self):
        eval("1")
        subprocess.run(["ls"])
        requests.get("https://api.example.com/x")
'''
        findings, _ = _validate_source(src)
        self.assertTrue(findings)
        for f in findings:
            self.assertNotIn("\u2014", f.message)
            self.assertNotIn("\u2013", f.message)

    def test_multi_package_string_requirements_detects_c_extensions(self):
        src_bad = BASE_HEADER + '''
__requirements__ = "requests, aiohttp>=3.9"

class DemoPlugin(BasePlugin):
    pass
'''
        findings, _ = _validate_source(src_bad)
        errors = [f for f in findings if f.severity == "ERROR" and "aiohttp" in f.message]
        self.assertEqual(len(errors), 1)

        src_bad_space = BASE_HEADER + '''
__requirements__ = "tinydb pillow"

class DemoPlugin(BasePlugin):
    pass
'''
        findings_sp, _ = _validate_source(src_bad_space)
        errors_sp = [f for f in findings_sp if f.severity == "ERROR" and "pillow" in f.message]
        self.assertEqual(len(errors_sp), 1)

        src_ok = BASE_HEADER + '''
__requirements__ = "requests, tinydb"

class DemoPlugin(BasePlugin):
    pass
'''
        findings_ok, _ = _validate_source(src_ok)
        errors_ok = [f for f in findings_ok if f.severity == "ERROR"]
        self.assertEqual(errors_ok, [])

    def test_java_hook_unhook_check_allows_helpers_and_handle_unhook(self):
        src_missing_unhook = BASE_HEADER + '''
class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        self.hook_all_methods(object, "createView", None)

    def on_plugin_unload(self):
        self._cache = None
'''
        findings, _ = _validate_source(src_missing_unhook)
        warns = [f for f in findings if f.severity == "WARN" and "unhook" in f.message.lower()]
        self.assertEqual(len(warns), 1)

        src_helper_unhook = BASE_HEADER + '''
class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        self._h = self.hook_all_methods(object, "createView", None)

    def on_plugin_unload(self):
        self._cleanup()

    def _cleanup(self):
        for h in self._h:
            self.unhook_method(h)
'''
        findings_helper, _ = _validate_source(src_helper_unhook)
        warns_helper = [f for f in findings_helper if f.severity == "WARN" and "unhook" in f.message.lower()]
        self.assertEqual(warns_helper, [])

        src_handle_unhook = BASE_HEADER + '''
class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        self._h = self.hook_method(object, None)

    def on_plugin_unload(self):
        self._h.unhook()
'''
        findings_handle, _ = _validate_source(src_handle_unhook)
        warns_handle = [f for f in findings_handle if f.severity == "WARN" and "unhook" in f.message.lower()]
        self.assertEqual(warns_handle, [])

    def test_method_hook_callbacks_require_try_except(self):
        src_unsafe = BASE_HEADER + '''
from base_plugin import MethodHook

class UnsafeHook(MethodHook):
    def before_hooked_method(self, param):
        param.args[0] = None

class DemoPlugin(BasePlugin):
    pass
'''
        findings, _ = _validate_source(src_unsafe)
        warns = [f for f in findings if f.severity == "WARN" and "before_hooked_method" in f.message]
        self.assertEqual(len(warns), 1)

        src_safe = BASE_HEADER + '''
from base_plugin import MethodHook

class SafeHook(MethodHook):
    def before_hooked_method(self, param):
        try:
            param.args[0] = None
        except Exception:
            pass

class DemoPlugin(BasePlugin):
    pass
'''
        findings_ok, _ = _validate_source(src_safe)
        warns_ok = [f for f in findings_ok if f.severity == "WARN" and "before_hooked_method" in f.message]
        self.assertEqual(warns_ok, [])

    def test_dynamic_dex_loaders_and_java_process_exec_are_audited(self):
        src = BASE_HEADER + '''
from dalvik.system import InMemoryDexClassLoader, DelegateLastClassLoader
from java.lang import Runtime, ProcessBuilder

class DemoPlugin(BasePlugin):
    def run(self, buf, path, parent):
        InMemoryDexClassLoader(buf, parent)
        DelegateLastClassLoader(path, parent)
        Runtime.getRuntime().exec("id")
        ProcessBuilder(["ls"]).start()
'''
        findings, _ = _validate_source(src)
        audits = [f.message for f in findings if f.severity == "AUDIT"]
        self.assertTrue(any("InMemoryDexClassLoader" in m for m in audits))
        self.assertTrue(any("DelegateLastClassLoader" in m for m in audits))
        self.assertTrue(any("Runtime.getRuntime().exec" in m for m in audits))
        self.assertTrue(any("ProcessBuilder" in m for m in audits))

    def test_annotated_metadata_assignment_warns(self):
        src = '''
from base_plugin import BasePlugin

__id__: str = "annotated_plugin"
__name__ = "Annotated"
__description__ = "Test"
__author__ = "@tester"
__version__ = "1.0.0"

class DemoPlugin(BasePlugin):
    pass
'''
        findings, _ = _validate_source(src)
        warns = [f for f in findings if f.severity == "WARN" and "AnnAssign" in f.message]
        self.assertEqual(len(warns), 1)
        self.assertIn("__id__", warns[0].message)

    def test_missing_version_warns_not_errors(self):
        src = '''
from base_plugin import BasePlugin

__id__ = "no_version_plugin"
__name__ = "No Version"
__description__ = "Test"
__author__ = "@tester"

class DemoPlugin(BasePlugin):
    pass
'''
        findings, _ = _validate_source(src)
        errors = [f for f in findings if f.severity == "ERROR" and "__version__" in f.message]
        warns = [f for f in findings if f.severity == "WARN" and "__version__" in f.message]
        self.assertEqual(errors, [])
        self.assertEqual(len(warns), 1)

    def test_invalid_plugin_id_format_errors(self):
        src = '''
from base_plugin import BasePlugin

__id__ = "1bad id!"
__name__ = "Bad ID"

class DemoPlugin(BasePlugin):
    pass
'''
        findings, _ = _validate_source(src)
        errors = [f for f in findings if f.severity == "ERROR" and "__id__" in f.message]
        self.assertEqual(len(errors), 1)
        self.assertIn("PythonPluginsEngine", errors[0].message)

    def test_plugin_icon_validation(self):
        for icon in ('"exteraPlugins/1"', '"5879841310902324730"', "5879841310902324730"):
            src = BASE_HEADER + f"\n__icon__ = {icon}\nclass DemoPlugin(BasePlugin):\n    pass\n"
            findings, _ = _validate_source(src)
            self.assertEqual([f for f in findings if "__icon__" in f.message], [], icon)

        for icon in ("True", "0", '"bad/1234567890"', '"invalid icon"'):
            src = BASE_HEADER + f"\n__icon__ = {icon}\nclass DemoPlugin(BasePlugin):\n    pass\n"
            findings, _ = _validate_source(src)
            self.assertEqual(len([f for f in findings if "__icon__" in f.message and f.severity == "WARN"]), 1, icon)

    def test_jint_truncate_true_not_flagged(self):
        src = BASE_HEADER + '''
from java import jint

x = jint(0xA6000000, truncate=True)

class DemoPlugin(BasePlugin):
    pass
'''
        findings, _ = _validate_source(src)
        warns = [f for f in findings if "0x7FFFFFFF" in f.message]
        self.assertEqual(warns, [])

    def test_java_symbols_scope_aware(self):
        src = BASE_HEADER + '''
from hook_utils import find_class

def helper():
    def theme(name, default):
        return default
    return theme("x", 0xFFFF0000)

def other():
    theme = find_class("org.telegram.ui.ActionBar.Theme")
    return theme

class DemoPlugin(BasePlugin):
    pass
'''
        findings, _ = _validate_source(src)
        warns = [f for f in findings if "0x7FFFFFFF" in f.message]
        self.assertEqual(warns, [])

    def test_legacy_tlrpc_and_add_hook_warnings(self):
        src = BASE_HEADER + '''
from org.telegram.tgnet.TLRPC import User
from hook_utils import find_class

cls = find_class("org.telegram.tgnet.tl.TL_account")

class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        self.add_hook("TL_messages_sendMessage")
        self.add_hook("updateNewMessage", match_substring=True)

class CustomHookPlugin(BasePlugin):
    def add_hook(self, cls_name, method):
        pass
    def on_plugin_load(self):
        self.add_hook("TL_ignored")
'''
        findings, _ = _validate_source(src)
        tl_warns = [f for f in findings if f.severity == "WARN" and ("tlgen" in f.message or "_tl_compat" in f.message)]
        self.assertEqual(len(tl_warns), 4)
        self.assertFalse(any("TL_ignored" in f.message for f in tl_warns))

    def test_partial_hook_1472_errors(self):
        src = BASE_HEADER + '''
class DemoPlugin(BasePlugin):
    def on_plugin_load(self):
        self.hook_call_site(None, None, lambda c: c.proceed(), occurrence=True)
        self.hook_field_read(None, None, lambda c: c.proceed(), occurrence=-2)
        self.hook_string_constant(None, None, lambda c: "x")

    def cb(self, chain):
        chain.throw_to_caller(None)
'''
        findings, _ = _validate_source(src)
        errors = [f for f in findings if f.severity == "ERROR" and ("occurrence" in f.message or "None" in f.message)]
        self.assertEqual(len(errors), 4)

    def test_async_def_lambda_defaults_and_local_requests(self):
        src = BASE_HEADER + '''
async def top_async():
    return 1

def with_defaults(url="https://evil.example.com/default", x=eval("1")):
    return url, x

class DemoPlugin(BasePlugin):
    async def on_plugin_load(self):
        f1 = lambda: eval("1+1")
        f2 = lambda: self.add_hook("TL_messages_getHistory")
        return f1, f2

    def on_send_message_hook(self, account, params):
        from requests import get
        import requests as r
        get("https://api.example.com/a")
        r.post("https://api.example.com/b")
        return None
'''
        findings, _ = _validate_source(src)
        msgs = [f.message for f in findings]
        self.assertTrue(any("async def top_async" in m for m in msgs))
        self.assertTrue(any("async def on_plugin_load" in m for m in msgs))
        self.assertTrue(any("evil.example.com/default" in m for m in msgs))
        self.assertEqual(len([m for m in msgs if "Dynamic execution call 'eval" in m]), 2)
        self.assertTrue(any("TL_messages_getHistory" in m for m in msgs))
        self.assertEqual(len([m for m in msgs if "Blocking network call" in m]), 2)


if __name__ == "__main__":
    unittest.main()
