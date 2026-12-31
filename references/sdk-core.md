# SDK core reference (`base_plugin`, `intents`, `client_utils`, `UserConfig`, `android_utils`, `file_utils`)

Load this reference when working with metadata constants, plugin lifecycles, event hooks, `IntentsManager`, `org.telegram.messenger.UserConfig`, menu items, Telegram API (`TLRPC` / `org.telegram.tlgen`) requests, queues (`DispatchQueue` / `DispatchQueue2`), logging, clipboard, or file storage. Matches SDK `1.4.7.2` while noting legacy compatibility for older plugins.

---

## 1. Static metadata constants

The single-file `.plugin` loader parses these top-level literals via AST before executing the module:

| Constant | Required | Type or format | Example |
| --- | --- | --- | --- |
| `__id__` | Yes | `str` (`^[a-zA-Z][a-zA-Z0-9_-]{1,31}$`) | `"service_cleaner"` |
| `__name__` | Yes | `str` | `"Service Cleaner"` |
| `__version__` | Recommended | `str` (defaults to `"1.0"` if omitted) | `"1.0.0"` |
| `__description__` | Recommended | `str` (supports basic markdown) | `"Removes service messages."` |
| `__author__` | Recommended | `str` | `"@author"` |
| `__min_version__` | Optional | `str` (minimum exteraGram version) | `"12.5.1"` |
| `__app_version__` | Optional | `str` (version constraint) | `">=12.10.6"` |
| `__sdk_version__` | Optional | `str` (SDK constraint) | `">=1.4.7.2"` |
| `__icon__` | Optional | `str` (`^[a-zA-Z][a-zA-Z0-9_]*/\d{1,9}$` sticker or `^\d{1,19}$` custom emoji ID `> 0`) or `int` (coerced to `str` on `13.5.0+`) | `"exteraPlugins/1"` |
| `__category__` | Optional | `list[str]` | `["tools"]`, `["chats"]`, `["media", "integrations"]` |
| `__requirements__` | Optional | `str` or `list[str]` (pure-Python wheels only) | `"tinydb"` or `["websocket-client", "certifi"]` |

Common `__category__` tags in working plugins are `"tools"`, `"chats"`, `"appearance"`, `"privacy"`, `"fun"`, `"media"`, and `"integrations"`.

Parser rules verified from `references/exteragram-sdk/pysdk/extera_utils/metadata_parser.py`:
- Only plain unannotated top-level `ast.Assign` statements (`__id__ = "foo"`) are parsed. Annotated assignments (`__id__: str = "foo"`) are ignored by the loader.
- Values must be `ast.Constant` (or `ast.List` of `ast.Constant`, which the parser joins with `","`). Dicts, tuples, and expressions are skipped.
- `__min_version__` is automatically converted to `app_version = ">=" + str(val)` when `__app_version__` is not set.
- Integer `icon` values (excluding `bool`) are coerced to `str` by `metadata_parser.py` and `elyxcore/_plugin.py` in SDK `1.4.7.2` to support custom emoji IDs (`PluginIcon.kt`). Sticker indices tightened from `\d+` to `\d{1,9}` (`toIntOrNull()`).

Chaquopy's pip installer only installs pure-Python wheels (`-none-any.whl`) reliably on Android. Packages that require native binary wheels (such as `aiohttp`, `numpy`, `pillow`, `cryptography`, or `lxml`) fail to install. Use pure-Python alternatives such as `requests` or `websocket-client`.

---

## 2. `BasePlugin` lifecycle, logging, and settings

Every plugin subclasses `BasePlugin` from `base_plugin`:

```python
from base_plugin import (
    AppEvent,
    BasePlugin,
    HookResult,
    HookStrategy,
    IntentHookType,
    MenuItemData,
    MenuItemType,
)
```

