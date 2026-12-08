import ast
import pathlib
import unittest

PLUGIN_PATH = pathlib.Path(__file__).resolve().parent.parent / "RGC.plugin"


class FakeJInt:
    """Models Chaquopy's primitive java.jint wrapper, which cannot convert to java.lang.Object."""

    def __init__(self, value):
        self.value = int(value)

    def __int__(self):
        return self.value


class FakeInteger:
    """Models boxed java.lang.Integer, which IS a java.lang.Object."""

    TYPE = object()

    def __init__(self, value):
        self.value = int(value)

    def __int__(self):
        return self.value


class FakeMessageObject:
    def __init__(self, msg_id, service=False):
        self._id = msg_id
        self.isDateObject = False
        self.messageOwner = type("Owner", (), {"action": object() if service else None})()

    def getId(self):
        return self._id


class FakeJavaClass:
    def __init__(self, name, py_type, is_array=False, methods=None, fields=None):
        self._name = name
        self._py_type = py_type
        self._is_array = is_array
        self._methods = methods or {}
        self._fields = fields or ()

    def getName(self):
        return self._name

    def isArray(self):
        return self._is_array

    def isInstance(self, obj):
        return isinstance(obj, self._py_type)

    def isAssignableFrom(self, other):
        return other is self

    def getMethod(self, name, *types):
        m = self._methods.get((name, types))
        if m is None:
            raise AttributeError(f"NoSuchMethodError: {name}{types}")
        return m

    def getDeclaredField(self, name):
        for f in self._fields:
            if f.getName() == name:
                return f
        raise AttributeError(f"NoSuchFieldError: {name}")

    def getDeclaredFields(self):
        return self._fields

    def getSuperclass(self):
        return None


class FakeReflectMethod:
    """Models java.lang.reflect.Method.invoke(Object, Object...) in Chaquopy."""

    def __init__(self, fn):
        self._fn = fn
        self.invocations = 0

    def setAccessible(self, _flag):
        pass

    def invoke(self, target, *args):
        self.invocations += 1
        for arg in args:
            if isinstance(arg, FakeJInt):
                raise TypeError("cannot convert jint object to java.lang.Object")
        return self._fn(target, *[int(a) if isinstance(a, FakeInteger) else a for a in args])


class FakeSparseArray:
    """Models android.util.SparseArray<MessageObject> in Chaquopy."""

    def __init__(self, items):
        self._items = list(items)
        self.direct_calls = 0

    def size(self):
        self.direct_calls += 1
        return len(self._items)

    def valueAt(self, index):
        self.direct_calls += 1
        return self._items[int(index)]

    def getClass(self):
        return SPARSE_ARRAY_CLASS


class ReflectionOnlySparseArray:
    """Models a SparseArray-typed holder only accessible via reflection."""

    def __init__(self, items):
        self._items = list(items)

    def getClass(self):
        return REFLECTION_SPARSE_ARRAY_CLASS


class FakeJavaArray:
    """Models Chaquopy JavaArray (e.g. SparseArray<MessageObject>[2])."""

    def __init__(self, items):
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)

    def __getitem__(self, idx):
        return self._items[int(idx)]

    def getClass(self):
        return JAVA_ARRAY_CLASS


class FakeReflectArray:
    @staticmethod
    def getLength(arr):
        return len(arr._items)

    @staticmethod
    def get(arr, idx):
        return arr._items[int(idx)]


class FakeField:
    def __init__(self, name, ftype):
        self._name = name
        self._ftype = ftype

    def getName(self):
        return self._name

    def getType(self):
        return self._ftype


CHECKBOX_BASE_CLASS = FakeJavaClass("org.telegram.ui.Components.CheckBoxBase", object)
CHAT_MESSAGE_CELL_CLASS = FakeJavaClass(
    "org.telegram.ui.Cells.ChatMessageCell",
    object,
    fields=(FakeField("checkBox", CHECKBOX_BASE_CLASS),),
)


class FakeChatMessageCell:
    def __init__(self, msg, checkbox=None):
        self._msg = msg
        self.checkBox = checkbox

    def getClass(self):
        return CHAT_MESSAGE_CELL_CLASS

    def getMessageObject(self):
        return self._msg


class FakeChatActionCell:
    def __init__(self, msg):
        self._msg = msg

    def getMessageObject(self):
        return self._msg


