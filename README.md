# Chatter

Kills the chatter. Keeps the conversation.

## Why I made this

This is my first time publishing a project like this. I built Chatter for myself: I use it to cut down on token costs. For simpler everyday tasks, all it needs is my laptop's own power, and my content stays mine.

## Status

The desktop app is tested and working. The phone app (Expo / React Native) is untested on real devices and emulators. Contributions are welcome.

Some people can talk for forty-five minutes without saying a thing, then glance over when the drinks arrive. A per-token bill is that person. The meter runs while the model chats, and you are the one who pays for the round. Chatter leaves him at home.

One download. Then the model lives on the phone, the radio can be off, and there is no account to bill.

**Tokens still happen. The invoice does not.** The model still splits a sentence into tokens and predicts the next ones. That is just how these things think. What disappears is the price: no per-token charge, no usage meter, no account. You pay with the battery and a slice of memory.

## What it is for

Chatter is a small offline assistant for the things people actually do with a chat box: ask, summarize, rewrite an email, translate between Dutch and English. The interface is in English and Dutch.

Small models invent confident facts. Asked where the Dutch government sits, Qwen2.5 0.5B answers "Amsterdam" with nothing else in the prompt. The government sits in The Hague. So Chatter answers from pages you import — PDF, Word, text, markdown, or a pasted note — and shows the passage it used. If the pages do not contain the answer, it is supposed to say so instead of guessing.

After the download, generation stays on the device. There is no account and no telemetry. See [docs/PRIVACY.md](docs/PRIVACY.md).

## Why the phone app is React Native