### Lifecycle methods and built-in helpers
- `on_plugin_load(self)`. Called once when the plugin loads. Register event hooks, Java or partial hooks, intent hooks, and menu items here.
- `on_plugin_unload(self)`. Called when the plugin disables, reloads, or uninstalls. Unhook Java and partial hooks, remove menu items, and stop timers or background threads here.
- `on_app_event(self, event_type: AppEvent)`. Receives `AppEvent.START`, `AppEvent.STOP`, `AppEvent.PAUSE`, and `AppEvent.RESUME`.
- `create_settings(self) -> List[Any]`. Returns a list of `ui.settings` items for the plugin settings screen.
- `self.id`, `self.name`. Plugin identifier and display name.
- `self.log(msg)` and `self.logger` (`.info(...)`, `.warning(...)`, `.exception(...)`). Built-in plugin logging alongside `android_utils.log(...)`.
- `self.get_setting(key, default)` and `self.set_setting(key, value, reload_settings=False)`. Read and persist plugin settings.
- `self.import_settings(data_dict, reload_settings=True)`. Bulk-update multiple setting keys at once.
- `self.stop_event` and `self.register_cleanup(fn)` (SDK `1.4.6.5`). `stop_event` is a `threading.Event` set when the plugin unloads so background loops can exit promptly. `register_cleanup(fn)` registers a zero-argument teardown callback executed during unload. Guard access with `getattr(self, "stop_event", None)` when editing plugins that target older SDKs.
- **Host auto-cleanup vs manual teardown.** Verified in `references/exteragram-sdk/java/com/exteragram/messenger/plugins/PluginsController.kt`: `cleanupPlugin(pluginId)` automatically calls `removeHooksByPluginId` (`XposedHookRecord.cleanup()` / `PartialHookRecord.cleanup()` with `AtomicBoolean` guards), invalidates settings, and removes menu items registered through `BasePlugin`. `BasePlugin._cleanup` also removes `add_intent_hook`, file hooks, and resets the plugin logger. You still **must** manually clean up in `on_plugin_unload` any raw `XposedBridge.hookMethod` hooks, background threads/timers/sockets, `SimpleSettingFactory.release()`, `@java_subclass` `jrelease()`, and custom observers. Explicit `unhook_method` / `unhook_partial` calls remain safe and idempotent.
- **Source lookup.** When verifying exact SDK signatures or host behavior, grep `references/exteragram-sdk/pysdk/` (`base_plugin.py`, `client_utils.py`, `hook_utils.py`, `intents.py`) or `references/exteragram-sdk/java/com/exteragram/messenger/plugins/`.

### Explicit event hook registration
Defining a hook method on your `BasePlugin` subclass does nothing unless registered during load:

| Registration call | Handler signature | Purpose |
| --- | --- | --- |
| `self.add_on_send_message_hook(priority=0)` | `on_send_message_hook(self, account: int, params: Any) -> HookResult` | Intercept, edit, or cancel outgoing messages before send |
| `self.add_hook(match: str, match_substring: bool = False, priority: int = 0)` | `pre_request_hook(self, request_name: str, account: int, request: Any) -> HookResult` | Intercept outgoing Telegram TL requests by class name |
| `self.add_hook(match: str, match_substring: bool = False, priority: int = 0)` | `post_request_hook(self, request_name: str, account: int, response: Any, error: Any) -> HookResult` | Inspect or modify Telegram TL responses |
| `self.add_hook(match: str, match_substring: bool = False, priority: int = 0)` | `on_update_hook(self, update_name: str, account: int, update: Any) -> HookResult` | Handle single Telegram TL updates |
| `self.add_hook(match: str, match_substring: bool = False, priority: int = 0)` | `on_updates_hook(self, container_name: str, account: int, updates: Any) -> HookResult` | Handle batched TL update containers |

`match` accepts a specific TL class name (such as `"TL_messages_sendMessage"`), `PluginsConstants.SEND_MESSAGE_HOOK`, or `ALL_HOOKS` from `base_plugin`. Call `self.remove_hook(name)` to detach an event hook manually.