class FakeListView:
    def __init__(self, cells):
        self._cells = list(cells)

    def getChildCount(self):
        return len(self._cells)

    def getChildAt(self, idx):
        return self._cells[idx]


class FakeActionBar:
    def __init__(self, active=True):
        self._active = active

    def isActionModeShowed(self):
        return self._active


class FakeChatActivity:
    def __init__(self, selected_ids=None, can_copy_ids=None, cells=(), action_mode_active=True):
        self.selectedMessagesIds = selected_ids
        self.selectedMessagesCanCopyIds = can_copy_ids
        self._list_view = FakeListView(cells)
        self._bar = FakeActionBar(action_mode_active)
        self.cleared = False

    def getActionBar(self):
        return self._bar

    def getChatListView(self):
        return self._list_view

    def clearSelectionMode(self):
        self.cleared = True


JAVA_ARRAY_CLASS = FakeJavaClass("[Landroid.util.SparseArray;", FakeJavaArray, is_array=True)
SPARSE_SIZE_METHOD = FakeReflectMethod(lambda target: len(target._items))
SPARSE_VALUE_AT_METHOD = FakeReflectMethod(lambda target, idx: target._items[idx])
SPARSE_ARRAY_CLASS = FakeJavaClass(
    "android.util.SparseArray",
    (FakeSparseArray, ReflectionOnlySparseArray),
    methods={
        ("size", ()): SPARSE_SIZE_METHOD,
        ("valueAt", (FakeInteger.TYPE,)): SPARSE_VALUE_AT_METHOD,
    },
)
REFLECTION_SPARSE_ARRAY_CLASS = SPARSE_ARRAY_CLASS


def load_selection_harness():
    """Extract and compile the real selection functions and methods from RGC.plugin."""
    source = PLUGIN_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)

    want_funcs = {
        "safe",
        "is_service",
        "_java_class",
        "_sel_msg_key",
        "_extract_msgs_from_holder",
        "selected_messages",
        "_to_int",
        "action_mode",
    }
    want_methods = {
        "_before_add_sel",
        "_after_add_sel",
        "_on_action_hidden",
        "_cb_field_name",
        "_cell_checked",
        "_sync_tracked_sel",
        "on_button",
    }

    extracted_nodes = []
    plugin_methods = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in want_funcs:
            extracted_nodes.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "QuotePlugin":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name in want_methods:
                    plugin_methods.append(item)

    bulletin_errors = []
    shown_sheets = []

    class FakeBulletinHelper:
        @staticmethod
        def show_error(msg):
            bulletin_errors.append(msg)

    class FakeSystem:
        @staticmethod
        def identityHashCode(obj):
            return id(obj)

    class FakeJClass:
        @staticmethod
        def forName(name):
            mapping = {
                "android.util.SparseArray": SPARSE_ARRAY_CLASS,
                "org.telegram.ui.Components.CheckBoxBase": CHECKBOX_BASE_CLASS,
            }
            if name in mapping:
                return mapping[name]
            raise ClassNotFoundError(name)

    class ClassNotFoundError(Exception):
        pass

    def fake_find_class(name):
        if name == "java.lang.reflect.Array":
            return FakeReflectArray
        return None

    def fake_get_private_field(obj, name):
        return getattr(obj, name, None)

    ns = {
        "MessageObject": FakeMessageObject,
        "ChatMessageCell": FakeChatMessageCell,
        "ChatActionCell": FakeChatActionCell,
        "Integer": FakeInteger,
        "jint": FakeJInt,
        "JClass": FakeJClass,
        "System": FakeSystem,
        "BulletinHelper": FakeBulletinHelper,
        "find_class": fake_find_class,
        "get_private_field": fake_get_private_field,
        "run_on_ui_thread": lambda fn, *a: fn(),
        "warn": lambda *a: None,
        "traceback": __import__("traceback"),
    }

    mod = ast.Module(body=extracted_nodes, type_ignores=[])
    ast.fix_missing_locations(mod)
    exec(compile(mod, str(PLUGIN_PATH), "exec"), ns)

    plugin_cls_ast = ast.ClassDef(
        name="TestQuotePlugin",
        bases=[],
        keywords=[],
        body=plugin_methods,
        decorator_list=[],
    )
    cls_mod = ast.Module(body=[plugin_cls_ast], type_ignores=[])
    ast.fix_missing_locations(cls_mod)
    exec(compile(cls_mod, str(PLUGIN_PATH), "exec"), ns)

    plugin = ns["TestQuotePlugin"]()
    plugin.tracked_sel = {}
    plugin._sel_depth = {}
    plugin._cb_field_cache = {}
    plugin.cell_fx = {}
    plugin.on_selection = lambda chat: plugin._sync_tracked_sel(chat)
    plugin.on_action_hidden = lambda chat: None
    plugin.show_sheet = lambda chat, msgs: shown_sheets.append((chat, msgs))

    return ns, plugin, bulletin_errors, shown_sheets


