# UI, Settings, Bulletins, Dialogs, and Localization Reference

Load this reference when building or modifying plugin settings screens (`ui.settings`), toast notifications (`BulletinHelper`), dialogs (`AlertDialogBuilder`), custom Android/UItem views, or bilingual/localized text.

---

## 1. Settings Screen (`create_settings`)

Return a list of dataclasses from `ui.settings` inside `create_settings(self) -> List[Any]`:

```python
from ui.settings import Header, Divider, Switch, Selector, Input, Text, EditText, Custom
```

### Setting Item Reference

| Class | Key parameters | Notes |
| --- | --- | --- |
| `Header` | `text: str` | Section title header |
| `Divider` | `text: str = None` | Visual separator with optional footer caption (useful for privacy notices or usage notes) |
| `Switch` | `key: str`, `text: str`, `default: bool`, `subtext: str = None`, `icon: str = None`, `on_change: Callable = None`, `on_long_click: Callable = None`, `link_alias: str = None` | Boolean toggle persisted under `key` |
| `Selector` | `key: str`, `text: str`, `default: int`, `items: List[str]`, `icon: str = None`, `on_change: Callable = None`, `on_long_click: Callable = None`, `link_alias: str = None`, `dialog: bool = False` | Single-choice picker that stores the selected integer index; `dialog=True` (13.5.0+ / SDK 1.4.7.2+) opens a dialog instead of inline/dropdown |
| `Input` | `key: str`, `text: str`, `default: str = ""`, `subtext: str = None`, `icon: str = None`, `on_change: Callable = None`, `on_long_click: Callable = None`, `link_alias: str = None` | Dialog-based text input field |
| `EditText` | `key: str`, `hint: str`, `default: str = ""`, `multiline: bool = False`, `max_length: int = 256`, `mask: str = None`, `on_change: Callable = None` | Inline editable text box with optional input mask |
| `Text` | `text: str`, `subtext: str = None`, `icon: str = None`, `accent: bool = False`, `red: bool = False`, `on_click: Callable = None`, `on_long_click: Callable = None`, `create_sub_fragment: Callable = None`, `link_alias: str = None` | Action row, info row, or nested sub-page navigator |
| `Custom` | `item: UItem = None`, `view: View = None`, `factory: CustomSetting.Factory = None`, `factory_args: Any = None`, `on_click: Callable = None`, `on_long_click: Callable = None`, `create_sub_fragment: Callable = None`, `link_alias: str = None` | Embeds a native Android `View`, `UItem`, or `CustomSetting.Factory` |
| `SimpleSettingFactory` | `(create_view, bind_view, *, is_clickable=False, is_shadow=False, create_item=None, on_click=None, on_long_click=None, attached_view=None, equals=None, content_equals=None)` | Reusable factory returned via `factory(*args, create_sub_fragment=..., link_alias=...)`; call `factory.release()` in `on_plugin_unload` |

### Nested Sub-Fragments (`create_sub_fragment`)
Use `Text(..., create_sub_fragment=...)` to keep large settings screens clean without crowding the root page:

```python
Text(
    text="Advanced",
    subtext="Filters and rate limits",
    icon="msg_settings",
    link_alias="advanced_page",
    create_sub_fragment=lambda: [
        Header(text="Advanced"),
        Switch(key="strict_mode", text="Strict mode", default=False),
        Divider(text="Applies immediately."),
    ],
)
```

### Reading, Updating, and Refreshing Settings
- **Read:** `self.get_setting("key_name", default_value)`
- **Write:** `self.set_setting("key_name", new_value, reload_settings=False)`
- **Bulk import:** `self.import_settings(data_dict, reload_settings=True)`
- **Dynamic settings UI:** If toggling a `Switch` or changing a `Selector` shows or hides other items in `create_settings`, pass `reload_settings=True` or call `PluginsController.getInstance().loadPluginSettings(self.id)` on the UI thread:
  ```python
  def _on_mode_change(self, new_val):
      self.set_setting("advanced_mode", new_val, reload_settings=True)
  ```
