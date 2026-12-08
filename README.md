# exteraGram Plugins Skill

Agent skill, reference documentation, static validator, and test suite for building, auditing, modifying, and debugging exteraGram Python plugins (`.plugin` and `.elyx`).

## Repository Layout

```text
.
├── reference/exteragram-sdk/
│   ├── java/com/exteragram/messenger/plugins/
│   └── pysdk/
├── skills/plugins/
│   ├── SKILL.md
│   ├── references/
│   │   ├── elyx-and-devserver.md
│   │   ├── sdk-core.md
│   │   ├── security-and-audit.md
│   │   ├── ui-settings-dialogs.md
│   │   └── xposed-and-java.md
│   └── scripts/
│       └── validate_plugin.py
└── tests/
    ├── test_selection_fix.py
    └── test_validate_plugin.py
```

## Runtime Baseline

- Python 3.11 (Chaquopy v16)
- exteraGram `>=12.5.1` (`>=12.10.6` for recent UI/blur APIs, `>=13.1.1` for newer MainTabs/Material 3 hooks)
- Plugin SDK `>=1.4.4.3`

## Usage

### Validate a `.plugin` file

```bash
python3 skills/plugins/scripts/validate_plugin.py path/to/file.plugin
```

Exit code `0` means no `ERROR` findings (`WARN` and `AUDIT` items are printed for review).

### Run the test suite

```bash
python3 -m unittest discover -s tests -v
```

`tests/test_selection_fix.py` skips automatically unless `RGC.plugin` is placed in the repository root.

## References

- `skills/plugins/references/sdk-core.md`: `BasePlugin` lifecycle, event hooks, menu items, queues, and TL requests.
- `skills/plugins/references/ui-settings-dialogs.md`: Native settings controls, `AlertDialogBuilder`, `BottomSheet`, and `BulletinHelper`.
- `skills/plugins/references/xposed-and-java.md`: `hook_method`, `hook_all_methods`, `@hook_filters`, `find_class`, `dynamic_proxy`, and Chaquopy boxing rules.
- `skills/plugins/references/security-and-audit.md`: Privacy, anti-ban/FloodWait, fail-open hooks, and malicious pattern checks.
- `skills/plugins/references/elyx-and-devserver.md`: Multi-file `.elyx` packaging and DevServer workflows.
- `reference/exteragram-sdk/`: Upstream exteraGram Python SDK (`pysdk/`) and Android plugin host (`java/com/exteragram/messenger/plugins/`) from [exteraSquad/exteraGram](https://github.com/exteraSquad/exteraGram) for on-demand grep lookups.

## License

[GNU General Public License v3.0](LICENSE).

`reference/exteragram-sdk/` contains verbatim upstream source code from [exteraSquad/exteraGram](https://github.com/exteraSquad/exteraGram), redistributed under GPL-3.0 with original notices preserved.
