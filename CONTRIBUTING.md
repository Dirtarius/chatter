# Contributing to Chatter

Chatter is free software with one product rule: after the model is on the device, a conversation must not create an account, a network call, or a bill. Pull requests that add telemetry, a required login, or a hosted inference proxy will be closed.

## What helps

- Translations. English and Dutch live in `catalog/strings.json`. Add a language by copying both bundles and keeping the keys identical.
- Better readers for PDF and Word files, with tests. The current extractors are deliberately small and miss some real-world files.
- Device notes: which phone, how much RAM, which model, tokens per second, and whether the system killed the app. Put them in an issue. Do not paste private documents.
- Bug fixes for model selection, chunking, and retrieval. Those functions are the ones with tests. Change them there, in both `desktop/chatter` and `mobile/src/core`, and keep the tests green.

## What to install

Desktop tests need Python 3.11 or newer and nothing else.

```bash
python3 -m unittest discover -s desktop/tests -t desktop
```

Phone tests need Node.js 22.

```bash
cd mobile
npm ci --ignore-scripts
npm test
npm run typecheck
```

`npm ci` without `--ignore-scripts` also downloads llama.rn's prebuilt native libraries. That is what you want before `npm run android` or `npm run ios`. It is not required to run the logic tests.

Do not commit `.gguf` files, `node_modules`, or a filled data directory. Checksums for the pinned files live in `catalog/`.

## Code of conduct

Be direct and kind. No personal information belongs in the repo: use "Chatter Contributors" and do not add names, emails, or photos of maintainers.
