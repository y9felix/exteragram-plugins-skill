---
name: plugins
description: Use when building, inspecting, auditing, modifying, debugging, or packaging exteraGram Python plugins (.plugin or .elyx), or when hitting Chaquopy, Xposed, partial hook, BasePlugin, IntentsManager, or Telegram Java class errors.
---

# exteraGram plugin engineering

## Runtime baseline

Target these defaults unless an existing plugin declares an older version constraint:
- **Python runtime.** Python 3.11 on Chaquopy v16.
- **exteraGram app.** Version `>=12.5.1` is required to avoid safe mode. Use `>=12.6.4` (build `66999`) for `IntentsManager`, `>=12.10.6` for newer UI and blur APIs, `>=13.1.1` for newer MainTabs and Material 3 hooks, and `>=13.5.0` (build `7494`) for `org.telegram.tlgen`, custom emoji `__icon__` IDs, `Selector(dialog=True)`, `DispatchQueue2`, and the in-app Debug Console. Partial hooks (`hook_call_site` and siblings) require a build that ships `com.exteragram.hook.ExteraHook` and `PluginsController.addPartialHook`.
- **Plugin SDK.** Version `1.4.7.2` (existing corpus plugins commonly target `>=1.4.3.3` through `1.4.7.2`).

---

## Workflow A: Modifying, auditing, and improving an existing plugin

Most tasks build on or fix an existing `.plugin` file, `.elyx` archive, or unpacked Elyx folder. Preserve working behavior while improving stability and clarity.

### 1. Inspect and audit first
Run the validator on the existing target before editing:
```bash
python3 scripts/validate_plugin.py <path/to/plugin.plugin|plugin.elyx|elyx_dir>
```
`ERROR`, `WARN`, and `AUDIT` lines are diagnostic signals to locate real bugs and security risks. Read the full source and summarize:
- **Metadata.** `__id__`, `__name__`, `__version__`, `__author__`, `__min_version__` or `__app_version__`, `__sdk_version__`, and `__requirements__` (or `metainfo.yml` / `refmap.yml` for `.elyx`).
- **Architecture.** Registered event hooks, Java or partial hooks (`hook_method`, `hook_all_methods`, `hook_call_site`), `IntentsManager` handlers, menu items, background queues or threads, and setting keys.
- **Security and privacy audit.** Check for undisclosed behavior (see *Responsible plugin engineering* and `references/security-and-audit.md`). Stop and warn the user if the plugin contains obfuscated code, hidden network exfiltration, session or auth access, unverified `.dex` or `.pyc` payloads, or spam behavior.

### 2. Preserve compatibility
- **Keep `__id__` unchanged** unless the user asks to fork the plugin. Renaming creates a duplicate entry and orphans saved settings.
- **Keep existing setting keys and types stable.** If you migrate a key, read the old key as a fallback before returning a default.
- **Respect the plugin's declared version floor.** Do not call 1.4.6.5-only APIs (`IntentsManager`, `hook_call_site`, `AccountClient`, `hook_utils.get_method`) or 1.4.7.2 / 13.5.0-only APIs (`Selector(dialog=True)`, `DispatchQueue2`, custom emoji `__icon__`) in a plugin targeting an older `__min_version__` or `__sdk_version__` without guarding the import or updating the version requirement and telling the user.
- **Preserve author attribution.** Keep the original `__author__` intact and append edits cleanly when needed.
- **Bump `__version__`** monotonically when delivering functional changes or fixes unless the user asks to keep the current version.