@unittest.skipUnless(PLUGIN_PATH.exists(), f"{PLUGIN_PATH.name} not present in workspace")
class SelectionFixTests(unittest.TestCase):
    def setUp(self):
        SPARSE_SIZE_METHOD.invocations = 0
        SPARSE_VALUE_AT_METHOD.invocations = 0
        self.ns, self.plugin, self.errors, self.sheets = load_selection_harness()

    def test_direct_sparse_array_extraction_slot_0_without_reflection(self):
        m1 = FakeMessageObject(101)
        m2 = FakeMessageObject(105)
        sa0 = FakeSparseArray([m2, m1])
        sa1 = FakeSparseArray([])
        chat = FakeChatActivity(selected_ids=FakeJavaArray([sa0, sa1]))

        msgs = self.ns["selected_messages"](chat)

        self.assertEqual([m.getId() for m in msgs], [105, 101])
        self.assertGreater(sa0.direct_calls, 0)
        self.assertEqual(SPARSE_VALUE_AT_METHOD.invocations, 0)

    def test_migrated_chat_slot_1_extraction_and_deduplication(self):
        m1 = FakeMessageObject(201)
        m2 = FakeMessageObject(202)
        sa0 = FakeSparseArray([])
        sa1 = FakeSparseArray([m1, m2, m1])
        chat = FakeChatActivity(selected_ids=FakeJavaArray([sa0, sa1]))

        msgs = self.ns["selected_messages"](chat)

        self.assertEqual([m.getId() for m in msgs], [201, 202])

    def test_reflection_fallback_passes_boxed_integer_not_jint(self):
        m1 = FakeMessageObject(301)
        m2 = FakeMessageObject(302)
        sa0 = ReflectionOnlySparseArray([m1, m2])
        chat = FakeChatActivity(selected_ids=FakeJavaArray([sa0]))

        msgs = self.ns["selected_messages"](chat)

        self.assertEqual([m.getId() for m in msgs], [301, 302])
        self.assertEqual(SPARSE_VALUE_AT_METHOD.invocations, 2)

    def test_null_checkbox_on_text_cell_preserves_tracked_selection_fallback(self):
        m1 = FakeMessageObject(401)
        cell = FakeChatMessageCell(m1, checkbox=None)
        chat = FakeChatActivity(selected_ids=None, can_copy_ids=None, cells=[cell], action_mode_active=True)

        param = type("Param", (), {"thisObject": chat, "args": (m1, False)})()
        self.plugin._before_add_sel(param)
        self.plugin._after_add_sel(param)

        self.assertIsNone(self.plugin._cell_checked(cell))

        self.plugin.on_button(chat)

        self.assertEqual(self.errors, [])
        self.assertEqual(len(self.sheets), 1)
        self.assertEqual([m.getId() for m in self.sheets[0][1]], [401])
        self.assertTrue(chat.cleared)

    def test_on_button_opens_sheet_sorted_for_selected_messages_and_handles_empty(self):
        m1 = FakeMessageObject(50)
        m2 = FakeMessageObject(12)
        m_svc = FakeMessageObject(30, service=True)
        chat = FakeChatActivity(
            selected_ids=FakeJavaArray([FakeSparseArray([m1, m2, m_svc]), FakeSparseArray([])]),
            action_mode_active=True,
        )

        self.plugin.on_button(chat)

        self.assertEqual(self.errors, [])
        self.assertEqual(len(self.sheets), 1)
        self.assertEqual([m.getId() for m in self.sheets[0][1]], [12, 30, 50])
        self.assertTrue(chat.cleared)

        empty_chat = FakeChatActivity(
            selected_ids=FakeJavaArray([FakeSparseArray([]), FakeSparseArray([])]),
            action_mode_active=True,
        )
        self.plugin.on_button(empty_chat)
        self.assertEqual(self.errors, ["Нет сообщений"])


if __name__ == "__main__":
    unittest.main()
