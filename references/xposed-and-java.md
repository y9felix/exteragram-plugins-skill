# Xposed, partial hooks, managed Java subclasses, and Chaquopy reference

Load this reference when hooking Telegram or Android Java classes, using partial hooks (`hook_call_site` and siblings), defining managed Java subclasses (`@java_subclass`, `jMVELoverride`, `jgetmethod`), calling Java reflection APIs, or writing Chaquopy bridge code (`jclass`, `dynamic_proxy`, `jint`, `jarray`). Matches SDK `1.4.7.2` while keeping older-SDK fallbacks for existing plugins.

---

## 1. Resolving Java classes and members (`hook_utils`)

### SDK `1.4.7.2` reflection and compatibility helpers
SDK `1.4.6.5+` adds superclass-walking reflection helpers in `hook_utils` that accept class names, primitive names (`"int"`, `"boolean[]"`), `find_class(...)` wrappers, or `java.lang.Class` objects. In SDK `1.4.7.2` (`13.5.0`), `find_class`, `_java_lang_class` fallback, and `_class_for_name` (including `[L.../...;` slash-to-dot array normalization) route through `extera_utils._tl_compat` when installed to alias legacy `TLRPC.*` / `org.telegram.tgnet.tl.*` names to `org.telegram.tlgen.*`. Partial hooks (`hook_call_site`, `hook_field_read`, `hook_field_write`, `hook_string_constant`, `hook_return_value`) validate that `occurrence` is an `int` (not `bool`) `>= -1`, reject `None` in `throw_to_caller` and `hook_string_constant`, convert `PartialChain.args` via `.toArray()`, and support constructors without `getReturnType()`. In `extera_utils/classes.py`, `Base.__init_subclass__` tracks proxy classes for cleanup and resolves ownership via `by_path=True`.
- `find_class(class_name)`. Returns a Chaquopy `jclass` proxy for calling constructors or static methods, or `None` if not found.
- `java_class(clazz)`. Returns the `java.lang.Class` object for reflection.
- `get_method(clazz, method_name, *param_types)`. Walks superclasses, sets `setAccessible(True)`, and returns the `Method` or `None`.
- `get_constructor(clazz, *param_types)`. Finds a declared constructor, sets `setAccessible(True)`, and returns it or `None`.
- `get_field(clazz, field_name)`. Walks superclasses, sets `setAccessible(True)`, and returns the `Field` or `None`.
- `get_private_field(obj, field_name)` and `set_private_field(obj, field_name, new_value)`. Walks superclasses on an instance.
- `get_static_private_field(clazz, field_name)` and `set_static_private_field(clazz, field_name, new_value)`. Walks superclasses on a class.

```python
from hook_utils import find_class, get_method, get_field

File = find_class("java.io.File")
f = File("/path/to/file")

# SDK 1.4.6.5: accepts primitive names, class names, or jclass objects
target_method = get_method("org.telegram.ui.ChatActivity", "onResume")
send_method = get_method("org.telegram.messenger.SendMessagesHelper", "sendMessage", "long", "boolean", "int")
```

### Compatibility fallback for older SDKs
When editing a plugin whose `__sdk_version__` or `__min_version__` predates `1.4.6.5`, `hook_utils.java_class` and `get_method` may not exist. Use a safe `java.lang.Class` resolver and pass Java primitive `.TYPE` classes (`Long.TYPE`, `Boolean.TYPE`, `Integer.TYPE`):

```python
from java import jclass
from java.lang import Boolean, Integer, Long
from hook_utils import find_class
from org.telegram.messenger import ApplicationLoader

def resolve_java_class(target_name: str):
    found = find_class(target_name)
    if found is not None:
        for candidate in (found, getattr(found, "getClass", lambda: None)()):
            if candidate is None:
                continue
            try:
                if str(candidate.getName()) == target_name:
                    return candidate
            except Exception:
                pass
    try:
        loader = ApplicationLoader.applicationContext.getClassLoader()
        return loader.loadClass(target_name)
    except Exception:
        try:
            return jclass("java.lang.Class").forName(target_name)
        except Exception:
            return None

cls = resolve_java_class("org.telegram.ui.SomeClass")
method = cls.getDeclaredMethod("exampleMethod", Long.TYPE, Boolean.TYPE, Integer.TYPE)
method.setAccessible(True)
```

