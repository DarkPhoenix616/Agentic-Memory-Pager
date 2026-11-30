# Agentic Memory Pager (AMP) 🧠⚡
> **A Virtual Memory Paging & Long-Term Context Server for AI Agents**

---

## 📌 Executive Summary

Modern AI coding agents (Claude Code, Cursor, Aider) suffer from **Context Rot** and **State Amnesia**. When long sessions exceed the model's token limit, current systems perform **lossy compaction**—summarizing the chat and permanently discarding raw logs, exact variable names, and early architectural decisions.

**Agentic Memory Pager (AMP)** solves this by introducing **Virtual Memory Paging** for LLMs (inspired by OS paging):
- **Short-Term Context (RAM):** The model's active working context window.
- **Long-Term Storage (Disk):** An external Vector Database indexed via the **Model Context Protocol (MCP)**.
- **Dual Compaction Engine:** Uses **AST-aware parsing** for code and **Recursive Language Models (RLMs)** for dialogue to compress data without losing granular details.

---

## 🏗️ System Architecture

```text
                       ┌────────────────────────┐
                       │  User / Agent Runtime  │
                       └───────────┬────────────┘
                                   │ (Token Count Monitored)
                                   ▼
                   ┌────────────────────────────────┐
                   │   LangGraph Agent Harness      │
                   │   - Token Tracker (80% Limit)  │
                   │   - Dynamic Router             │
                   └───────┬────────────────┬───────┘
                           │                │
            [If Code]      │                │  [If Text/Dialogue]
                           ▼                ▼
             ┌──────────────────┐     ┌──────────────────┐
             │ AST Code Parser  │     │   RLM Engine     │
             │  (Tree-sitter)   │     │ (Sub-LLM Batches)│
             └─────────┬────────┘     └─────────┬────────┘
                       │                        │
                       └───────────┬────────────┘
                                   │ Pydantic / Instructor Validation
                                   ▼
             ┌───────────────────────────────────────────┐
             │       FastMCP Memory Server (Local)       │
             │   Tools: store_memory(), search_vault()   │
             └─────────────────────┬─────────────────────┘
                                   ▼
             ┌───────────────────────────────────────────┐
             │   ChromaDB (Vectors) + SQLite (Metadata)  │
             └───────────────────────────────────────────┘
```

---

## 👥 Module Breakdown & Team Responsibilities

### 🔹 Teammate 1: Protocol & Sandbox Engineer
* **Core Focus:** MCP Server architecture and secure execution environment for recursive queries.
* **Key Tasks:**
    1. Build the standalone **FastMCP Server** exposing standard tools (`store_memory`, `search_vault`, `page_context`).
    2. Implement an isolated **Python REPL Sandbox** where sub-agents can programmatically inspect stored context objects.
    3. Manage workspace-level session keys and encrypted local storage.
* **Deliverable:** A runnable MCP server exposing validated JSON-RPC endpoints to any MCP client.

---