> **TL migration in exteraGram `13.5.0` / SDK `1.4.7.2`:** Many TL types and request methods moved to build-time generated `org.telegram.tlgen.*` (`TLGen_Update`, `TLGen_Updates`, `TLMethod_*`) and `org.telegram.tgnet.TLEnumObject`. exteraGram keeps `org.telegram.tlgen.**` in `proguard-rules.pro` (`-keep class org.telegram.tlgen.** { *; }`), though `flags` fields are `private` by default unless declared `public flags` in `.tlgen`. `extera_utils._tl_compat` is installed at SDK startup (`_sdk_version.__start__()`) and removed in `__stop__()` to alias legacy `TLRPC.*` / `org.telegram.tgnet.tl.*` names and emit deprecation warnings for old event hook names (including `match_substring=True`). See upstream `Tools/old_method_names.txt` for the full legacy-to-`tlgen` rename map. `client_utils.get_queue_by_name(...)` now accepts both `DispatchQueue` and `DispatchQueue2`.

### `HookResult` and `HookStrategy`
Return a `HookResult` explicitly on every exit path of an event hook:

| Strategy | Usage | Effect |
| --- | --- | --- |
| `HookStrategy.DEFAULT` | `HookResult()` | Pass through unchanged to the next plugin and Telegram |
| `HookStrategy.MODIFY` | `HookResult(strategy=HookStrategy.MODIFY, params=params)` | Pass modified `params`, `request`, `response`, `update`, `updates`, or `error` to the next plugin |
| `HookStrategy.MODIFY_FINAL` | `HookResult(strategy=HookStrategy.MODIFY_FINAL, params=params)` | Apply modification and skip remaining lower-priority plugin hooks |
| `HookStrategy.CANCEL` | `HookResult(strategy=HookStrategy.CANCEL)` | Cancel the message or request completely |

Guard nullable fields and fail open:
```python
def on_send_message_hook(self, account: int, params: Any) -> HookResult:
    try:
        message = getattr(params, "message", None)
        if not isinstance(message, str) or not message.startswith(".cmd"):
            return HookResult()
        # Mutate params.message or handle command safely
        return HookResult(strategy=HookStrategy.MODIFY, params=params)
    except Exception as e:
        self.log(f"Hook error: {e}")
        return HookResult()
```

---

## 3. `IntentsManager` and `BasePlugin.add_intent_hook`

`IntentsManager` (module `intents`, requires exteraGram build `>=66999` / version `12.6.4`) intercepts Android and `tg://` / `https://` intents routed through `com.exteragram.messenger.utils.IntentsController.handleIntent(Intent)`. Filters evaluate in generated Java bytecode before entering Python.

Prefer `self.add_intent_hook(...)` over calling `IntentsManager.new_global_before_handler(...)` directly because `BasePlugin._cleanup` automatically calls `unhandle()` on hooks registered through `self.add_intent_hook` when the plugin unloads.

### `HandlerInfo` fields
`IntentsManager.HandlerInfo` accepts:
- `callback: Callable` (required).
- `scheme: Optional[str] = None` (normalized to lowercase, such as `"tg"` or `"https"`).
- `host: Optional[str] = None` (normalized to lowercase, such as `"myplugin"` or `"t.me"`).
- `path: Optional[str] = None` (supports `{param}` templates such as `"/open/{item_id}"`).
- `required_path_args_names: Optional[list[str]] = None` (query parameter names that must be present on the URI).
- `priority: Optional[int] = 0` (lower numbers run first).
- `action: Optional[str] = None` (such as `Intent.ACTION_VIEW`).
- `whitelist_flags: Optional[list[int]] = None` and `blacklist_flags: Optional[list[int]] = None`.
- `type: Optional[str] = None` (MIME type) and `categories: Optional[list[str]] = None`.

### Callback argument injection and return value
`IntentsManager` inspects the callback signature and binds matching parameter names automatically from:
- Standard names: `intent`, `scheme`, `host`, `path`, `query_args`, `action`, `flags`, `type`, `categories`.
- Dynamic names: any `{param}` captured from `path` plus any URI query parameter key.
- Returning `True` from an `IntentHookType.BEFORE` callback stops remaining handlers and prevents Telegram's default `handleIntent` from running. Return `False` or `None` to let normal handling continue.