Always check `cls is not None` and `method is not None`, and wrap reflection lookups in `try/except Exception` so an exteraGram update that renames an internal method fails open instead of crashing the app.

---

## 2. Chaquopy interop traps

1. **`Method.invoke(obj, *args)` rejects primitive wrappers (`jint`, `jlong`, `jboolean`).**
   Java's `Method.invoke(Object, Object...)` expects boxed `Object` varargs. Passing `jint(i)` raises `TypeError` in Chaquopy. Pass `java.lang.Integer(i)` or a plain Python `int`:
   ```python
   from java.lang import Integer

   # Correct
   val = method.invoke(target_obj, Integer(idx))
   val = method.invoke(target_obj, idx)

   # Wrong: raises TypeError in Chaquopy varargs
   val = method.invoke(target_obj, jint(idx))
   ```
   For variable-arity or zero-argument reflective calls, pass an explicit Java `Object[]` array via `jarray(jclass("java.lang.Object"))(boxed_args)`. When re-invoking a hooked method with one replaced argument, clone `param.args` with `java.util.Arrays.copyOf(param.args, len)` and mutate via `java.lang.reflect.Array.set(clone, idx, new_val)` to preserve Java boxing. Pass boxed `java.lang.Long(int(cid))` to `MessagesController.getChat(...)` and `getUser(...)`, and `Integer(mid)` to Java `ArrayList<Integer>` collections.

2. **Signed 32-bit Java `int` overflow (`>0x7FFFFFFF`).**
   Java `int` values range from `-0x80000000` to `0x7FFFFFFF`. Unsigned 32-bit ARGB color literals such as `0xFFFF0000` or `0xFF1E88E5` exceed `0x7FFFFFFF`, so Chaquopy fails to match `int` overloads or throws overflow errors when calling Android methods like `Paint.setColor`, `View.setBackgroundColor`, or `Color.alpha`. Convert them to signed 32-bit integers or parse from hex strings:
   ```python
   from android.graphics import Color

   def argb_int(value: int) -> int:
       return value - 0x100000000 if value > 0x7FFFFFFF else value

   paint.setColor(argb_int(0xFFFF0000))
   # Or use Color.parseColor("#FFFF0000")
   ```
   When passing a 64-bit Telegram ID or timestamp larger than `0x7FFFFFFF` to a Java `long` or `Object` parameter, wrap it explicitly with `java.lang.Long(val)` or `jlong(val)`.

3. **Returning primitives from hooks (`param.setResult`).**
   When overriding or short-circuiting a Java method whose return type is primitive (`int`, `boolean`, `long`), wrap the value with `jint(...)` or `jclass("java.lang.Integer")(...)` so Xposed unboxes it cleanly:
   ```python
   from java import jint
   param.setResult(jint(2))
   ```

4. **Java methods or fields colliding with Python keywords or `java.lang.Object`.**
   - Use `getattr` when a Java method matches a Python keyword (`from`, `in`, `is`, `import`, `lambda`, `global`):
     ```python
     inflater = getattr(LayoutInflater, "from")(context)
     ```
   - Use reflection when a Java field name collides with a `java.lang.Object` method (such as `SendMessageParams.notify` colliding with `Object.notify()`):
     ```python
     message_params.getClass().getField("notify").setBoolean(message_params, True)
     ```