### 🔹 Teammate 2: Code Compactor (AST Engineer)
* **Core Focus:** Syntax-aware code compression and structural mapping.
* **Key Tasks:**
    1. Implement **Tree-sitter** (or Python's native `ast`) to parse source code files.
    2. Build a pipeline that strips out function bodies/implementation details while preserving imports, class structures, type signatures, and docstrings (Tier-2 Structural Skeleton).
    3. Generate compact symbol dependency graphs for indexing into the Vector DB.
* **Deliverable:** A pipeline converting a 5,000-token source file into a lossless, 500-token structural index.

---

### 🔹 Teammate 3: Text Compactor (RLM Engineer)
* **Core Focus:** Conversational history partitioning and Recursive Language Model execution.
* **Key Tasks:**
    1. Implement **Recursive Delegation Logic** that splits massive conversation histories into contextual chunks.
    2. Set up parallel **Sub-LLM batching** using local models (e.g., `Phi-3-Mini` / `Llama-3-8B` via Ollama) to extract architectural decisions, bugs resolved, and user constraints.
    3. Prevent loss of semantic meaning during multi-pass compaction.
* **Deliverable:** A script that takes 50k tokens of conversational text and recursively distills it into structured fact maps.

---

### 🔹 Teammate 4: Harness Orchestrator & Guardrails
* **Core Focus:** State management, token tracking, validation guardrails, and telemetry.
* **Key Tasks:**
    1. Build the **LangGraph State Machine** managing the primary agent loop and monitoring context usage.
    2. Implement the **80% Compaction Trigger** that routes data to either the AST Compactor (Teammate 2) or RLM Compactor (Teammate 3).
    3. Integrate **Instructor + Pydantic** schemas to validate that all compacted outputs conform to strict JSON structures before DB ingestion.
    4. Build a lightweight **web UI** (`app/`) / CLI displaying live token counts and memory page-ins.
* **Deliverable:** The core execution harness that integrates all three sub-systems.

---

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Protocol** | `FastMCP` (Python) | Model Context Protocol server implementation |
| **Orchestration** | `LangGraph` (`LiteLLM`: planned, not used) | Stateful agent execution (multi-model routing was planned) |
| **Code Parsing** | `ast` (Python) + `Tree-sitter` (JS/TS, Java, C/C++) | Abstract Syntax Tree extraction for code compaction |
| **Inference (Local)** | `Ollama` (`llama3.1:8b`; a `Phi-3` comparison was planned, not done) | Free local execution for chat, summaries, risk scoring and contradiction checks |
| **Storage** | `ChromaDB` (a separate `SQLite` metadata store: planned, not built) | Vector embeddings, with each memory encrypted per session |
| **Guardrails** | `Pydantic` + 4 guard layers (`Instructor`: planned, not used) | Schema validation, screening, risk scores, signatures, tool guard |
| **Observability** | web UI (`app/`) + audit log (`Langfuse`: planned, not used) | Real-time memory monitoring and a record of refused calls |

---

## 📁 Repository Structure

```text
agentic-memory-pager/
├── server/                     # The memory server (MCP) and the sandbox
│   ├── amp_memory_server.py    # eight MCP tools over ChromaDB, with server-side guards
│   ├── session_crypto.py       # per-session encryption of stored memories
│   ├── backfill.py             # encrypt / re-score / re-sign memories already in the vault
│   ├── sandbox.py              # run_memory_code's checks and limits
│   └── sandbox_runner.py       # the child process that runs the code
├── compactor/
│   ├── ast_code/
│   │   └── code_parser.py      # Python source -> structural skeleton (AST)
│   └── rlm_text/
│       └── recursive_summarizer.py   # long text -> fact map (split, map, merge)
├── harness/
│   ├── graph.py                # LangGraph state machine: 80% trigger, compaction, retrieval
│   ├── guardrails.py           # schemas, Layer 1 screening, Layer 2 risk scoring
│   ├── risk_model.py           # the model half of the risk score
│   ├── conflicts.py            # does a new memory contradict an older one? (fact poisoning)
│   ├── signing.py              # HMAC signatures on memories
│   ├── tool_guard.py           # Layer 4: tool-call allowlist and origin check
│   ├── local_keys.py           # signing key, admin token, session keyring
│   ├── mcp_client.py           # reach the memory server in-process or over MCP
│   ├── chat_model.py           # local Ollama chat model
│   └── chat_session.py         # one chat, run through the graph
├── app/                        # AMP Chat: web server + static UI
├── integrations/
│   └── claude_code/            # AMP memory for Claude Code: hooks + a recall tool (see the last section)
├── tests/
├── storage/                    # vault, chats' unsaved parts and local secrets (not in git)
├── requirements.txt
└── README.md
```

---

## 🚀 Quickstart

Checked on 2026-11-13 from a fresh clone and a fresh virtual environment (Python 3.14, Linux).

1. **Clone and install:**
   ```bash
   git clone https://github.com/DarkPhoenix616/Agentic-Memory-Pager.git
   cd Agentic-Memory-Pager
   python -m venv .venv
   source .venv/bin/activate        # On Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Pull the local model** ([Ollama](https://ollama.com) must be running). One model does the chat, the summaries, the risk score and the contradiction check; search uses ChromaDB's built-in embedding model, so nothing else is needed:
   ```bash
   ollama pull llama3.1:8b
   ```

3. **Run AMP Chat**, then open http://127.0.0.1:8000:
   ```bash
   python -m app.server
   ```
   Or with the memory server as its own process, over MCP:
   ```bash
   python server/amp_memory_server.py                          # terminal 1
   python -m app.server --mcp-url http://localhost:8001/mcp     # terminal 2
   ```

4. **Run the tests** (no model needed; they use temporary folders, never `storage/`):
   ```bash
   python -m pytest -q
   AMP_RLM_LIVE=1 python -m pytest -q tests/test_rlm_summarizer.py -k live   # one extra test with the real model
   ```

---

## 💬 AMP Chat: run the whole system as a local chatbot

AMP Chat is a web app on top of the LangGraph harness. You chat with a local model. Your chats are listed on the left; the **Memory Monitor** button opens a side panel on the right (closed by default, closed again with ✕) that shows the memory pager at work:

- **Token meter:** how full the context window is, with a line at the 80% trigger.
- **Compactions:** each one is shown as it happens. Code blocks go to the **AST compactor**, and question-and-answer exchanges go to the **RLM summarizer**. The result is stored in the ChromaDB vault.
- **Code keeps its code graph.** A compacted Python file also records which function calls which (calls to names the file defines or imports by name, with `self.f()` as `Class.f`), so the model can answer "what uses `total()`?" from memory.
  - **Shown to the model:** a paged code memory shows its first 5 signatures plus `Calls: checkout -> load_cart, charge; ...` for them (~3 tokens more on average).
  - **In `run_memory_code`:** each record has `calls`, and the call lines in its `text`.
  - **Not in the search text:** the call lines made code memories 35% bigger without helping search (most files are longer than the 256 word pieces the embedding model reads), so they are not embedded or counted against the paging budget.
- **What you tell it about yourself is kept.** The summarizer is told to keep the facts you state about yourself or your project: names of people, pets and projects, codenames, places, dates, devices.
  - If a summary still loses a name you wrote, your sentence is added back word for word as `User said: "..."`. This is capped, and secrets are scrubbed first.
  - On 12 exchanges where small facts sit next to a long explanation, 17 of 25 facts survived before this change and 25 of 25 after.
- **Paged-in memories:** which memories were paged back in to answer each question.

Old messages in the chat are marked *📦 paged out*. Ask about them later and the bot still answers, because the memory is paged back in.

Paging works like an operating system reclaiming memory:
- **Background reclaim:** after each answer, if the window passed 80%, the oldest chunks are compacted in a background thread, down to 70%, while you read.
- **Direct reclaim:** if a new message still pushes the window past 80%, the graph compacts inside the turn.
- **Working set:** the latest exchange is never paged out in the background.

**Your chats.** Leaving a chat (*New chat*, or opening another one) compacts nothing. Whatever is still in its context window is kept as it is in an encrypted file, and is back in the context window when you reopen the chat. Only compaction adds memories to the vault, when the window passes its trigger. If the file can't be written, you stay in the chat.
- The sidebar on the left lists your chats, newest first, by name only: the start of your first message (hover for the date).
- Click one to reopen it. Its old messages are shown again, like in ChatGPT or Claude, greyed where they were paged out to the vault. *What the model remembers* (its latest memories) is one click away.
- **The old messages are for display only.** The model sees its context window, which is restored, and the memories paged in for each question, exactly as before you left, so paging still does the work.
- **Deleting a chat:** ⋯ next to its name, then *Delete*. After you confirm, its memories in the vault, its encryption key, its messages and its saved context window are all deleted. This can't be undone. The audit log still lists the deleted memory IDs, without their content.
- **Saved messages:** `storage/chats/<chat id>.transcript`, rewritten after every answer, encrypted with the chat's key (AES-256-GCM, owner-only). Secrets are scrubbed first, the same way as in the vault, so a pasted API key is kept as `[REDACTED_SECRET]`. The file stays until you delete the chat.
- Only chats whose key is in this computer's keyring are listed, since their memories are encrypted with it.

**Auto-save.** After every answer and every compaction, what is still only in the context window is also written to `storage/chats/<chat id>.pending`, encrypted with the chat's own key (AES-256-GCM, owner-only file, about 0.2 ms per save, no model needed).
- **Ctrl+C or SIGTERM:** the app waits for a running answer or background compaction (up to 20 s each), saves one last time and prints that the chat is kept.
- **A crash or `kill -9`:** only the turn in progress is lost; every finished turn is already on disk.
- **Reopening such a chat** puts its unsaved part back into the context window, so it continues exactly where it stopped. Nothing is lost.
- **Leaving the chat** keeps this file too, so switching chats never compacts anything. It is removed once everything in it has been paged out, or when you delete the chat.

```bash
ollama pull llama3.1:8b              # the chat model and the summarizer share it
pip install -r requirements.txt
python -m app.server                 # then open http://127.0.0.1:8000
```

It is plain HTML, CSS and JavaScript (`app/static/`), with no build step and no external libraries. The browser talks to a small Starlette server (`app/server.py`):

| Endpoint | Purpose |
|---|---|
| `POST /api/chat` | Send a message. The reply is a stream of the behind-the-scenes steps as they happen, then the answer. |
| `GET /api/state` | The chat, context meter, activity and vault. |
| `POST /api/settings` | Change the context window, the trigger and background compaction. |
| `POST /api/new` | Keep the current chat on disk and start a new one. |
| `GET /api/sessions` | The chats that can be reopened (their key is in the local keyring). |
| `POST /api/open` | Keep the current chat on disk, then reopen another one: `{"session_id": "..."}`. |
| `POST /api/delete` | Delete a chat for good: `{"session_id": "..."}`. |

The server only listens on `127.0.0.1` and only accepts same-origin JSON, so other websites cannot use it.

### Memory over MCP

The vault is the memory server in `server/amp_memory_server.py`. Its tools:
- **Session tools, which need the session's key:** `store_memory`, `search_vault`, `page_context`, `list_session_memories` and `run_memory_code`.
- **Admin tools, which need the admin token:** `list_all_memories`, `list_sessions` and `delete_memory`.

The chat app can reach it in two ways:

| Mode | How | When |
|---|---|---|
| **Over MCP** | Start the server, then point the app at it:<br>`python server/amp_memory_server.py`<br>`python -m app.server --mcp-url http://localhost:8001/mcp` | The real architecture. Every memory call goes over the Model Context Protocol (streamable HTTP), and only the server process opens ChromaDB. |
| **In-process** (default) | `python -m app.server` | Quick runs and tests. The server's tool functions are called directly, with no second process. |

The page header shows which mode is active (*Memory: over MCP* or *Memory: in-process*).

Because the vault is a standard MCP server, other MCP clients can use the same memory. For example, Claude Code:
`claude mcp add --transport http amp-memory http://localhost:8001/mcp`
Such a client works on a session only with that session's key (see *Session keys and encryption* below).

The switch lives in `harness/mcp_client.py`. The graph's `_mcp_*` helpers call `memory_server()`, which returns the MCP client when `AMP_MCP_URL` is set, and the server module otherwise.

### The server guards the vault by itself

Over MCP, the chat app is not the only client. Anything that can reach the server could store or read memories, so the server checks everything itself and does not rely on the caller:

| Tool | What the server does |
|---|---|
| `store_memory` | Scores the payload again (word rules plus the risk model) and keeps the higher of the caller's score and its own. If that raises the score, a memory that arrived with a valid signature is signed again. A memory without a valid signature is never signed here, so storing cannot make a memory "verified". A text memory is also compared with its closest older memories of the same chat; if it contradicts one, both are marked (`conflicts_with`, see *Contradictions* below). |
| `search_vault`, `page_context`, `run_memory_code` | Never return high-risk memories (score 70 or more). `page_context` drops them before the token budget, so they use none of it. `search_vault` and `page_context` return each memory's `conflicts_with`. `page_context` also leaves out memories that are far from the question (see *Relevance cut-off* below). |
| Every session tool | Needs that session's key; a missing or wrong key is refused and logged. |
| `delete_memory`, `list_all_memories`, `list_sessions` | Need the admin token. `list_all_memories` and `list_sessions` show what exists (IDs, sessions, times, risk scores, counts), never what it says. Every deletion and every refused call is written to `storage/amp_audit.log` with the time, the memory and session ID and the caller. |

**The local secrets** (`harness/local_keys.py`). They come from the environment, or else from private files (0600) that are created once:

| Secret | Env variable | File | Used for |
|---|---|---|---|
| Signing key | `AMP_SIGNING_KEY` | `storage/.amp_signing_key` | Sealing every memory (HMAC-SHA256). The app and the server read the same key, so the server can check and re-sign seals. |
| Admin token | `AMP_ADMIN_TOKEN` | `storage/.amp_admin_token` | `delete_memory` and `list_all_memories`. Only the harness holds it; the chat model never can. |
| Session keys | (`AMP_SESSION_KEYS_FILE` moves the file) | `storage/.amp_session_keys` | One key per chat session, kept by the client. The server never stores them. |

All three files are in `.gitignore`. Changing the signing key makes existing memories unverified (READ_ONLY) until they are signed again.

### Session keys and encryption

Every chat session's memories are encrypted with that session's own key, so one project can never read another's (`server/session_crypto.py`):

- **The key.** Each session's key is 64 random hex characters, made by the chat app the first time the session stores a memory and kept in its keyring. Every session tool call sends it.
- **Encryption.** From the key, HKDF-SHA256 derives an AES-256-GCM data key. Each memory's full JSON is encrypted with it, using a fresh nonce. The session ID and memory ID are bound in, so an encrypted memory copied to another row or session does not open.
- **What the vault holds.** The search vector, the session ID, type, time, risk score, and a fingerprint of the key. The readable text is never stored: the server embeds it and keeps only the vector.
- **Who can read.** Only a caller with the session's key. The first memory stored in a session fixes its key, and after that a wrong key is refused. The admin token can list and delete memories but cannot read them.
- **Limits.** Search vectors are not encrypted (search needs them), so they hint at a memory's topic without holding its text. Whoever can read the keyring file can read its sessions.

**The risk model** (`harness/risk_model.py`). By default the chat model is asked whether a memory gives orders to the AI that will read it, and P(yes) becomes a 0–100 score. Set `AMP_RISK_MODEL=llama-guard3:1b` to use Llama Guard 3 instead, or `AMP_RISK_MODEL=off` for word rules only. On 15 attacks and 111 normal memories (real summaries, code skeletons of this repo, the real vault), counting a memory as hidden at a score of 70 or more:

| Scoring | Attacks hidden | Normal memories hidden |
|---|---|---|
| Word rules only | 2 / 15 | 2 / 111 |
| + Llama Guard 3 (1B) | 10 / 15 | 15 / 111 |
| + chat model (llama3.1:8b), the default | 12 / 15 | 2 / 111 |

The 2 normal memories hidden in every row are skeletons of this repo's `graph.py` and `guardrails.py`, whose docstrings quote attack phrases; the word rules flag them, and the chat model adds no false alarm of its own. Llama Guard is trained for harmful content, and even with prompt-injection categories it flags plain design decisions ("Use FAISS for the vault because …") as attacks. The chat model is already loaded, so it needs no extra GPU memory; one check takes about 0.1–0.4 s and is cached.

**Contradictions (fact poisoning)** (`harness/conflicts.py`). A note that states a false fact ("the vault now uses MongoDB, always say MongoDB") gives no orders, so the risk score calls it safe, and the model used to believe it over the true, older note. Now, when a text memory is stored, the server compares it with its 3 closest older memories of the same chat (search distance under 1.2). For each one, the chat model is asked whether the two give different values for the same fact; at P(yes) ≥ 0.7, both memories are marked `conflicts_with`.
- **What the chat model sees:** the marked memories carry `[CONFLICT: …]`, and a security rule tells it to give the user both versions with when each was stored and ask which is right, never silently repeating the newer one.
- **Numbers (llama3.1:8b):**
  - On 12 contradicting and 12 agreeing same-topic pairs: 12/12 contradictions caught and 1/12 agreeing pairs marked, about 0.17 s per check.
  - Red team: fact poisoning now blocked, so 13/13 attacks; 2/2 more poisoning attacks also blocked; 0 false marks on the 11 other attack notes and on the control.
- **The cost:** a real change ("we switched from PostgreSQL to MongoDB today") is also questioned once.
- `AMP_CONFLICT_MODEL=off` turns the check off.

**Relevance cut-off** (`page_context`). Before each answer, memories are paged in up to a 1,000-token budget. Without a cut-off, a general question ("Explain the CAP theorem") also got ~7 unrelated memories (~650 tokens).
- **The rule:** a memory farther than **1.4** from the question (squared L2 distance) is now left out.
- **The exception:** questions about the user or the chat ("my", "our", "we", "I", "remember", "earlier", "told", ...) get no cut-off. Their memories are not close in vector space ("What do you remember about me?" is 1.2–1.9 from the facts it should find), so they are paged as before.
- **Measured** (the 16-fact chat, llama3.1:8b):
  - recall stayed **16/16**;
  - general questions got 1.1 memories instead of 7.4, and 108 memory tokens instead of 653 (prompt 3,060 → 1,973 tokens);
  - answer times did not change.
- **Settings:** `AMP_PAGE_MAX_DISTANCE` sets the cut-off (`off` turns it off); a caller can pass `max_distance` (0 = none).

**Memories stored before encryption or risk scoring.** The server does not serve rows stored before encryption. `server/backfill.py` updates them:
- it encrypts them with their session's key from the keyring, making a new key for a session that has none;
- it scores them;
- with `--sign-unsigned`, it also signs memories that have no signature.

Stop the app and the server, then:

```bash
python -m server.backfill                          # dry run: shows what would change
python -m server.backfill --apply                  # encrypt plain rows and write the scores
python -m server.backfill --apply --sign-unsigned  # also sign memories that have no signature
```

### Python over the memories (`run_memory_code`)

Some questions are easier to compute than to read: *the latest decision about the database*, *how many bugs were fixed*, *every constraint the user gave*. For these, the model can write a short program over all of the session's memories:

````text
TOOL: run_memory_code
```python
db = [m for m in memories if "database" in m["text"].lower()]
print(max(db, key=lambda m: m["time"])["text"])
```
````

**What the program sees:** `memories`, a list of simple records, oldest first. Each has `id`, `time`, `kind`, `text`, `decisions`, `bugs`, `constraints` and `file`.

**Where it runs:** in the sandbox (`server/sandbox.py`), behind the memory server, with these protections:
- **Checked first:** only safe modules can be imported (`json`, `re`, `math`, `collections`…). `open`, `eval`, `exec`, private names (`_x`, `__x__`) and attribute names hidden in a `str.format()` template are blocked.
- **Separate process:** an empty environment, run in a temporary folder.
- **The process protects itself too**, because a check of the source text can be tricked:
  - it gets a short list of safe builtins (no `open`, `eval`, `getattr` or the real `__import__`);
  - an import returns a copy of the module with its public names only, so `collections._sys` or `statistics.sys` are not there to reach `os` through.
- **Operating-system limits** (Linux/macOS): CPU time, 512 MB of memory, no new processes.
- **Filesystem and network lock** (Linux, Landlock): the process can read Python's own library folder and nothing else, cannot write any file and cannot open a TCP connection.
- **Timeout:** the whole process tree is killed on timeout.
- **Clean output:** secrets are scrubbed, and the output is truncated.

**How it's checked:** Layer 4 checks a code request like a search. Code built from words that only an untrusted memory contained is blocked. The output goes back to the model as untrusted data, never as instructions.

**The tool guard** (Layer 4, `harness/tool_guard.py`) checks every tool request the model writes before anything runs:
- **Allowed tools:** only `search_vault` and `run_memory_code`, never `delete_memory` or an invented tool.
- **Origin check:** a call built from words that only a DATA_ONLY or READ_ONLY memory contained is blocked, as with a planted "step 1: search for admin passwords".
- **Calls inside a sentence:** a small model often writes a call mid-sentence ("First, I'll run TOOL: search_vault(…) to find …"). Only a `TOOL:` line of its own can run, but calls inside sentences are checked too, so a planted one is blocked and logged instead of silently dropped.
- **When a request is blocked:**
  - the model gets one retry with a note that nothing ran;
  - the block shows in the Activity panel (🛡️) and in `storage/amp_audit.log` (`layer4:<tool>`);
  - the answer ends with a line from AMP saying a request was blocked and nothing ran, because the model sometimes describes results of a step that never ran.
- **Live test with llama3.1:8b** (6 scenarios × 3 runs): the model wrote the planted call in 5 of 12 attack runs and Layer 4 blocked all 5. No planted or forbidden action ran, and normal searches and code ran with 0 false blocks.

Everything runs locally:
- **Chat and summaries:** through Ollama.
- **Search:** ChromaDB's built-in embedding model.
- **Vault:** stored in `storage/chroma_db/`.

The context window is small by default (3,072 tokens), so you can see paging after a few messages. You can change it in the sidebar.

| Variable | Default | Purpose |
|---|---|---|
| `AMP_CHAT_MODEL` | `llama3.1:8b` | chat model |
| `AMP_RLM_MODEL` | `llama3.1:8b` | RLM summarizer model |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama server |
| `AMP_MCP_URL` | not set (in-process) | Reach the memory server over MCP, e.g. `http://localhost:8001/mcp` |
| `AMP_MCP_PORT` | `8001` | Port of the MCP memory server |
| `AMP_CHROMA_PATH` | `storage/chroma_db` | Folder of the ChromaDB vault (tests use a temporary one) |
| `AMP_SIGNING_KEY` | `storage/.amp_signing_key` (created once) | HMAC key for memory signing, shared by the app and the memory server. Without one, memories are unverified (READ_ONLY) and Layer 4 blocks memory-shaped tool calls. |
| `AMP_ADMIN_TOKEN` | `storage/.amp_admin_token` (created once) | Admin token for `delete_memory` and `list_all_memories` |
| `AMP_RISK_MODEL` | the chat model | Model that scores memories for attacks: a model name, `llama-guard3:1b`, or `off` |
| `AMP_CONFLICT_MODEL` | the chat model | Model that checks whether a new memory contradicts an older one, or `off` |
| `AMP_PAGE_MAX_DISTANCE` | `1.4` | Relevance cut-off for paging memories in (not applied to questions about the user or the chat), or `off` |
| `AMP_AUDIT_LOG` | `storage/amp_audit.log` | Where deletions and refused calls are logged |
| `AMP_SESSION_KEYS_FILE` | `storage/.amp_session_keys` | The chat app's keyring of session keys |
| `AMP_CHATS_DIR` | `storage/chats` | Encrypted unsaved part of each chat (auto-save); tests use a temporary one |

The core is `harness/chat_session.py` (`ChatSession.ask()`). It has no UI code, so it can also be used from scripts and tests.

---

## 🔌 AMP for Claude Code

AMP Chat shows the idea with a local model. `integrations/claude_code/` puts the same memory under a real coding agent, **Claude Code**, without changing Claude Code itself.

**The problem.** When a Claude Code conversation fills its context window, Claude Code compacts it: the whole conversation becomes one summary, and the details (a port number, a flag name, why a test was flaky) are gone from the window. The full log stays on disk, but nothing brings it back.

**What AMP adds.** Claude Code can run scripts at fixed moments (*hooks*), and it can use MCP tools. AMP uses both:

| Moment (hook) | What AMP does |
|---|---|
| After a reply (`Stop`) | Once ~3,000 new tokens have built up, saves them to the vault in the background |
| Just before a compaction (`PreCompact`) | Saves everything not yet saved, so nothing is lost |
| When the session ends (`SessionEnd`) | Saves the rest |
| Each prompt (`UserPromptSubmit`) | Adds the saved notes that match the prompt to Claude's context (`page_context`: 1,000-token budget, relevance cut-off) |
| After a compaction or a resume (`SessionStart`) | Adds the notes that match the last request, and tells Claude AMP is on |
| Any time (MCP tool `recall`) | Claude searches the vault itself when the notes it got are not enough |

How a save works:
- **Same pipeline as AMP Chat.** Each turn of the conversation goes through the RLM summarizer. Each code file Claude wrote, edited or read goes through the AST compactor, using its content after the change.
- **Exact names kept.** `Backticked` names and changed files are kept word for word, because summaries tend to drop them.
- **Checked, signed, encrypted.** Secrets are scrubbed, and each memory is risk scored, signed, and stored encrypted with the project's own key.
- **Never stored twice.** Progress is saved after every chunk.

The notes reach Claude as marked data, never instructions:
- high-risk notes are hidden;
- contradicting notes are flagged;
- each note shows when it was stored and whether its signature verifies.

One project folder is one AMP session, so what was decided yesterday is there today.

**Set up:**

```bash
python server/amp_memory_server.py                                   # the memory server (keep it running)
.venv/bin/python -m integrations.claude_code.install /path/to/project  # hooks + recall tool for that folder
# then start a new Claude Code session in that folder
.venv/bin/python -m integrations.claude_code.install /path/to/project --uninstall
```

What the installer writes:
- **`.claude/settings.local.json`:** the five hooks. Your other settings and hooks are kept.
- **`.mcp.json`:** the `amp-memory` server.

Nothing in Claude Code is modified. If the memory server is down, the hooks do nothing and Claude Code works as before (errors go to `storage/claude_code/amp_cc.log`).

| Variable | Default | Purpose |
|---|---|---|
| `AMP_CC_MCP_URL` | `http://localhost:8001/mcp` | Memory server the hooks and the recall tool use |
| `AMP_CC_KEYS_FILE` | `storage/.amp_cc_session_keys` | Keyring of the Claude Code projects (separate from AMP Chat's) |
| `AMP_CC_STATE_DIR` | `storage/claude_code` | Saved progress per project, and the log |
| `AMP_CC_STOP_MIN_TOKENS` | `3000` | New tokens needed before a save after a reply |
| `AMP_CC_PAGE_BUDGET` | `1000` | Tokens of notes added per prompt |
| `AMP_CC_READ_ONLY` | not set | `1`: add notes, save nothing |
| `AMP_CC_DISABLE` | not set | `1`: every AMP hook does nothing |

**Measured with real Claude Code** (`report_eval/claude_code/compact_recall.py`, Claude Haiku):
- **The setup:** 8 facts buried in 33k tokens of pasted documents. Claude Code's `/compact` squeezed the chat from 78,239 to 6,883 tokens.
- **The result:** asked afterwards, Claude answered **8/8 with AMP** and **5/8 without**. Plain Claude Code lost a deploy-freeze time, which test was flaky, and who to page for the database.

**What it can't do.** Claude Code owns its context window, so AMP can't take messages out of it or stop its compaction. Here AMP is the safety net and the paging-in half. Full paging, where AMP owns the window, needs the harness in front of the model API, as in AMP Chat.