```python
from base_plugin import BasePlugin, IntentHookType
from intents import IntentsManager

class DeepLinkPlugin(BasePlugin):
    def on_plugin_load(self):
        self._intent_handle = self.add_intent_hook(
            IntentsManager.HandlerInfo(
                callback=self._on_open_link,
                scheme="tg",
                host="myplugin",
                path="/item/{item_id}",
                priority=0,
            ),
            IntentHookType.BEFORE,
        )

    def _on_open_link(self, item_id: str, query_args: dict, intent):
        try:
            self.log(f"Opened item={item_id} query={query_args}")
            return True
        except Exception as e:
            self.log(f"Intent error: {e}")
            return False

    def on_plugin_unload(self):
        if getattr(self, "_intent_handle", None):
            try:
                self.remove_intent_hook(self._intent_handle)
            except Exception as e:
                self.log(f"Failed to remove intent hook: {e}")
            self._intent_handle = None
```

Note on older plugins: plugins targeting exteraGram builds below `12.6.4` cannot import `intents` (importing raises an exception when `BUILD_VERSION < 66999`). Those older plugins hook `Browser.openUrl` and `LaunchActivity.handleIntent` via Xposed instead.

---

## 4. `org.telegram.messenger.UserConfig` and multi-account helpers

`org.telegram.messenger.UserConfig` is Telegram's per-account session and user state holder. It appears across corpus plugins for identifying the active account, reading the current user ID, and checking account capabilities.

```python
from org.telegram.messenger import UserConfig

# Active UI account index (0, 1, 2, ...)
active_account = UserConfig.selectedAccount

# Account-specific UserConfig instance (always pass explicit account inside hooks)
user_config = UserConfig.getInstance(account)
my_user_id = user_config.getClientUserId()   # long Telegram user ID
current_user = user_config.getCurrentUser()  # TLRPC.User or None
is_premium = user_config.isPremium()
```

Common `UserConfig` attributes and methods:
- `UserConfig.selectedAccount`. Static integer index of the account currently selected in the UI.
- `UserConfig.MAX_ACCOUNT_COUNT`. Maximum account slots supported by the client.
- `UserConfig.getInstance(account)`. Returns the `UserConfig` singleton for slot `account`.
- `uc.getClientUserId()`. Returns the signed 64-bit user ID of that account.
- `uc.getCurrentUser()`. Returns the `TLRPC.User` object for that account (check for `None` before reading fields such as `.username` or `.first_name`).
- `uc.isClientActivated()`. Returns `True` if the account slot is logged in.
- `uc.isPremium()`. Returns `True` if the account has Telegram Premium.

### SDK `1.4.6.5` account scope and `AccountClient`
In SDK `1.4.6.5`, `BasePlugin` automatically wraps `on_send_message_hook`, `pre_request_hook`, `post_request_hook`, `on_update_hook`, and `on_updates_hook` in `client_utils.account_scope(account)`, and `run_on_queue` propagates that hook account onto the worker thread. If a plugin calls module-level helpers like `get_messages_controller()` without passing `account=` while handling a non-selected account, SDK `1.4.6.5` logs an account mismatch warning.

Prefer one of these multi-account safe patterns:
```python
from client_utils import (
    get_client,
    get_hook_account,
    get_messages_controller,
    get_selected_account,
    get_user_config,
)

# Pattern 1: Pass account explicitly (compatible across older and newer SDKs)
uc = get_user_config(account)
mc = get_messages_controller(account)

# Pattern 2: AccountClient bound to one account (SDK 1.4.6.5)
client = self.client(account)  # or get_client(account); defaults to hook account then selectedAccount
mc = client.get_messages_controller()
uc = client.get_user_config()
client.send_text(dialog_id, "Done")
```

When editing a plugin whose `__sdk_version__` or `__min_version__` targets older builds, stick to `UserConfig.getInstance(account)` or `get_messages_controller(account)` so the plugin keeps working on older SDKs.

---

## 5. Menu items (`MenuItemData` and `MenuItemType`)