5. **Inner classes (`$`), outer references (`this$0`), and superclass walks.**
   - Inner classes use `$`: `"org.telegram.ui.ChatActivity$ChatActivityAdapter"`, `"androidx.recyclerview.widget.RecyclerView$ViewHolder"`.
   - From an inner class instance, read the enclosing outer instance via `get_private_field(inner_obj, "this$0")`.
   - `getDeclaredField` and `getDeclaredMethod` only search the exact class. Use `hook_utils.get_private_field` or walk `cls = cls.getSuperclass()`.

6. **Keying Python dicts by Java object identity and avoiding View leaks.**
   Never use `id(java_obj)` or hold Android `View` or `Activity` references strongly in long-lived Python dicts or lists. Key metadata maps by `int(System.identityHashCode(java_obj))`, and track attached Android views with `java.lang.ref.WeakReference` or `java.util.WeakHashMap` so closed fragments can be garbage-collected.

7. **Keep strong Python references to `dynamic_proxy` listeners.**
   Android views and controllers often store listeners weakly. Keep active `dynamic_proxy` instances on `self` and clear them in `on_plugin_unload` so Python GC does not collect callbacks prematurely.

---

## 3. `MethodHook`, `BaseHook`, and `MethodReplacement`

Import from `base_plugin`:

```python
from base_plugin import BaseHook, MethodHook, MethodReplacement
```

- **Prefer `MethodHook`** when you inspect or adjust arguments (`before_hooked_method`) or return values (`after_hooked_method`). It composes cleanly with Telegram updates and other plugins.
- **Inline shortcut (`BaseHook` in SDK `1.4.6.5`).** `self.hook_method`, `self.hook_all_methods`, and `self.hook_all_constructors` also accept `before=`, `after=`, `before_filters=`, and `after_filters=` kwargs directly without defining a subclass (internally creating a fail-open `BaseHook`).
- **Use `MethodReplacement`** (`replace_hooked_method`) only when you must replace the entire method, and keep fallback behavior when the plugin setting is disabled.

### Fail-open `MethodHook` template
```python
from android_utils import log
from base_plugin import MethodHook

class SafeChatHook(MethodHook):
    def __init__(self, plugin):
        self.plugin = plugin

    def before_hooked_method(self, param):
        try:
            if not self.plugin.get_setting("enabled", True):
                return
            # param.thisObject: receiver instance (None for static methods)
            # param.args: Java Object[] of arguments
            # param.setResult(val): short-circuit the original method
        except Exception as e:
            log(f"[{__id__}] before_hooked_method error: {e}")
        finally:
            del param

    def after_hooked_method(self, param):
        try:
            if not self.plugin.get_setting("enabled", True):
                return
            # result = param.getResult()
            # param.setResult(modified_result)
        except Exception as e:
            log(f"[{__id__}] after_hooked_method error: {e}")
        finally:
            del param
```

Deleting `param` in `finally:` on high-frequency hooks releases JNI local references promptly and lowers GC pressure.

---

## 4. Hooking, priority, and unhooking

Register Java hooks in `on_plugin_load` and store every returned handle to unhook in `on_plugin_unload`:

```python
def on_plugin_load(self):
    try:
        method = get_method("org.telegram.ui.SomeClass", "targetMethod", "boolean")
        if method is None:
            log(f"[{__id__}] Method not found; skipping Java hook")
            return
        handle = self.hook_method(method, SafeChatHook(self), priority=0)
        if handle:
            self._hook_handles.append(handle)
    except Exception as e:
        log(f"[{__id__}] Failed to install hook: {e}")

def on_plugin_unload(self):
    for handle in self._hook_handles:
        try:
            self.unhook_method(handle)
        except Exception as e:
            log(f"[{__id__}] Failed to unhook: {e}")
    self._hook_handles.clear()
```