- **Preserve backward compatibility:** When editing an existing `.plugin`, keep existing `key` names and types intact. If migrating a key, fall back to reading the old key before returning a default.

### Custom Settings (`Custom` and `SimpleSettingFactory`)
Two verified patterns exist in working plugins:
1. **Inline custom view (`Custom(view=...)`):** Construct a native Android/exteraGram view (such as `AltSeekbar` from `com.exteragram.messenger.preferences.components`) and keep a strong Python reference to any `dynamic_proxy` listener on `self` so Python GC does not collect it while Java holds a weak reference.
2. **Recyclable factory (`SimpleSettingFactory`):** Import from `ui.settings` with an `ImportError` fallback to `Custom(view=...)` on older SDKs. Construct once, cache on `self`, invoke directly in `create_settings()`, and call `factory.release()` in `on_plugin_unload`:
   ```python
   # create(context, list_view, current_account, class_guid, resources_provider) -> View
   # bind(view, item, divider, adapter, list_view)
   factory = SimpleSettingFactory(self._create_row, self._bind_row)
   return factory(link_alias="my_custom_row")
   ```

---

## 2. Notifications (`BulletinHelper`)

Use `BulletinHelper` from `ui.bulletin` for short, non-blocking bottom notifications. Always call on the Android UI thread:

```python
from android_utils import run_on_ui_thread
from ui.bulletin import BulletinHelper

def _notify_info(msg: str, fragment=None):
    run_on_ui_thread(lambda: BulletinHelper.show_info(msg, fragment) if fragment else BulletinHelper.show_info(msg))

def _notify_success(msg: str):
    run_on_ui_thread(lambda: BulletinHelper.show_success(msg))

def _notify_error(msg: str):
    run_on_ui_thread(lambda: BulletinHelper.show_error(msg))
```

Common methods:
- `BulletinHelper.show_info(message, fragment=None)`
- `BulletinHelper.show_success(message, fragment=None)`
- `BulletinHelper.show_error(message, fragment=None)`
- `BulletinHelper.show_with_button(text, icon_res_id, button_text, on_click, fragment=None)`

Bulletins truncate long strings. For multi-line error reports or full lists, fall back to `AlertDialogBuilder`.

---

## 3. Dialogs (`AlertDialogBuilder`)

Use `AlertDialogBuilder` from `ui.alert` for confirmations, progress indicators, and custom multi-field input forms. Always construct and show on the UI thread with a non-null `Activity` or `Context`:

### Dialog Types and Helpers
- Default / `AlertDialogBuilder.ALERT_TYPE_MESSAGE`: Standard message or custom-view dialog.
- `AlertDialogBuilder.ALERT_TYPE_SPINNER`: Indeterminate loading spinner (`set_cancelable(False)`, store builder reference, call `.dismiss()` when done).
- `AlertDialogBuilder.ALERT_TYPE_LOADING`: Determinate progress dialog supporting `builder.set_progress(percent_0_to_100)` and `builder.set_message(...)` updates on the UI thread.
- `builder.make_button_red(AlertDialogBuilder.BUTTON_POSITIVE)`: Highlights destructive confirmation buttons in red.
- `builder.set_view(android_view)`: Embeds a custom `LinearLayout` with `EditText` or other native Android widgets.

### Destructive Confirmation Template
```python
from android_utils import run_on_ui_thread, log
from client_utils import get_last_fragment
from ui.alert import AlertDialogBuilder

def show_confirm_dialog(title: str, message: str, on_confirm):
    def _show():
        try:
            fragment = get_last_fragment()
            activity = fragment.getParentActivity() if fragment else None
            if not activity:
                return
            builder = AlertDialogBuilder(activity)
            builder.set_title(title)
            builder.set_message(message)
            builder.set_positive_button("Delete", lambda b, w: (b.dismiss(), on_confirm()))
            builder.set_negative_button("Cancel", lambda b, w: b.dismiss())
            builder.make_button_red(AlertDialogBuilder.BUTTON_POSITIVE)
            builder.show()
        except Exception as e:
            log(f"[{__id__}] Dialog error: {e}")

    run_on_ui_thread(_show)
```