### 3. Verify symbols, make surgical edits, and re-validate
- **Verify before hooking or calling.** Before touching Telegram/Android Java classes, grep `references/classes/<Class>.md` (indexed in `references/classes.md`, exteraGram `13.5.0`) for exact members and nested `Outer$Inner` names, and null-check `get_method` / `get_field` against R8 optimization. Note that in `13.5.0` many TL classes and request methods moved to build-time generated `org.telegram.tlgen.*` (`TLGen_*`, `TLMethod_*`), with `extera_utils._tl_compat` aliasing legacy `TLRPC.*` names at runtime. For SDK or host behavior, grep `references/exteragram-sdk/pysdk/` or `references/exteragram-sdk/java/com/exteragram/messenger/plugins/`.
- Keep a single-file `.plugin` as a single self-contained file unless the user asks to convert it to `.elyx`.
- Change only what the request needs and leave unrelated working hooks untouched.
- Re-run `validate_plugin.py` on the modified `.plugin`, `.elyx`, or unpacked Elyx directory.
- When packaging an unpacked Elyx project into `.elyx`, run:
  ```bash
  python3 scripts/package_elyx.py <path/to/elyx_dir> -o <output.elyx>
  ```

---

## Workflow B: Building a new plugin

1. **Choose the lightest hook layer.** Prefer `BasePlugin` event hooks (`on_send_message_hook`, `pre_request_hook`, `on_update_hook`), `add_intent_hook`, and `MenuItemData` over Xposed Java hooks whenever the SDK supports the task.
2. **Verify target APIs first.** Look up Telegram/Android classes in `references/classes.md` -> `references/classes/<Class>.md` and verify exact SDK contracts in `references/exteragram-sdk/pysdk/` (or `java/com/exteragram/messenger/plugins/`) before writing hook code.
3. **Declare static metadata.** For single-file `.plugin` files, put `__id__`, `__name__`, `__description__`, `__author__`, `__version__`, and optional `__min_version__`, `__app_version__`, `__sdk_version__`, `__icon__`, `__category__`, and `__requirements__` as plain unannotated top-level assignments (not `x: str = ...`). For multi-file `.elyx` plugins, declare `refmap.yml` and `metainfo.yml`.
4. **Wire clean lifecycle and settings.** Register hooks, intent handlers, and menu items in `on_plugin_load(self)`, undo acquired resources in `on_plugin_unload(self)`, and expose user options in `create_settings(self)`.
5. **Validate before delivering.** Run `python3 scripts/validate_plugin.py <target>` and resolve `ERROR` findings while reviewing every `WARN` and `AUDIT` line.

---

## Responsible plugin engineering

exteraGram plugins execute inside the user's personal Telegram account with access to messages, contacts, and Android APIs. Follow these rules on every plugin:

1. **Audit incoming code.** Flag `eval`, `exec`, `compile`, obfuscated or base64 payloads, `subprocess` or `os.system`, undocumented HTTP or WebSocket endpoints, attempts to read Telegram auth or session files, opaque `.dex`/`.pyc`/`.so` binaries, or silent message forwarding and auto-joining before making changes.
2. **Privacy and network transparency.** Never transmit chat content, user IDs, phone numbers, or metadata to third-party servers unless the user explicitly asks for that feature. Any external API call must satisfy all four rules:
   - Make it opt-in or clearly toggled in plugin settings.
   - Use user-supplied credentials or API keys rather than hardcoded private keys.
   - Disclose what data leaves the device in the plugin description or setting subtext.
   - Exclude hidden telemetry or analytics.
3. **Telegram account safety.** Never build mass-messaging, raid or spam loops, unsolicited auto-DMs, silent channel auto-joining, or rapid scraping loops. Enforce conservative rate limits on automated Telegram API calls and stop on `FLOOD_WAIT` errors.
4. **Fail-open hook stability.** Wrap event hooks (`on_send_message_hook`, `pre_request_hook`, and siblings), partial hooks, and Xposed `MethodHook` callbacks in `try/except Exception as e:` blocks that log via `android_utils.log(...)` or `self.log(...)` and return safely (`HookResult()`, `chain.proceed()`, or original behavior). A plugin error must never block sending messages or push exteraGram into safe mode.
5. **Clean unload and resource hygiene.** Pair every resource acquired in `on_plugin_load` with cleanup in `on_plugin_unload`:
   - Unhook Xposed hooks (`self.unhook_method(...)` or `self.unhook_all_methods()`) and partial hooks (`self.unhook_partial(...)`).
   - Remove added menu items (`self.remove_menu_item(...)`) and intent hooks (`self.remove_intent_hook(...)`, though `BasePlugin._cleanup` also calls `unhandle()` on registered intent hooks on unload).
   - Cancel timers, check `self.stop_event`, stop background threads, and close connections.
   - Release custom `SimpleSettingFactory` and `@java_subclass` instances (`release()` / `jrelease()`).