- `self.hook_all_methods(cls_or_name, "methodName", hook, priority=0)` hooks every overload of `methodName` and returns a list of handles. Normalize before extending `self._hook_handles` so `on_plugin_unload` unhooks every handle.
- **Cross-version method discovery.** When Telegram changes parameter counts across forks, scan `cls.getDeclaredMethods()`, skip `lambda$` and `access$` synthetic methods, and match by method name plus expected parameter types or arity.
- **Common `LaunchActivity` and `Browser` hooks (especially for builds below `12.6.4` without `IntentsManager`).**
  - File or image picker: start `Intent(Intent.ACTION_GET_CONTENT)` via `activity.startActivityForResult(..., req_code)` and hook `LaunchActivity.onActivityResult` to read `param.args[2].getData()` when `req_code` and `resultCode == -1` match.
  - Custom `tg://` links on older builds: hook `Browser.openUrl` and `LaunchActivity.handleIntent`, intercept your custom URI prefix with `param.setResult(None)`, and dispatch via `run_on_ui_thread`.

---

## 5. Partial hooks (`hook_call_site` and siblings, SDK `1.4.6.5`)

Partial hooks rewrite a single call site, field access, string constant, or return instruction inside one enclosing Java method instead of hooking a hot method globally across the whole app. They require an exteraGram build that ships `com.exteragram.hook.ExteraHook` and `PluginsController.addPartialHook` (otherwise `BasePlugin` raises `PluginError`).

### Available `BasePlugin` partial hook methods
- `self.hook_call_site(in_method, callee, callback, occurrence=-1, priority=None)`. Intercepts calls to `callee` made from inside `in_method` only.
- `self.hook_field_read(in_method, field, callback, occurrence=-1, priority=None)`. Intercepts reads of `field` inside `in_method`; `chain.proceed()` returns the stored value.
- `self.hook_field_write(in_method, field, callback, occurrence=-1, priority=None)`. Intercepts writes of `field` inside `in_method`; `chain.proceed(new_value)` stores a different value, while skipping `proceed` cancels the write.
- `self.hook_string_constant(in_method, text, callback, occurrence=-1, priority=None)`. Replaces the string literal `text` inside `in_method` with the callback's return value.
- `self.hook_return_value(in_method, callback, occurrence=-1, priority=None)`. Filters values returned by return instructions of `in_method`.
- `self.unhook_partial(handle)`. Removes a partial hook during `on_plugin_unload`.

`occurrence` selects one match by 0-based bytecode order, or `-1` for all occurrences inside `in_method`.

### `PartialChain` callback interface
The `callback(chain: PartialChain)` receives one `PartialChain` object per interception:
- `chain.this_object`. Receiver of the hooked call or owner of the field (`None` for static calls or fields).
- `chain.caller`. The `this` of `in_method` (`None` if `in_method` is static).
- `chain.args` and `chain.arg(index)`. Arguments passed to the call site, `[value]` for field writes and instruction hooks.
- `chain.proceed(*args)`. Runs the original instruction with original arguments when called empty, or with replacement arguments when passed matching arity (primitives are converted automatically using the Java parameter types).
- `chain.throw_to_caller(throwable)`. Throws a Java `Throwable` back to the caller.

```python
from hook_utils import get_method

class TargetedCallSitePlugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self._partial_handles = []

    def on_plugin_load(self):
        try:
            in_method = get_method("org.telegram.ui.ChatActivity", "createView", "android.content.Context")
            callee = get_method("android.widget.TextView", "setText", "java.lang.CharSequence")
            handle = self.hook_call_site(in_method, callee, self._on_set_text, occurrence=0)
            if handle:
                self._partial_handles.append(handle)
        except Exception as e:
            self.log(f"Partial hook unavailable or failed: {e}")

    def _on_set_text(self, chain):
        try:
            if not self.get_setting("enabled", True):
                return chain.proceed()
            text = chain.arg(0)
            return chain.proceed(text)
        except Exception as e:
            self.log(f"Partial hook error: {e}")
            return chain.proceed()

    def on_plugin_unload(self):
        for handle in self._partial_handles:
            try:
                self.unhook_partial(handle)
            except Exception as e:
                self.log(f"Failed to unhook partial: {e}")
        self._partial_handles.clear()
```

