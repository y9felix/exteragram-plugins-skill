# Security Audit and Responsible Plugin Guidelines

Load this reference when auditing an uploaded `.plugin` or `.elyx` file, adding external network calls, automating Telegram actions, or evaluating risky requests.

---

## 1. Incoming `.plugin` and `.elyx` Audit Checklist

Before modifying an uploaded plugin, inspect it for the red flags below and report findings clearly to the user.

### High-Severity Red Flags (Stop and Confirm Before Proceeding)
- **Obfuscation or Dynamic Execution:** `exec(...)`, `eval(...)`, `compile(...)`, `__import__(...)`, `marshal.loads`, or `zlib.decompress` / `base64.b64decode` feeding executable code or hidden URLs.
- **Hidden Network Endpoints:** Hardcoded webhooks (Discord webhooks, Telegram bot tokens `bot<id>:<token>`, raw IPs, Pastebin, or unknown domains) that are not disclosed in the plugin description or settings.
- **Credential or Session Harvesting:** Reading Telegram private storage (`/data/data/.../files/tgnet.dat`, `userconfing.xml`, auth keys, session strings), reading the Android clipboard without an explicit user trigger, or exfiltrating messages from unrelated chats.
- **Silent Account Actions:** Unprompted `send_message`, `JoinChannel`, `ImportChatInvite`, `AddContact`, `DeleteMessages`, or `ForwardMessages` calls triggered automatically on load or passively on incoming updates.
- **Shell or System Abuse:** `subprocess`, `os.system`, `os.popen`, `ProcessBuilder`, or `Runtime.getRuntime().exec(...)`.
- **Dynamic DEX or Native Bytecode Loading:** `DexClassLoader`, `InMemoryDexClassLoader`, `DelegateLastClassLoader`, or `PathClassLoader` loading embedded or downloaded `.dex` binaries that cannot be audited from Python source alone.

### Distinguishing Legitimate Network Plugins from Suspicious Ones
Many legitimate plugins (TTS voiceover, AI assistants, translation, quote renderers, link/music cards) talk to external HTTP or WebSocket services via `requests` or `websocket-client`. Legitimate network usage has all of these traits:
- The external service is stated clearly in `__description__` and settings.
- Requests run only on explicit user triggers (command, menu tap, button press), never silently in the background on load.
- Work runs off the UI thread (`client_utils.run_on_queue(..., PLUGINS_QUEUE)` or a daemon thread) with explicit timeouts and TLS verification enabled.
- User API keys come from plugin settings (`Input` / `EditText`), not hardcoded personal keys.

### Auditing `.elyx` archives
`.elyx` archives are ZIP files that often contain non-text artifacts. Run `python3 skills/plugins/scripts/validate_plugin.py <archive.elyx|elyx_dir>` and inspect the manifest and file list before trusting or modifying one:
- Check `refmap.yml`, `refmap.yaml`, or `refmap.json` and `metainfo.yml`, `metainfo.yaml`, or `metainfo.json` for entry points, `requires` download URLs, and metadata.
- Check `.elyxbuilder/config.yml` for `obfuscationConfig` (`encodeStrings`, `renameLocals`, `removeLogs`).
- Flag compiled `.pyc` modules when no matching `.py` source is included, bundled `.dex` or `.dex.gz` bytecode (often loaded via `InMemoryDexClassLoader` or `DelegateLastClassLoader`), native `.so` libraries, encrypted ZIP entries, and non-pure-Python wheels or path traversal inside `wheels/`. Tell the user explicitly which files are opaque before proceeding.