6. **Ethical boundaries.** Refuse requests for stealth spying or keylogging, session or token theft, account takeover, harassment or spam automation, or disguised malicious behavior.

---

## Technical guardrails

Load the matching file in `references/` before writing non-trivial code in that domain:

1. **Static AST metadata for `.plugin` files.** Keep `__id__`, `__name__`, `__description__`, `__author__`, `__version__`, `__icon__` (`"pack/index"` or custom emoji ID string/int on `>=13.5.0`), `__category__`, `__min_version__`, `__app_version__`, `__sdk_version__`, and `__requirements__` as plain top-level `ast.Assign` literals (unannotated; `metadata_parser.py` ignores `AnnAssign` like `__id__: str = ...`).
2. **Explicit hook registration.** Defining `on_send_message_hook` or any TL event hook does nothing until registered via `self.add_on_send_message_hook()` or `self.add_hook(...)` in `on_plugin_load(self)`.
3. **Guaranteed `HookResult` returns and null-safe params.** Every exit path of an event hook must return a `HookResult` explicitly, never `None` or implicit fallthrough. Guard `getattr(params, "message", None)` and optional TL fields before reading or mutating. On `MessageObject`, read `message.messageOwner.message` before `message.messageText` because media messages store placeholders like `"Photo"` in `messageText`. Return one of:
   - Unchanged: `return HookResult()`
   - Mutated: `return HookResult(strategy=HookStrategy.MODIFY, params=params)`
   - Final mutation: `return HookResult(strategy=HookStrategy.MODIFY_FINAL, params=params)`
   - Blocked: `return HookResult(strategy=HookStrategy.CANCEL)`
4. **No blocking I/O in hooks and no `async def`.** exteraGram hooks and callbacks run synchronously without a managed `asyncio` event loop. Avoid `async def` unless you explicitly manage an isolated loop on a background thread. Never call `requests.*`, `urllib`, `time.sleep`, or heavy file I/O directly inside a hook or click handler. Dispatch background work with `client_utils.run_on_queue(..., PLUGINS_QUEUE)` and UI updates with `android_utils.run_on_ui_thread(...)`.
5. **Signed 32-bit Java `int` range and Chaquopy boxing.** Java `int` is signed 32-bit with maximum `0x7FFFFFFF`. Passing unsigned ARGB hex literals such as `0xFFFF0000` directly to Java `int` methods overflows or fails overload resolution. Convert them with `val - 0x100000000` (or `Color.parseColor("#FFFF0000")`), and pass boxed `java.lang.Long(id)` to 64-bit methods such as `MessagesController.getChat` and `getUser`. Never pass bare `jint`/`jlong`/`jboolean` wrappers to `Method.invoke(obj, *args)` varargs.
6. **Correct `HookFilter` and `R` imports.** Import `HookFilter` and `hook_filters` from `base_plugin`, not `hook_utils`. `android_utils.R` is a Java `Runnable` wrapper (`from android_utils import R as Runnable`), while Telegram resources live in `org.telegram.messenger.R`.
7. **Account awareness.** In multi-account setups, pass the hook's `account` argument explicitly to `UserConfig.getInstance(account)`, `client_utils` helpers (`get_messages_controller(account)`), or `self.client(account)` instead of assuming `UserConfig.selectedAccount`.
8. **Filter hot Java hooks.** Attach `@hook_filters(...)` on high-frequency Java hooks, or prefer `hook_call_site(...)` when you only need one call site inside a specific method, so irrelevant calls short-circuit in Java before crossing into Python.
9. **Pure-Python dependencies only.** `__requirements__` and Elyx `requirements` only install pure-Python `-none-any.whl` packages cleanly under Chaquopy pip. Avoid C, C++, or Rust extension packages (`numpy`, `pandas`, `scipy`, `cryptography`, `pillow`, `opencv-python`, `lxml`, `aiohttp`).
10. **Settings reactivity.** Read settings with `self.get_setting(key, default)`. When changing a setting alters visible controls, call `self.set_setting(key, value, reload_settings=True)` or `PluginsController.getInstance().loadPluginSettings(self.id)`.

