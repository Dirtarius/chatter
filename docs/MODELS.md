# Models

All four files are Apache-2.0. Chatter checks the SHA-256 before it will load a file, and it does not ship the weights.

| Id | File | Repository | Bytes | SHA-256 |
| --- | --- | --- | --- | --- |
| `qwen2.5-0.5b` | `qwen2.5-0.5b-instruct-q4_k_m.gguf` | [Qwen/Qwen2.5-0.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) | 491400032 | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` |
| `qwen2.5-1.5b` | `qwen2.5-1.5b-instruct-q4_k_m.gguf` | [Qwen/Qwen2.5-1.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) | 1117320736 | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |
| `qwen3-4b` | `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` | [unsloth/Qwen3-4B-Instruct-2507-GGUF](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF), base [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) | 2497281120 | `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597` |
| `qwen3-embedding-0.6b` | `Qwen3-Embedding-0.6B-Q8_0.gguf` | [Qwen/Qwen3-Embedding-0.6B-GGUF](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF) | 639150592 | `06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439` |

The 0.5B checksum above was recomputed from a downloaded file and matches the Git LFS id. The others are the Git LFS object ids published by those repositories.

Qwen does not publish an official GGUF of Qwen3-4B-Instruct-2507. The catalog uses Unsloth's Q4_K_M conversion of the official Apache-2.0 weights. That 2507 instruct model does not emit thinking tags. The older `Qwen/Qwen3-4B-GGUF` is a different checkpoint.

The embedding file is Q8_0 on purpose. Embedding quality drops faster than chat quality when the quantization is harsh. Until it is downloaded, search uses a local word index (hashed unigrams and bigrams) and the interface says so. The word index is good at finding a page that shares the words in the question. It is not semantic search.

## Which model the app picks

Total RAM, the number a phone reports, not free RAM:

| RAM | Automatic model |
| --- | --- |
| Under 4 GB | Qwen2.5 0.5B |
| 4 GB up to 8 GB | Qwen2.5 1.5B. Under 6 GB the 0.5B model is the safer override, and the app says so. |
| 8 GB and up | Qwen3 4B Instruct 2507 |
| Unreadable | Qwen2.5 1.5B |

An override is allowed. If the chosen model wants more RAM than the device reports, the app warns and still obeys. Context for the 4B model is 2048 tokens, or 4096 when RAM is at least 12 GB.

## Engine

Desktop inference is llama.cpp `llama-server` build **b12521** (the v1 line). CPU archives only, checksums in `catalog/engines.json`. The phone build uses [llama.rn](https://github.com/mybigday/llama.rn) 0.12.9, which links the same engine.