---

## 6. Managed Java subclasses (`extera_utils.classes`)

When a plugin needs to subclass a Java class (such as a Telegram `View`, `RecyclerView.Adapter`, `CustomSetting.Factory`, or `XC_MethodHook`) with typed Java fields, getters, setters, or native-speed overrides, use `extera_utils.classes` instead of manual `DexMaker` boilerplate.

```python
from extera_utils.classes import (
    Base,
    java_subclass,
    jconstructor,
    jfield,
    jgetmethod,
    jmethod,
    jMVELmethod,
    jMVELoverride,
    joverload,
    joverride,
    jpreconstructor,
    jsetmethod,
)
```

### Core decorators and descriptors
- `@java_subclass(BaseJavaClass, *interfaces, custom_name=None)` (alias for `Base.extends`). Binds a Python class inheriting from `Base` to a dynamically generated Java subclass via `ClassProxy`.
- `jfield(field_type, *, default=..., modifiers="public", methods=None)`. Declares a Java field on the generated subclass and synchronizes Python attribute reads and writes with the Java instance.
- `jgetmethod(name=None, *, modifiers="public")` and `jsetmethod(name=None, *, modifiers="public")`. Passed inside `jfield(..., methods=[...])` to generate native Java getter and setter methods without crossing into Python. Default names follow JavaBean rules (`is<Field>` for booleans, `get<Field>` for other types, `set<Field>` for setters).
- `@joverride(name=None, arg_types=None)` and `@joverload(name, arg_types)`. Overrides a Java superclass method in Python. Call `super().<method>(...)` inside the Python override to invoke the Java `SUPER_<name>` bridge.
- `@jmethod(return_type, arg_types)` (or inferred from type annotations). Declares a new Java method implemented in Python.
- `jMVELoverride(*signature, code, arguments=None, arg_types=None, modifiers="public", name=None)` (also exported as `jmveloverride`) and `jMVELmethod(code=..., return_type=..., arguments=..., ...)` (also `jmvelmethod`). Generates a Java override or method evaluated by MVEL directly on the JVM without crossing Chaquopy into Python. Ideal for hot callbacks such as `equals`, `isEnabled`, or simple view state checks.
- `@jconstructor(arg_types=...)` and `@jpreconstructor(arg_types=...)`. Hook Java post-construction and pre-construction argument transformation.
- `Cls.new_instance(*java_ctor_args, init_args=None)`. Creates the Java instance and attaches the Python peer. Access the underlying Java object via `peer.java` (or `peer.this`). Call `Cls.new_java_instance(*args)` when you only need the raw Java object.
- `peer.jrelease()` and `on_release(self)`. Call `peer.jrelease()` during `on_plugin_unload` to detach the Python peer and run cleanup in `on_release(self)`.

```python
from java.lang import Object, String
from extera_utils.classes import Base, java_subclass, jfield, jgetmethod, jsetmethod, jMVELoverride, joverride

@java_subclass(Object, custom_name="TagHolder")
class TagHolder(Base):
    label = jfield(
        String,
        default="",
        methods=[jgetmethod("getLabel"), jsetmethod("setLabel")],
    )
    active = jfield("boolean", default=True, methods=[jgetmethod(), jsetmethod()])

    # Runs inside JVM via MVEL without crossing into Python
    toString = jMVELoverride(code='return "TagHolder(" + this.label + ")";')

    @joverride("hashCode")
    def hashCode(self):
        return super().hashCode()

holder = TagHolder.new_instance()
holder.setLabel("pinned")
java_obj = holder.java
# On unload:
holder.jrelease()
```

---

## 7. Performance: `@hook_filters` on hot Java methods

