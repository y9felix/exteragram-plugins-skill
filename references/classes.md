# Telegram class indexes

Fields, methods, constructors and nested types of the classes plugins hook most, generated from exteraGram 13.2.2 (`b4d852f`, [exteraSquad/exteraGram](https://github.com/exteraSquad/exteraGram/tree/b4d852f48f2734a0bee1a74a0939be621612262a)).

How to use them:

* Search, don't read: open the class file and look for the member you need (`setTitle`, `didSetNewTheme`, `TL_messages_setTyping`). The files are large.
* Nested classes appear as `Outer$Inner`; use that form in `get_method` / `find_class` (`org.telegram.tgnet.TLRPC$User`).
* Parameter types are simple names. `get_method` needs fully qualified ones: `CharSequence` -> `java.lang.CharSequence`, `MessageObject` -> `org.telegram.messenger.MessageObject`, primitives stay `int`, `boolean`.
* Names come from source. The release APK is R8-optimised, so a member can be missing or inlined: check that `get_method` / `get_field` is not `None` and fall back (see [`xposed-and-java.md`](xposed-and-java.md)).
* For exteraGram's own plugin host and Python SDK source (not listed below), search [`exteragram-sdk/`](exteragram-sdk/) (`pysdk/` and `java/com/exteragram/messenger/plugins/`).

## Screens (fragments)

| Class | What it is |
|---|---|
| [`BaseFragment`](classes/BaseFragment.md) | base class of every screen · `org.telegram.ui.ActionBar.BaseFragment` · 13 KB |
| [`LaunchActivity`](classes/LaunchActivity.md) | the Activity; deep links, fragment stack · `org.telegram.ui.LaunchActivity` · 20 KB |
| [`ChatActivity`](classes/ChatActivity.md) | a chat screen · `org.telegram.ui.ChatActivity` · 121 KB |
| [`DialogsActivity`](classes/DialogsActivity.md) | chat list · `org.telegram.ui.DialogsActivity` · 38 KB |
| [`ProfileActivity`](classes/ProfileActivity.md) | user / chat profile · `org.telegram.ui.ProfileActivity` · 49 KB |

## Cells and views

| Class | What it is |
|---|---|
| [`ChatMessageCell`](classes/ChatMessageCell.md) | message bubble rendering · `org.telegram.ui.Cells.ChatMessageCell` · 74 KB |
| [`DialogCell`](classes/DialogCell.md) | chat list row · `org.telegram.ui.Cells.DialogCell` · 22 KB |
| [`ChatActivityEnterView`](classes/ChatActivityEnterView.md) | message input panel · `org.telegram.ui.Components.ChatActivityEnterView` · 53 KB |
| [`ActionBar`](classes/ActionBar.md) | top bar · `org.telegram.ui.ActionBar.ActionBar` · 18 KB |
| [`ActionBarMenu`](classes/ActionBarMenu.md) | top bar menu · `org.telegram.ui.ActionBar.ActionBarMenu` · 6 KB |
| [`ActionBarMenuItem`](classes/ActionBarMenuItem.md) | top bar menu item · `org.telegram.ui.ActionBar.ActionBarMenuItem` · 18 KB |
| [`RecyclerListView`](classes/RecyclerListView.md) | Telegram's RecyclerView · `org.telegram.ui.Components.RecyclerListView` · 31 KB |
| [`BackupImageView`](classes/BackupImageView.md) | image / sticker view · `org.telegram.ui.Components.BackupImageView` · 5 KB |
| [`UItem`](classes/UItem.md) | settings and list items · `org.telegram.ui.Components.UItem` · 11 KB |
| [`LayoutHelper`](classes/LayoutHelper.md) | layout params helpers · `org.telegram.ui.Components.LayoutHelper` · 5 KB |

## Dialogs and notifications

| Class | What it is |
|---|---|
| [`AlertDialog`](classes/AlertDialog.md) | alert dialogs · `org.telegram.ui.ActionBar.AlertDialog` · 15 KB |
| [`BottomSheet`](classes/BottomSheet.md) | bottom sheets · `org.telegram.ui.ActionBar.BottomSheet` · 19 KB |
| [`Bulletin`](classes/Bulletin.md) | bulletin view · `org.telegram.ui.Components.Bulletin` · 24 KB |
| [`BulletinFactory`](classes/BulletinFactory.md) | bulletin presets · `org.telegram.ui.Components.BulletinFactory` · 14 KB |
| [`Theme`](classes/Theme.md) | colours, theme keys, paints · `org.telegram.ui.ActionBar.Theme` · 108 KB |

## Data and controllers

| Class | What it is |
|---|---|
| [`MessageObject`](classes/MessageObject.md) | wrapper around TLRPC.Message · `org.telegram.messenger.MessageObject` · 54 KB |
| [`MessagesController`](classes/MessagesController.md) | app state, users, chats, requests · `org.telegram.messenger.MessagesController` · 85 KB |
| [`MessagesStorage`](classes/MessagesStorage.md) | local database · `org.telegram.messenger.MessagesStorage` · 34 KB |
| [`SendMessagesHelper`](classes/SendMessagesHelper.md) | sending messages and media · `org.telegram.messenger.SendMessagesHelper` · 45 KB |
| [`MediaDataController`](classes/MediaDataController.md) | stickers, drafts, entities · `org.telegram.messenger.MediaDataController` · 39 KB |
| [`ContactsController`](classes/ContactsController.md) | contacts · `org.telegram.messenger.ContactsController` · 10 KB |
| [`UserConfig`](classes/UserConfig.md) | current account · `org.telegram.messenger.UserConfig` · 5 KB |
| [`UserObject`](classes/UserObject.md) | user helpers (names, flags) · `org.telegram.messenger.UserObject` · 3 KB |
| [`ChatObject`](classes/ChatObject.md) | chat helpers (rights, types) · `org.telegram.messenger.ChatObject` · 16 KB |
| [`DialogObject`](classes/DialogObject.md) | dialog id helpers · `org.telegram.messenger.DialogObject` · 4 KB |
| [`FileLoader`](classes/FileLoader.md) | downloads and file paths · `org.telegram.messenger.FileLoader` · 13 KB |
| [`ImageLoader`](classes/ImageLoader.md) | image loading and cache · `org.telegram.messenger.ImageLoader` · 15 KB |
| [`ConnectionsManager`](classes/ConnectionsManager.md) | network, sendRequest · `org.telegram.tgnet.ConnectionsManager` · 17 KB |

## Infrastructure

| Class | What it is |
|---|---|
| [`NotificationCenter`](classes/NotificationCenter.md) | event ids and observers · `org.telegram.messenger.NotificationCenter` · 32 KB |
| [`AndroidUtilities`](classes/AndroidUtilities.md) | dp(), runOnUIThread, misc · `org.telegram.messenger.AndroidUtilities` · 36 KB |
| [`LocaleController`](classes/LocaleController.md) | strings, formatting · `org.telegram.messenger.LocaleController` · 24 KB |
| [`ApplicationLoader`](classes/ApplicationLoader.md) | application context · `org.telegram.messenger.ApplicationLoader` · 5 KB |
| [`SharedConfig`](classes/SharedConfig.md) | global settings · `org.telegram.messenger.SharedConfig` · 14 KB |
| [`Utilities`](classes/Utilities.md) | queues and Callback interfaces · `org.telegram.messenger.Utilities` · 10 KB |
| [`DispatchQueue`](classes/DispatchQueue.md) | background queue · `org.telegram.messenger.DispatchQueue` · 1 KB |

## Telegram API objects

| File | What it is |
|---|---|
| [`TLRPC`](classes/TLRPC.md) | every TL constructor and method with its fields: `org.telegram.tgnet.TLRPC` and `org.telegram.tgnet.tl.TL_*` (requests, updates, users, messages) · 325 KB |
