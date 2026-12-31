# Local brain

The terminal agent (`diablo`, `diablo-core run`, the Neovim plugin) can run on a model on the
same box, with no hub and no network. Nothing leaves the machine: the core talks to a server on
127.0.0.1 and never asks the hub for settings.

## How it works

`~/.config/diablo/config.toml` gets a `[local]` table:

```toml
[local]
model = "diablo-local"
# OpenAI compatible endpoint on this box. Ollama is http://127.0.0.1:11434/v1.
base_url = "http://127.0.0.1:8090/v1"
# always: every turn runs here, the hub is never asked.
# offline: the hub's brain while the hub answers, this model when it does not.
mode = "always"
# reasoning_effort for models that think: low, medium or high
reasoning = "medium"
```

With `[local]` set, `config::settings` hands the turn loop the same keys the hub would serve
(`llm_base_url`, `llm_model`, plus `brain.local`), so every rank resolves to the one local model.
A local brain gets a 30 minute request timeout and a one hour turn budget instead of 3 and 15
minutes, and its reasoning goes back into the history with each tool call.

## Who he is offline

A local model knows nothing of him by itself. While the hub answers, `diablo-core sync` fetches the
offline snapshot (`GET /v1/offline`, docs/api.md) and keeps it in
`~/.local/share/diablo/offline.json`, mode 600 (`DIABLO_OFFLINE_SNAPSHOT` moves it). banditshell's
launcher runs it every 15 minutes while the hub is up. Every new terminal session (`diablo-core
run`, the TUI, the Neovim panel) opens with the snapshot's `local` part: his character and the facts
about the owner, without the fleet's conversation. A client that wants the whole of him for a chat,
like the launcher when the hub is down, starts a session with `POST /sessions` and
`{"system": <the snapshot's prompt>}`.

## The local API

`diablo-core serve` listens on 127.0.0.1:8766 and serves the owner's own programs on the same box.

- The `Host` of a request is `127.0.0.1:<port>` or `localhost:<port>`, and an `Origin`, when there
  is one, is `http://` plus one of those. Anything else gets 403.
- Every request but `GET /health` carries `Authorization: Bearer <token>`. Without the right token
  the answer is 401.
- The core makes the token on its first start and keeps it for the next ones, in
  `~/.local/state/diablo/core/token` (mode 600, under `DIABLO_POOL_STATE_DIR` when that is set).
  Clients read the file for each request. A deleted token is made again when the core restarts.
- `GET /health` answers `{"ok": true}` while the core is up.

```bash
printf 'Authorization: Bearer %s\n' "$(cat ~/.local/state/diablo/core/token)" | curl -sf -H @- http://127.0.0.1:8766/sessions
```

The terminal talks to a core of the same user that answers `GET /health`. With an older core it
stops and says so in one line; `diablo-tui -R` closes the running core and starts the installed
one. Install `diablo-core` and `diablo-tui` together.

## The model (2026-12-09)

On a laptop with 22 GB of shared memory and a Radeon 860M, the pick is **Qwen4-35B-A3B** at
unsloth's UD-IQ2_XS quant: 35B parameters, 3B active per token, 13 GB of weights plus an 11.5 GB
n-gram table that stays on the SSD and is read on demand. Six agentic tasks through
`diablo-core run` (rename across files, fix a failing test, add a CLI flag, count with the
shell and write the answer, a Neovim style selection edit, a two file refactor), one run each:

| Model | Passed | Average per task | Where it ran |
|---|---|---|---|
| Qwen4-35B-A3B UD-IQ2_XS | 6/6 | 71 s | llama.cpp, Vulkan |
| Qwen3.5 9B Q4_K_M | 6/6 | 111 s | Ollama, CPU |
| gpt-oss-20b MXFP4 | 5/6 | 52 s | Ollama, CPU |
| Gemma4 8B Q4_K_M | 5/6 | 107 s | Ollama, CPU |

gpt-oss said it wrote a file it never wrote; Gemma4 replaced a whole file with the one function
it was asked to document. Qwen4 reads a prompt at about 140 tokens a second and writes at 8 to 11.

The flags that matter on an integrated Radeon:

- `--no-host`: without it the Vulkan backend pins the CPU side weights in GTT memory, runs out,
  and the device is lost.
- `-ngl 99 --n-cpu-moe 20`: attention and the experts of the last 20 layers on the GPU, the
  first 20 layers' experts on the CPU. All experts on the GPU does not fit in the 12 GB GTT.
- `--lazy-mode on -ot per_layer_token_embd=CPU`: the n-gram table is read from disk as needed.

## The server

`deploy/diablo-llm.service` runs llama-server on 127.0.0.1:8090 with the model aliased as
`diablo-local`. It reads `~/.config/diablo/llm.env`:

```sh
LLM_SERVER=/path/to/llama.cpp/build/bin/llama-server
LLM_MODEL=/path/to/model-00001-of-00002.gguf
LLM_ARGS="--ctx-size 32768 --jinja --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU --no-host -ngl 99 --n-cpu-moe 20 --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0"
LLM_IDLE=600
```

After `LLM_IDLE` seconds without a request the server lets the model go, and loads it again on
the next one, so the unit can stay enabled without holding the memory.

```bash
ln -sf ~/Projects/diablo/deploy/diablo-llm.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now diablo-llm
```

llama.cpp is built from source with Vulkan, so an integrated Radeon does the work:

```bash
git clone --depth 1 https://github.com/ggml-org/llama.cpp ~/.local/src/llama.cpp
cmake -S ~/.local/src/llama.cpp -B ~/.local/src/llama.cpp/build -DGGML_VULKAN=ON -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build ~/.local/src/llama.cpp/build -j --target llama-server
```

Arch without the `spirv-headers` package: clone KhronosGroup/SPIRV-Headers, install it to a
prefix and pass `-DCMAKE_PREFIX_PATH=<prefix>`.

Ollama works too: point `base_url` at it and create a model with a large enough context, since
its default of 4096 tokens cuts off the agent's history without saying so:

```bash
printf 'FROM gpt-oss:20b\nPARAMETER num_ctx 32768\n' > Modelfile && ollama create diablo-local -f Modelfile
```

## Neovim

`nvim/` is a plugin. With lazy.nvim:

```lua
return { dir = "~/Projects/diablo/nvim", name = "diablo", config = function() require("diablo").setup() end }
```

- `<leader>dd` in normal mode: a task about this file, with the cursor line.
- `<leader>dd` on a visual selection, or `:'<,'>Diablo <task>`: the selected lines go with it.
- `<leader>do` or `:DiabloOpen`: the full agent in a side split, in the project of this file.
- `<leader>dh` or `:DiabloToggle`: show or hide the panel on the right.

The task runs through `diablo-core run` in the file's git root. The panel starts hidden, online or
offline: while he works, a spinner and his name sit in the statusline (lualine when it is there),
then a tick or a cross for a few seconds. `<leader>dh` shows his steps in a split on the right, `q`
hides it again, and when he is done the buffers he changed reload. Each project keeps one
conversation on this box (`--session-file`, under Neovim's state folder), so a later task there
knows the earlier ones; a second task in the same project waits for the first. Nothing of it goes
to the hub's chat, its history or the phone.