### Medium-severity reliability and hygiene flags
- **Unregistered hooks.** Defining `on_send_message_hook` or TL hooks when `on_plugin_load` is present without calling `add_on_send_message_hook` or `add_hook` means the hook never fires (`ERROR` in `validate_plugin.py`).
- **Missing `HookResult` returns.** Implicit fallthrough or returning `None` from an event hook causes unstable hook dispatch (`WARN` in `validate_plugin.py`).
- **Missing `try/except` in hooks.** Unhandled exceptions in `on_send_message_hook`, partial hooks, or Xposed `MethodHook` callbacks break messaging or trigger exteraGram safe mode.
- **Missing `on_plugin_unload` cleanup.** Xposed hooks, partial hooks, menu items, `SimpleSettingFactory` instances, or background timers left alive after unload cause duplicate triggers and memory leaks on reload.
- **Blocking the UI thread or `async def`.** Calling `requests.*`, `urllib.request.urlopen(...)`, `websocket.create_connection(...)`, `time.sleep(...)`, or heavy file I/O directly inside hooks or click callbacks freezes Telegram. Defining `async def` without a dedicated thread-owned event loop fails in synchronous Chaquopy hooks.
- **Signed 32-bit Java `int` literals (`>0x7FFFFFFF`).** Passing unsigned ARGB hex literals directly to Java `int` calls overflows or fails overload resolution.
- **Disabled TLS verification.** `verify=False` on HTTP calls disables certificate checks.

---

## 2. Privacy-by-Design Rules for New Features

When adding features that process user content or call external services:
1. **Minimize outbound data:** Send only the exact message or payload the user triggered the action on. Never bulk-upload chat history silently.
2. **User-controlled configuration:**
   - Provide an explicit `Switch` and, when applicable, user-configurable endpoint or API key settings.
   - Pass explicit HTTP/WebSocket timeouts (such as `timeout=15`) and keep TLS verification enabled (`verify=True`).
3. **Sensitive log hygiene:** Never log API keys, auth headers, private message bodies, or phone numbers via `android_utils.log(...)` or `self.logger`. Log only error types and sanitized context.
4. **Local storage hygiene:** Store cache and data files inside the plugin's own subfolder under `file_utils.get_cache_dir()` or `ApplicationLoader.getFilesDirFixed()`, never scattered across shared storage without user action.

---

## 3. Telegram Account Safety and Rate-Limiting

Telegram rate-limits and restricts user accounts that behave like spam bots.

- **Never implement:**
  - Mass DM or broadcast tools to arbitrary users or chats.
  - Rapid message flooding, chat raiding, or automated reaction/sticker bombing.
  - Unthrottled scraping loops over chat members, message histories, or phone numbers.
  - Auto-joining channels or groups without explicit per-action user confirmation.
- **Safe automation patterns:**
  - Trigger actions explicitly (command prefix, context menu tap, or button click) rather than silently on every incoming message.
  - Enforce a cooldown/debounce between outbound requests and cap batch sizes (e.g., 100 IDs per delete request).
  - When a Telegram TL request returns `FLOOD_WAIT_X`, stop retrying immediately, surface a clear `BulletinHelper.show_error(...)` notice, and respect the wait duration.

```python
import time

class SimpleCooldown:
    def __init__(self, min_interval_sec: float = 2.0):
        self._min_interval = min_interval_sec
        self._last_ts = 0.0

    def allow(self) -> bool:
        now = time.monotonic()
        if now - self._last_ts < self._min_interval:
            return False
        self._last_ts = now
        return True
```

---

## 4. Compatibility and Attribution Etiquette

When editing an existing `.plugin` written by someone else:
- **Keep `__id__` unchanged** unless the user explicitly asks to fork it side by side.
- **Keep `__author__` respectful:** Retain the original author's handle or name (e.g., `OriginalAuthor (edited)`).
- **Keep existing setting keys stable:** If a key must be renamed, fall back to reading the legacy key before returning a default:
  ```python
  val = self.get_setting("new_key", None)
  if val is None:
      val = self.get_setting("old_key", "default_value")
  ```
- **Keep diffs focused:** Leave unrelated working hooks alone and avoid dead commented-out blocks or debug print spam.