Crossing the Java-to-Python bridge on high-frequency methods (`onDraw`, `dispatchTouchEvent`, `setText`, `RecyclerView.onBindViewHolder`, message cell layout) causes UI lag if left unfiltered.

Import `HookFilter` and `hook_filters` from `base_plugin` (not `hook_utils`) so irrelevant calls short-circuit natively in Java before entering Python:

```python
from base_plugin import HookFilter, MethodHook, hook_filters

class FilteredHook(MethodHook):
    @hook_filters(
        HookFilter.ArgumentNotNull(0),
        HookFilter.Condition("param.thisObject != null"),
    )
    def before_hooked_method(self, param):
        ...

    @hook_filters(HookFilter.RESULT_NOT_NULL)
    def after_hooked_method(self, param):
        ...
```

Available `HookFilter` helpers in `base_plugin`:
- Enum values: `RESULT_IS_NULL`, `RESULT_IS_TRUE`, `RESULT_IS_FALSE`, `RESULT_NOT_NULL`.
- Static constructors: `ResultIsInstanceOf(clazz)`, `ResultEqual(value)`, `ResultNotEqual(value)`, `ArgumentIsNull(idx)`, `ArgumentNotNull(idx)`, `ArgumentIsTrue(idx)`, `ArgumentIsFalse(idx)`, `ArgumentIsInstanceOf(idx, clazz)`, `ArgumentEqual(idx, value)`, `ArgumentNotEqual(idx, value)`, `Condition(mvel_expr, object=None)`, and `Or(*filters)`.

### Rules for hot hooks
1. Check whether a higher-level SDK hook (`on_send_message_hook`, `add_intent_hook`, `MenuItemData`) or a targeted `hook_call_site` solves the task before hooking a hot method globally.
2. Never run I/O, JSON serialization, regex compilation, or setting writes inside a hot Java hook. Cache compiled regexes and settings in memory and refresh them in `on_change` callbacks.
3. Grep `references/classes.md` -> `references/classes/<Class>.md` (exteraGram `13.5.0` source indexes) for exact field, method, overload, and `Outer$Inner` names, and check `references/exteragram-sdk/java/com/exteragram/messenger/plugins/hooks/` for host hook behavior. Always null-check `get_method` / `get_field` because release APKs are R8-optimized.

---

## 8. Common mistakes observed in real plugins

Scan of 589 real `.plugin`/`.elyx`/`.eaf` files (560 `.plugin`, 22 `.elyx`, 7 `.eaf`):

| Issue | Observed count | Fix |
| --- | --- | --- |
| `MethodHook` callbacks missing `try/except` | 366 warnings | Wrap `before_hooked_method`, `after_hooked_method`, `replace_hooked_method` in `try/except Exception` |
| Event hook missing `try/except` | 98 warnings | Wrap body and return `HookResult()` in `except` |
| Missing `on_plugin_unload` cleanup | 98 warnings | Release raw hooks, threads, timers, `SimpleSettingFactory`, `@java_subclass` |
| `async def` in synchronous plugin | 80 warnings | Use `client_utils.run_on_queue(..., PLUGINS_QUEUE)` or a daemon thread |
| Event hook returning `None` or falling through | 33 warnings | Return `HookResult()` explicitly on every exit path |
| `jint`/`jlong` passed to `Method.invoke` | 25 warnings | Pass boxed `java.lang.Integer`/`Long` or plain Python `int` |
| Unsigned ARGB literal `> 0x7FFFFFFF` | 18 warnings | Convert via `val - 0x100000000` or `Color.parseColor(...)` |
| Blocking `requests.*` directly inside hook | 5 warnings | Dispatch via `run_on_queue(..., PLUGINS_QUEUE)` |
| Event hook defined without `add_hook` / `add_on_send_message_hook` | 4 errors | Register explicitly in `on_plugin_load` |
| `android_utils.R.drawable` misuse | 1 warning | Import `org.telegram.messenger.R` for resources; alias `android_utils.R as Runnable` |