---

## Safe single-file reference pattern

```python
from typing import Any, List
from android_utils import log
from base_plugin import BasePlugin, HookResult, HookStrategy
from ui.settings import Header, Input, Switch

__id__ = "example_plugin"
__name__ = "Example Plugin"
__description__ = "Short, transparent description of what the plugin does."
__author__ = "@author"
__version__ = "1.0.0"
__min_version__ = "12.5.1"
__category__ = ["tools"]


class ExamplePlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self._hook_handles = []
        self._menu_items = []

    def on_plugin_load(self):
        self.add_on_send_message_hook()

    def on_plugin_unload(self):
        for handle in self._hook_handles:
            try:
                self.unhook_method(handle)
            except Exception as e:
                log(f"[{__id__}] Failed to unhook: {e}")
        self._hook_handles.clear()

        for item in self._menu_items:
            try:
                self.remove_menu_item(item)
            except Exception as e:
                log(f"[{__id__}] Failed to remove menu item: {e}")
        self._menu_items.clear()

    def create_settings(self) -> List[Any]:
        return [
            Header(text="General"),
            Switch(key="enabled", text="Enable plugin", default=True),
            Input(key="prefix", text="Command prefix", default=".ex"),
        ]

    def on_send_message_hook(self, account: int, params: Any) -> HookResult:
        try:
            if not self.get_setting("enabled", True):
                return HookResult()
            msg = getattr(params, "message", None)
            if not isinstance(msg, str) or not msg:
                return HookResult()
            return HookResult()
        except Exception as e:
            log(f"[{__id__}] on_send_message_hook error: {e}")
            return HookResult()
```

---

## Progressive reference map

Read the matching reference file only when the task enters that domain:

| Reference file | Load when |
| --- | --- |
| `references/sdk-core.md` | Working with metadata, `BasePlugin` hooks, `IntentsManager`, `UserConfig` and `AccountClient`, `HookResult` and `HookStrategy`, menu items, `client_utils`, `TLRPC`, `android_utils`, or `file_utils` |
| `references/ui-settings-dialogs.md` | Building or editing settings screens, `SimpleSettingFactory`, `BulletinHelper` toasts, `AlertDialogBuilder` dialogs, localization, or custom `UItem` controls |
| `references/xposed-and-java.md` | Hooking Telegram or Android Java classes via `hook_utils`, `MethodHook`, `BaseHook`, `hook_call_site` partial hooks, `@hook_filters`, `@java_subclass` (`jMVELoverride`, `jgetmethod`), or Chaquopy interop |
| `references/classes.md` and `references/classes/<Class>.md` | Checking exact fields, methods, and overloads of Telegram/Android classes (`ChatActivity`, `MessageObject`, `TLRPC`, `Theme`, etc.) before writing Xposed hooks; grep/search specific symbols rather than reading whole large files |
| `references/exteragram-sdk/` | Upstream exteraGram Python SDK (`pysdk/`) and Android plugin host (`java/com/exteragram/messenger/plugins/`) for exact implementation lookups |
| `references/security-and-audit.md` | Auditing an existing `.plugin` or `.elyx`, adding external network calls, or handling Telegram API rate limits |
| `references/elyx-and-devserver.md` | Working with multi-file `.elyx` or `.eaf` archives (`refmap.yml`, `metainfo.yml`, `package_elyx.py`), ADB DevServer live reload, or `extera-plugins.json` publishing |