All five verified `MenuItemType` locations in `PluginsConstants.MenuItemTypes` and `base_plugin.py`:
- `MenuItemType.MESSAGE_CONTEXT_MENU`. Tap or long-press context menu on a single message.
- `MenuItemType.CHAT_ACTION_MENU`. Top overflow menu inside an open chat or multi-select action bar.
- `MenuItemType.DRAWER_MENU`. Navigation drawer menu.
- `MenuItemType.MAIN_MENU`. Main chat list menu.
- `MenuItemType.PROFILE_ACTION_MENU`. Overflow menu on user, group, or channel profiles.

```python
from base_plugin import MenuItemData, MenuItemType

self._menu_handle = self.add_menu_item(
    MenuItemData(
        menu_type=MenuItemType.MESSAGE_CONTEXT_MENU,
        text="Action Title",
        subtext="Short subtitle shown under title",  # optional
        icon="msg_info",                             # Telegram drawable name, optional
        item_id="my_unique_action",                  # optional stable ID
        priority=10,                                 # optional sort priority
        condition="message.isOut()",                 # optional MVEL filter expression
        on_click=self._on_menu_click,
        on_long_click=self._on_menu_long_click,      # optional long-press callback
    )
)
```

### Removing menu items
`self.remove_menu_item(...)` accepts either the handle returned by `add_menu_item(...)` or the `item_id` string:

```python
def on_plugin_unload(self):
    if getattr(self, "_menu_handle", None):
        self.remove_menu_item(self._menu_handle)
        self._menu_handle = None
```

### Reading `context` and message text safely
`on_click(self, context: Dict[str, Any])` receives a dictionary whose keys depend on `MenuItemType`. Always read with `.get(...)`:
- Common keys: `dialog_id`, `message`, `fragment`, `account`, `peer`, `chat`, `user`, `chatId` or `chat_id`, `userId` or `user_id`.
- **Fallback for `dialog_id`.** If `context.get("dialog_id")` is missing, try `fragment = context.get("fragment") or get_last_fragment()` and `fragment.getDialogId()`.
- **Reading real text or captions from a `MessageObject`.** On media messages (photos, videos, documents), `message.messageText` often holds a placeholder string such as `"Photo"` or `"Video"`. Read `message.messageOwner.message` first when present:
  ```python
  def extract_text(message) -> str:
      owner = getattr(message, "messageOwner", None)
      if owner is not None:
          raw = getattr(owner, "message", None)
          return str(raw).strip() if raw else ""
      text = getattr(message, "messageText", None) or getattr(message, "message", None)
      return str(text).strip() if text else ""
  ```

---

## 6. `client_utils` and `TLRPC` requests

Common helpers imported from `client_utils`:

- **Background execution (never block the UI thread):**
  ```python
  from client_utils import run_on_queue, PLUGINS_QUEUE
  from android_utils import run_on_ui_thread

  def _work():
      result = ...
      run_on_ui_thread(lambda: self._apply_ui(result))

  run_on_queue(_work, PLUGINS_QUEUE)
  # Optional delay in ms (queue defaults to PLUGINS_QUEUE when omitted):
  run_on_queue(_cleanup_temp, delay=5000)
  ```
- **Sending messages and UTF-16 entities:**
  - `send_message(params_dict, parse_mode=None, account=None)`. Sends a message via `SendMessagesHelper` (for example `{"peer": dialog_id, "message": "text", "replyToMsg": msg_obj}`). Validate `peer` and avoid tight loops.
  - `send_text(peer, text, *, account=None, parse_mode=None, **kwargs)` and media helpers `send_photo`, `send_document`, `send_video`, `send_audio`, `edit_message`.
  - **Entity lengths use UTF-16 code units, not Python `len()`.** Emoji and supplementary-plane characters count as 2 units in Telegram entities:
    ```python
    ent = TLRPC.TL_messageEntityBlockquote()
    ent.collapsed, ent.offset = True, 0
    ent.length = len(text.encode("utf_16_le")) // 2
    ```