The phone app is Expo (React Native) plus [llama.rn](https://github.com/mybigday/llama.rn) 0.12.9, a binding around llama.cpp. PocketPal, an offline chat app already shipping on both stores, uses this same pairing, and llama.rn now documents an Expo config plugin, so the native path is a known one rather than a guess. The desktop app talks to the same engine through `llama-server`. One engine, two shells.

A web wrapper cannot run these GGUF files at a useful speed. A second native UI would split the project in half. Flutter's llama bindings are younger. The decisions that must not drift — which model fits the RAM, how a page is split, which passage is cited — are plain functions with tests on both sides, and they do not need a phone or a weight file to run.

## Repository

```
catalog/          pinned models, engine checksums, English and Dutch UI strings
desktop/          Python standard-library desk: CLI, local web page, llama-server
mobile/           Expo app (React Native + llama.rn)
examples/         two short notes used by the tests and the sample button
docs/             privacy notes and the model table
```

Model weights are not in git. `.gitignore` rejects `*.gguf`.

## Models

All four files are Apache-2.0 and downloaded from Hugging Face with a SHA-256 check. Details and the RAM table are in [docs/MODELS.md](docs/MODELS.md).

| RAM | Automatic pick |
| --- | --- |
| Under 4 GB | Qwen2.5 0.5B Instruct, Q4_K_M |
| 4 GB up to 8 GB | Qwen2.5 1.5B Instruct, Q4_K_M |
| 8 GB and up | Qwen3 4B Instruct 2507, Q4_K_M |

You can override the pick. If the model is larger than the device wants, Chatter warns and still does what you asked. Search uses Qwen3 Embedding 0.6B (Q8_0) once you download it. Until then it uses a local word index and says so on screen.

The desktop engine is llama.cpp `llama-server` build b12521. CPU builds only. Checksums are in `catalog/engines.json`.

## Desktop

Python 3.11 or newer. No pip packages.

```bash
cd desktop
python3 -m chatter serve
```

Open http://127.0.0.1:47331 . The page is one file, served by the app, with no remote font or script.

Try the sample without a model. It will quote the page instead of writing an answer:

```bash
python3 -m chatter import ../examples/the-hague.md
python3 -m chatter import ../examples/amsterdam-canals.md
python3 -m chatter ask "Where does the Dutch government sit?"
```

With a real model:

```bash
python3 -m chatter install-engine
python3 -m chatter download qwen2.5-0.5b
python3 -m chatter serve
```

`install-engine` and `download` keep the file only when the checksum matches. Models and the library live in `$XDG_DATA_HOME/chatter` or `~/.local/share/chatter`. Override with `--data-dir` or `CHATTER_DATA`.

The desk binds to `127.0.0.1`. Passing another host exposes your documents to whatever can reach that port.

Other commands: `models` (the automatic pick for this machine), `import`, `ask --mode summarize|rewrite|translate`. `--mock` runs a rehearsal stand-in so the page can be clicked without a weight file. The page labels it as a rehearsal.

## Phone

The app does not run inside Expo Go. llama.rn is native code, so you need a development build. Xcode for iOS, Android Studio for Android. The first `npm install` (without `--ignore-scripts`) downloads llama.rn's prebuilt native libraries and checks their hashes.

```bash
cd mobile
npm install
npx expo run:android   # or: npx expo run:ios
```

Bundle id `app.chatter.mobile` is a placeholder. Change it before a store build. The app asks how much RAM the phone has, because a store-safe JavaScript context cannot read that number by itself; pick 4, 6, 8, or 12 GB and it selects a model. Download stays on the device and is kept only when the SHA-256 matches `catalog/models.json`.

Logic tests do not need the native libraries:

```bash
cd mobile
npm ci --ignore-scripts
npm test
npm run typecheck
```

From the repo root, `make test` runs both suites.

## Tests

Desktop (`desktop/tests`, unittest): model bands, chunk overlap, the Hague-versus-canals retrieval, PDF and Word extraction, prompts, checksum failure, the HTTP desk.

Phone (`mobile/src/core/core.test.ts`, node:test): the same decisions, plus SHA-256 against Node's own hash so a download can be checked in chunks.

## What was verified here

On this machine, not on a phone:

- 31 desktop tests and 7 phone-core tests passed. `tsc --noEmit` passed.
- llama.cpp b12521 was downloaded, the checksum matched `catalog/engines.json`, and `llama-server` started.
- Qwen2.5 0.5B Instruct Q4_K_M was hashed and matched the catalog (`74a4da8c…`).
- With the sample note loaded, the model answered that the government sits in Den Haag and cited `the-hague.md`. About 67 tokens/s on this VM's CPU.
- The same model, with documents turned off, answered "Amsterdam".
- A summary of that same note still called The Hague the capital. The source card underneath showed the sentence that says Amsterdam is the capital. The citation is the check; a 0.5B model will still slip.
- A Dutch translation call returned through the same local server. A 0.5B model still mangles wording; the pipe works, the prose is not a professional translator.
- The web page's script parses, and the HTML does not reference a remote script or font.

Not verified: a real phone or emulator, an Android or iOS compile (this machine has no Android SDK and no Xcode), the 1.5B model, the 4B model, or the embedding model. Those downloads are implemented and checksum-pinned; they were not fetched here. Phone speed numbers from earlier research are not repeated, because they were not remeasured.

## Known gaps

- PDF reading handles simple text and FlateDecode streams. It does not apply ToUnicode maps, so some real PDFs come back empty. The app says the file had no readable text instead of pretending.
- The word index matches words. It will not find a page that only paraphrases the question. Download the embedding model for that.
- A page can still try to instruct the model. The prompt says sources are data. A small model will sometimes obey anyway. The citation is shown either way.
- The phone build has not been signed, listed, or run on a device. RAM is a choice you make in the model panel until a native memory API is wired in.
- llama.rn 0.12.9's own example tracks React Native 0.82. This app is Expo SDK 58 (React Native 0.88), which is what the current Expo template produced. If the native build fails on that skew, pin the Expo SDK whose React Native matches llama.rn's example and keep the JavaScript.

## Shipping to the stores

1. Run a development build on a 4 GB phone, a 6–8 GB phone, and one iPhone. Record tokens per second, time to first token, and whether the system kills the process. Adjust the RAM bands if the 1.5B or 4B model does not survive.
2. Replace the placeholder icon and bundle id. Confirm the binary has no analytics SDK.
3. Apple privacy nutrition labels and Play data safety: no data collected. Say that the model download is user-initiated and goes to Hugging Face.
4. Internal testing (TestFlight, Play internal track) with the three models and a PDF that is not one of the samples.
5. Only then: screenshots, a listing, and a price of zero.

## License

MIT. Copyright Chatter Contributors. See [LICENSE](LICENSE).

The models are Apache-2.0 and remain under their own license. llama.cpp and llama.rn are MIT. None of those licenses are changed by using them here.
