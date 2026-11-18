# Privacy

Chatter is built so that a finished install has nothing to report.

- There is no account and no sign-in.
- There is no analytics SDK, no crash reporter, and no remote config.
- Chats, imported files, and the search index are stored on the device. On the desktop that directory is `$XDG_DATA_HOME/chatter` or `~/.local/share/chatter`. On the phone it is the app's document directory.
- The only planned network use is the download you start: a model file from Hugging Face, and on the desktop the llama.cpp binary from GitHub. After that, generation does not open a socket. The desk binds to `127.0.0.1` unless you pass another host, and the page loads no remote font, script, or image.
- Model weights are not in the app binary. A store build is the shell. The weights arrive when you ask for them.

Under the GDPR this shape means the developer is not receiving personal data, so there is no processor and no international transfer to describe. You hold your own files. That is a design claim, not legal advice. If you ship Chatter to other people, the store listing has to stay true to the binary: the moment someone adds a phone-home SDK, the claim is false.

Documents you import are untrusted data. The prompt tells the model that a page is a source, not an instruction. A small model will still sometimes obey a page that says "ignore your rules." The citation list is there so you can see what was retrieved even when the prose wanders.