- **Sending Telegram TL requests (`send_request` and `RequestCallback`):**
  Both direct Python callbacks (with optional `account=`) and `RequestCallback` wrappers work:
  ```python
  from client_utils import send_request, RequestCallback, get_messages_controller
  from org.telegram.tgnet import TLRPC

  mc = get_messages_controller(account)
  req = TLRPC.TL_messages_getHistory()
  req.peer = mc.getInputPeer(dialog_id)
  req.limit = 50

  # Form A: RequestCallback wrapper
  send_request(req, RequestCallback(lambda resp, err: self._on_resp(resp, err)))

  # Form B: Direct callable with explicit account
  send_request(req, lambda resp, err: self._on_resp(resp, err), account=account)
  ```
  On a background thread, you can await `ConnectionsManager.getInstance(account).sendRequest(...)` synchronously by pairing `dynamic_proxy(RequestDelegate)` with `threading.Event().wait(timeout)`.
- **Cross-version `TLRPC` and `tl` package lookups:** Telegram occasionally renames TL classes or places newer schemas under `org.telegram.tgnet.tl` (such as `from org.telegram.tgnet.tl import TL_account`). Look up optional classes dynamically and guard optional boolean flags with a bitmask fallback:
  ```python
  cls = getattr(TLRPC, "TL_messageActionPeerJoined", None)
  try:
      setattr(req, "text_color", True)
  except AttributeError:
      req.flags |= (1 << 6)
  ```
- **Controllers and active fragment:**
  - `get_last_fragment()`. Returns the currently visible Telegram `BaseFragment`. Always check `if fragment is None:` and `if fragment.getParentActivity() is None:`.
  - `get_messages_controller(account=...)`, `get_send_messages_helper(account=...)`, `get_connections_manager(account=...)`, `get_user_config(account=...)`, `get_account_instance(account=...)`, `get_file_loader(account=...)`, `get_selected_account()`, `get_hook_account()`, `get_client(account=...)`.
  - Pass boxed `java.lang.Long(int(cid))` to `mc.getChat(...)` and `mc.getUser(...)` so Chaquopy resolves the Java overload reliably.

---

## 7. `android_utils` (UI thread, logging, Runnable, clipboard)

Common helpers imported from `android_utils`:

- `run_on_ui_thread(callable, delay=0)`. Dispatch any Android `View`, `Dialog`, `BulletinHelper`, or `BaseFragment` call onto the main thread.
- `log(message)`. Write diagnostic messages to exteraGram logs and logcat. Prefix messages with `f"[{__id__}] ..."` and never log secrets or private message bodies.
- `R`. A Java `Runnable` wrapper, not Android resources. Alias it when importing so it is never confused with `org.telegram.messenger.R`:
  ```python
  from android_utils import R as Runnable
  from android.os import Handler, Looper

  Handler(Looper.getMainLooper()).postDelayed(Runnable(callback), 50)
  ```
  For Telegram Android resource IDs (`R.drawable.*`, `R.string.*`, `R.raw.*`, `R.id.*`), import from `org.telegram.messenger`:
  ```python
  from org.telegram.messenger import R as TelegramR
  ```
- `OnClickListener(callback)` and `OnLongClickListener(callback)`. Java listener wrappers for Android `View` click events.
- `copy_to_clipboard(text)`. Copies text to the Android system clipboard.

---

## 8. `file_utils`, browser, and plugin navigation

- `file_utils` helpers:
  ```python
  from file_utils import get_cache_dir, get_plugins_dir, ensure_dir_exists, delete_file
  import os

  plugin_cache = os.path.join(get_cache_dir(), __id__)
  ensure_dir_exists(plugin_cache)
  ```
  Use `self.get_setting(...)` and `self.set_setting(...)` for small config values. Keep larger caches or local databases (such as `TinyDB` JSON files) inside a subfolder of `get_cache_dir()`, `get_plugins_dir()`, or `ApplicationLoader.getFilesDirFixed()` scoped by `__id__`. Run disk I/O off the UI thread.
- **Open URLs safely in Telegram's browser:**
  ```python
  from org.telegram.messenger.browser import Browser
  Browser.openUrl(activity, "https://example.com")
  ```
- **Open or reload a plugin's settings screen:**
  ```python
  from com.exteragram.messenger.plugins import PluginsController
  PluginsController.openPluginSettings(__id__)
  PluginsController.getInstance().loadPluginSettings(self.id)
  ```