### Custom Input Dialog Pattern
```python
from android.widget import LinearLayout, EditText
from android.util import TypedValue
from org.telegram.messenger import AndroidUtilities

layout = LinearLayout(activity)
layout.setOrientation(LinearLayout.VERTICAL)
pad = AndroidUtilities.dp(16)
layout.setPadding(pad, pad // 2, pad, 0)

field = EditText(activity)
field.setHint("Enter value")
field.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16)
layout.addView(field, LinearLayout.LayoutParams(-1, -2))

builder = AlertDialogBuilder(activity)
builder.set_title("Input")
builder.set_view(layout)
builder.set_positive_button("OK", lambda d, _: (on_submit(str(field.getText()).strip()), d.dismiss()))
builder.set_negative_button("Cancel", lambda d, _: d.dismiss())
builder.show()
```

### Native Telegram UI Helpers (`BottomSheet`, `ItemOptions`, `Theme`, `getIdentifier`)
- **Bottom sheets and layouts:** Use `BottomSheet.Builder(activity)` (`org.telegram.ui.ActionBar.BottomSheet`) with `.setCustomView(root)` and `.create().show()`. Build rows with `LayoutHelper.createLinear(...)` / `createFrame(...)` (`org.telegram.ui.Components.LayoutHelper`) and theme colors via `Theme.getColor(key, fragment.getResourceProvider())` or `Theme.createSimpleSelectorRoundRectDrawable(...)`.
- **Floating context popups:** Build native anchored menus with `ItemOptions.makeOptions(container_view, resource_provider, anchor_view)` (`org.telegram.ui.Components.ItemOptions`), adding entries via `options.add(drawable_res_id, label, Runnable(cb))` and calling `options.show()`.
- **Safe dynamic resource lookup:** Avoid crashing when icon or string resource names differ across exteraGram builds:
  ```python
  res_id = context.getResources().getIdentifier("files_music", "drawable", context.getPackageName())
  drawable = context.getDrawable(res_id).mutate() if res_id != 0 else None
  ```
  For built-in Telegram strings, look up `getattr(R_string, key, 0)` and call `LocaleController.getString(key, res_id)` with a plain fallback dict.

---

## 4. Localization (i18n)

Check Telegram's active locale info first (`shortName`, `pluralLangCode`, `baseLangCode`), normalize `"ua"` to `"uk"`, then fall back to `getCurrentLocale()` and `Locale.getDefault()`:

```python
from java.util import Locale
from org.telegram.messenger import LocaleController

def _get_lang() -> str:
    try:
        info = LocaleController.getInstance().getCurrentLocaleInfo()
        for attr in ("shortName", "pluralLangCode", "baseLangCode"):
            val = getattr(info, attr, None)
            if val:
                code = str(val).lower().replace("_", "-").split("-")[0]
                return "uk" if code == "ua" else code
    except Exception:
        pass
    try:
        return str(LocaleController.getInstance().getCurrentLocale().getLanguage()).lower()
    except Exception:
        return str(Locale.getDefault().getLanguage()).lower() or "en"
```

Keep string lookup helpers simple (e.g., a dictionary keyed by `"ru"` / `"en"` with `.get(key, key)` fallback) so missing translations never raise `KeyError`.

---

## 5. Responsible UI Practices

- Ask for explicit confirmation before irreversible actions (bulk message deletion, clearing data, chat exports).
- Place a `Divider(text=...)` beneath external-API switches explaining what data leaves the device.
- Keep `on_click` callbacks fast: launch I/O on `client_utils.run_on_queue(..., PLUGINS_QUEUE)` and report completion via `BulletinHelper` on the UI thread.
