# Telegram class indexes

Fields, methods, constructors and nested types of the classes plugins hook most, generated from exteraGram 13.5.0 (`216aa7d`, [exteraSquad/exteraGram](https://github.com/exteraSquad/exteraGram/tree/216aa7de4398173b2b7e484e08aba1a81300f521)).

> In exteraGram 13.5.0, many TL types and request methods moved to build-time generated `org.telegram.tlgen.*` (`TLGen_*`, `TLMethod_*`) and `org.telegram.tgnet.TLEnumObject`. SDK `1.4.7.2` ships `extera_utils._tl_compat` as a runtime compatibility shim.

How to use them:

* Search, don't read: open the class file and look for the member you need (`setTitle`, `didSetNewTheme`, `TL_messages_setTyping`). The files are large.
* Nested classes appear as `Outer$Inner`; use that form in `get_method` / `find_class` (`org.telegram.tgnet.TLRPC$User`).
* Parameter types are simple names. `get_method` needs fully qualified ones: `CharSequence` -> `java.lang.CharSequence`, `MessageObject` -> `org.telegram.messenger.MessageObject`, primitives stay `int`, `boolean`.
* Names come from source. The release APK is R8-optimised, so a member can be missing or inlined: check that `get_method` / `get_field` is not `None` and fall back (see [`xposed-and-java.md`](xposed-and-java.md)).
* For exteraGram's own plugin host and Python SDK source (not listed below), search [`exteragram-sdk/`](exteragram-sdk/) (`pysdk/` and `java/com/exteragram/messenger/plugins/`).

## Screens (fragments)

| Class | What it is |
|---|---|
| [`BaseFragment`](classes/BaseFragment.md) | base class of every screen · `org.telegram.ui.ActionBar.BaseFragment` · 15 KB |
| [`LaunchActivity`](classes/LaunchActivity.md) | the Activity; deep links, fragment stack · `org.telegram.ui.LaunchActivity` · 22 KB |
| [`ChatActivity`](classes/ChatActivity.md) | a chat screen · `org.telegram.ui.ChatActivity` · 127 KB |
| [`DialogsActivity`](classes/DialogsActivity.md) | chat list · `org.telegram.ui.DialogsActivity` · 39 KB |
| [`ProfileActivity`](classes/ProfileActivity.md) | user / chat profile · `org.telegram.ui.ProfileActivity` · 51 KB |

## Cells and views

| Class | What it is |
|---|---|
| [`ChatMessageCell`](classes/ChatMessageCell.md) | message bubble rendering · `org.telegram.ui.Cells.ChatMessageCell` · 87 KB |
| [`DialogCell`](classes/DialogCell.md) | chat list row · `org.telegram.ui.Cells.DialogCell` · 22 KB |
| [`ChatActivityEnterView`](classes/ChatActivityEnterView.md) | message input panel · `org.telegram.ui.Components.ChatActivityEnterView` · 80 KB |
| [`ActionBar`](classes/ActionBar.md) | top bar · `org.telegram.ui.ActionBar.ActionBar` · 19 KB |
| [`ActionBarMenu`](classes/ActionBarMenu.md) | top bar menu · `org.telegram.ui.ActionBar.ActionBarMenu` · 6 KB |
| [`ActionBarMenuItem`](classes/ActionBarMenuItem.md) | top bar menu item · `org.telegram.ui.ActionBar.ActionBarMenuItem` · 19 KB |
| [`RecyclerListView`](classes/RecyclerListView.md) | Telegram's RecyclerView · `org.telegram.ui.Components.RecyclerListView` · 31 KB |
| [`BackupImageView`](classes/BackupImageView.md) | image / sticker view · `org.telegram.ui.Components.BackupImageView` · 6 KB |
| [`UItem`](classes/UItem.md) | settings and list items · `org.telegram.ui.Components.UItem` · 12 KB |
| [`LayoutHelper`](classes/LayoutHelper.md) | layout params helpers · `org.telegram.ui.Components.LayoutHelper` · 6 KB |

## Dialogs and notifications

| Class | What it is |
|---|---|
| [`AlertDialog`](classes/AlertDialog.md) | alert dialogs · `org.telegram.ui.ActionBar.AlertDialog` · 20 KB |
| [`BottomSheet`](classes/BottomSheet.md) | bottom sheets · `org.telegram.ui.ActionBar.BottomSheet` · 20 KB |
| [`Bulletin`](classes/Bulletin.md) | bulletin view · `org.telegram.ui.Components.Bulletin` · 25 KB |
| [`BulletinFactory`](classes/BulletinFactory.md) | bulletin presets · `org.telegram.ui.Components.BulletinFactory` · 15 KB |
| [`Theme`](classes/Theme.md) | colours, theme keys, paints · `org.telegram.ui.ActionBar.Theme` · 107 KB |

## Data and controllers

| Class | What it is |
|---|---|
| [`MessageObject`](classes/MessageObject.md) | wrapper around TLRPC.Message · `org.telegram.messenger.MessageObject` · 56 KB |
| [`MessagesController`](classes/MessagesController.md) | app state, users, chats, requests · `org.telegram.messenger.MessagesController` · 82 KB |
| [`MessagesStorage`](classes/MessagesStorage.md) | local database · `org.telegram.messenger.MessagesStorage` · 37 KB |
| [`SendMessagesHelper`](classes/SendMessagesHelper.md) | sending messages and media · `org.telegram.messenger.SendMessagesHelper` · 46 KB |
| [`MediaDataController`](classes/MediaDataController.md) | stickers, drafts, entities · `org.telegram.messenger.MediaDataController` · 40 KB |
| [`ContactsController`](classes/ContactsController.md) | contacts · `org.telegram.messenger.ContactsController` · 10 KB |
| [`UserConfig`](classes/UserConfig.md) | current account · `org.telegram.messenger.UserConfig` · 6 KB |
| [`UserObject`](classes/UserObject.md) | user helpers (names, flags) · `org.telegram.messenger.UserObject` · 4 KB |
| [`ChatObject`](classes/ChatObject.md) | chat helpers (rights, types) · `org.telegram.messenger.ChatObject` · 17 KB |
| [`DialogObject`](classes/DialogObject.md) | dialog id helpers · `org.telegram.messenger.DialogObject` · 4 KB |
| [`FileLoader`](classes/FileLoader.md) | downloads and file paths · `org.telegram.messenger.FileLoader` · 15 KB |
| [`ImageLoader`](classes/ImageLoader.md) | image loading and cache · `org.telegram.messenger.ImageLoader` · 16 KB |
| [`ConnectionsManager`](classes/ConnectionsManager.md) | network, sendRequest · `org.telegram.tgnet.ConnectionsManager` · 17 KB |

## Infrastructure

| Class | What it is |
|---|---|
| [`NotificationCenter`](classes/NotificationCenter.md) | event ids and observers · `org.telegram.messenger.NotificationCenter` · 27 KB |
| [`AndroidUtilities`](classes/AndroidUtilities.md) | dp(), runOnUIThread, misc · `org.telegram.messenger.AndroidUtilities` · 36 KB |
| [`LocaleController`](classes/LocaleController.md) | strings, formatting · `org.telegram.messenger.LocaleController` · 25 KB |
| [`ApplicationLoader`](classes/ApplicationLoader.md) | application context · `org.telegram.messenger.ApplicationLoader` · 6 KB |
| [`SharedConfig`](classes/SharedConfig.md) | global settings · `org.telegram.messenger.SharedConfig` · 14 KB |
| [`Utilities`](classes/Utilities.md) | queues and Callback interfaces · `org.telegram.messenger.Utilities` · 11 KB |
| [`DispatchQueue`](classes/DispatchQueue.md) | background queue · `org.telegram.messenger.DispatchQueue` · 2 KB |
| [`DispatchQueue2`](classes/DispatchQueue2.md) | background queue (13.5.0+) · `org.telegram.messenger.DispatchQueue2` · 2 KB |

## Telegram API objects

| File | What it is |
|---|---|
| [`TLRPC`](classes/TLRPC.md) | every TL constructor and method with its fields: `org.telegram.tgnet.TLRPC` and `org.telegram.tgnet.tl.TL_*` (requests, updates, users, messages) · 87 KB |
