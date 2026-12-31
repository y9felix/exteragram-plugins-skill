# Elyx multi-file archives, validation, packaging, and DevServer

Load this reference when inspecting, editing, validating, or packaging `.elyx` or `.eaf` multi-file archives, live-reloading over ADB DevServer, or publishing to an `extera-plugins.json` repository. Standard single-file `.plugin` work does not need this file.

---

## 1. Elyx multi-file architecture (`.elyx` and `.eaf`)

Use Elyx when a plugin needs multiple Python modules, bundled assets (images, SVGs, fonts, Lottie files), YAML or JSON locale tables, or bundled pure-Python wheels.

### Manifest schemas (`elyxcore` SDK `1.4.7.2`)
`.elyx` and `.eaf` archives are standard ZIP files supporting YAML (`.yaml` or `.yml`) and JSON (`.json`) manifests at the archive root, in either a flat root layout or a nested package directory.

- **Refmap (`refmap.yaml`, `refmap.yml`, or `refmap.json`).** Maps archive paths for `elyxcore`:
  - `main`. Relative path to the entry Python file (defaults to `main.py` when omitted). The entry module must define a `BasePlugin` subclass.
  - `metainfo`. Relative path to the metadata file (optional; defaults to root `metainfo.yaml`, `metainfo.yml`, or `metainfo.json`).
  - `assets`. Relative path to the assets directory.
  - `strings`. Relative path to a locale file or directory containing `strings_<lang>.yml` / `.yaml` / `.json` files.
  - `wheels`. Relative path to a directory of bundled pure-Python `.whl` files extracted by `elyxcore` on install.
- **Metainfo (`metainfo.yaml`, `metainfo.yml`, `metainfo.json`, or path declared in `refmap`).**
  - Allowed keys recognized by `elyxcore` (`ALLOWED_METAINFO`): `id`, `name`, `description`, `version`, `author`, `icon`, `min_version`, `app_version`, `sdk_version`, `requires`, `requirements`, `category`. Keys outside this set are ignored when loaded via `refmap`.
  - `id` is required and must match `^[a-zA-Z0-9_]{2,32}$`.
  - `name` is required and must be non-empty.
  - `requires` (plugin-to-plugin dependencies) maps keys matching `^[a-zA-Z0-9_]{2,32}(?:\s*\(\d+(?:\.\d+)*\))?$` to download URLs.
  - `requirements` (Python pip packages) accepts pure-Python wheels only; C-extension packages fail on Chaquopy.
  - `.py` files inside an `.elyx` plugin do not need top-level `__id__`, `__name__`, or `__version__` literals because metadata lives in `metainfo`.
- **Explicit ZIP directory entries required by `elyxcore`.** When `refmap` declares `assets` or `wheels`, `elyxcore/_plugin.py` checks that explicit trailing-slash directory entries (`assets/` or `wheels/`) exist inside the ZIP archive. Archives built without directory entries fail validation on device.

### Validating and packaging with workspace scripts
Validate an `.elyx` archive, `.eaf` archive, or unpacked Elyx folder with the unified validator:
```bash
python3 scripts/validate_plugin.py <path/to/plugin.elyx|elyx_dir>
```
The validator checks `refmap` and `metainfo` schemas, `id` and `requires` formats, explicit `assets/` and `wheels/` ZIP directory entries, locale file syntax, bundled wheel safety (`-none-any.whl` and path traversal), opaque binaries (`.pyc` without source, `.dex`, `.so`, encrypted entries), `.elyxbuilder/config.yml` obfuscation flags, and runs the full Python AST checks across every `.py` file.

Package an unpacked Elyx directory into a valid `.elyx` archive:
```bash
python3 scripts/package_elyx.py <path/to/elyx_dir> -o <output.elyx>
```
`package_elyx.py` validates the source directory first, excludes junk directories (`__pycache__`, `.git`, `.pytest_cache`, `.venv`), writes explicit ZIP directory entries for all directories including `assets/` and `wheels/`, and re-validates the resulting archive before exiting. Use `--force` only when intentionally packaging a directory that still has `ERROR` findings during debugging.

### Runtime imports, assets, and ElyxBuilder CLI
- Public Elyx runtime module:
  ```python
  import elyx
  from elyx import assets, metainfo, refmap, settings, strings
  ```
  - Read bundled binary files with `assets["preview.dex"].content_bytes()` or `elyx.assets.get("engine.dex").content_bytes()`.
  - Resolve localized strings with `strings["some_key"]` from `strings_<lang>.json` or `strings_<lang>.yml`.
  - Bundled `.dex` engines load via `dalvik.system.InMemoryDexClassLoader` or `DelegateLastClassLoader` (Android 14 and newer require `os.chmod(path, 0o444)` on extracted `.dex` files before loading).
- Optional upstream CLI (`ElyxBuilder`):
  - Install: `python -m pip install --upgrade ElyxBuilder`
  - Scaffold: `elyb new --gen --name "<Name>" --author <author>`
  - Build: `elyb build --ast --verbose --no-folder`
  - Live watch: `elyb watch`
  - `.elyxbuilder/config.yml` controls build output (`zipFormat`, `source`, `ignoreAll`, `compilationIgnore`, `obfuscationConfig`).

---

## 2. ADB DevServer and Debug Console (`13.5.0+`)

Requires Developer Mode and DevServer enabled in exteraGram settings.

> **Security caveat.** DevServer can read, overwrite, and delete installed plugins over loopback (`127.0.0.1:42690`). Keep DevServer enabled only during active local development, and turn it off afterward.

In SDK `1.4.7.2`, `dev_server.py` uses a blocking `selectors.select()` loop with a `socket.socketpair()` wakeup for clean shutdown (`STOP_JOIN_TIMEOUT = 2.0`; `ACCEPT_TIMEOUT` is defined but unused). `elyxcore/_importer.py` also adds `_module_under_dir()` and `invalidate_path_caches()` to remove stale top-level modules on unload. exteraGram `13.5.0` also ships an in-app **Debug Console** and remote debug/trace session (`extera_utils/debug_console.py`, `extera_utils/debug_session.py`, and Java `com.exteragram.messenger.plugins.debug.*`: `DebugConsoleController`, `DebugRemoteSession`, `TraceHook`, `TraceBuffer`, `TraceSite`).

### Setup
```bash
adb devices
adb forward tcp:42690 tcp:42690
```

### JSON protocol (`127.0.0.1:42690`, UTF-8 JSON)
Every request includes `"@"` (command name) and `"#"` (unique request ID):
- Single-file loop:
  1. `{"@": "ping", "#": "1"}`
  2. `{"@": "write_plugin", "#": "2", "plugin_id": "<id>", "content": "<full python source>"}`
  3. `{"@": "reload_plugin", "#": "3", "plugin_id": "<id>"}`
- Elyx loop: send `elyx_ping`, then `elyx_compare_folder`, then `elyx_changes`.

---

## 3. Repository publishing (`extera-plugins.json`)

When publishing to a Git-backed exteraGram plugin repository:
- Generate `extera-plugins.json` programmatically instead of hand-editing.
- Use relative file paths to the committed `.plugin` or `.elyx` artifacts.
- Keep `__id__` (or `id`) stable across releases and bump version numbers monotonically (`1.10.0 > 1.9.2`).
- Verify exact byte sizes and SHA-256 checksums match the committed files.
- Respect Telegram channel distribution size limits (2 MB for `.plugin`, 10 MB for archives).
