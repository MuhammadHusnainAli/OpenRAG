# OpenRAG

**OpenRAG is a self-hosted platform for chatting with your documents and building your own AI agents on top of them.**

![A cited answer next to the passage it came from](docs/screenshot.png)

Upload your files, ask questions in plain language, and get answers drawn directly from your own content with the sources cited. It runs on your own infrastructure, with the model provider you choose.

---

## What you can do

### Chat with your documents
Start a conversation, upload one or more documents into it, and ask anything. OpenRAG reads across all of them to answer your questions, and shows you exactly where each answer came from. You can keep multiple conversations, revisit them anytime, and pick up where you left off.

### Build custom agents
Go beyond one-off chats and create your own agents. Each agent has its own **knowledge base** — the documents you give it — and its own personality and instructions. Once it's ready, anyone you allow can chat with it and get answers grounded in that knowledge.

### Deploy in test or live mode
Try an agent privately in **test mode** while you refine it. When you're happy, take it **live**. Updating an agent later — new documents, new instructions — simply creates a new version, and the newest live version automatically becomes the one people use.

### Version history
Every change to an agent is saved as a version. You can look back through the history to see what changed and when — whether you added knowledge or adjusted its instructions — and move between versions whenever you need to.

### Share on your terms
Keep an agent private to yourself, share it with specific people, or open it up publicly with a shareable link. Public agents can be protected with an access key, so only people with the key can use them.

---

## Who it's for

Anyone who has a collection of documents — research, policies, manuals, notes, knowledge bases — and wants a faster way to find answers in them, or wants to turn that knowledge into a shareable assistant. Because OpenRAG is self-hosted, it's a good fit for teams and individuals who care about keeping their data private.

---

## Highlights

-  **Document chat** with cited, source-backed answers
-  **Custom agents** with their own knowledge and instructions
-  **Test and live deployment** with a clean release flow
-  **Version history** so nothing is ever lost
-  **Flexible sharing** — private, invite-only, or public with a key
-  **Self-hosted** — files, passages and chats are stored on your servers. Text is sent to the model provider you configure; point OpenRAG at a local model to keep that in-house too

---

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) and an API key for a model provider (OpenAI by default).

```bash
./start.sh          # Linux, macOS
.\start.ps1         # Windows (PowerShell)
```

The script creates `.env` with generated secrets, asks for your API key, builds everything and waits until it is healthy. Then open <http://localhost:3000> and create an account.

`stop`, `status` and `logs [service]` work as arguments of both scripts. To use another provider (Azure, Anthropic, Ollama, anything LiteLLM supports), change the model settings in `.env` and run the script again.

## How answers are found

1. **Parsing** keeps structure: headings, tables and page numbers from PDF, DOCX, PPTX, XLSX, CSV, HTML, Markdown and text. Repeated page headers and footers are dropped, scanned pages go through OCR.
2. **Chunking** follows sections, never cuts a table without repeating its header, and stores the heading path with each passage.
3. **Retrieval** combines dense vectors and BM25, then a local cross-encoder reorders the candidates. The best hits are shown to the model with their neighbouring text.
4. **The agent** decides what to do: search (several times if needed), list the documents, or read one in order. You see each step while it works.
5. **Citations** are numbered per passage and carry file, page, section and text. The tools are bound to the caller's documents on the server, so text inside a document can't widen the agent's access.

## Architecture

| Service | Role |
| --- | --- |
| `frontend` | nginx: serves the React app and proxies `/api`. The only port open to the network |
| `backend` | FastAPI: accounts, chats, agents, streaming answers |
| `worker`, `beat` | Celery: parsing and indexing, hourly clean-up |
| `postgres`, `qdrant`, `rabbitmq` | Accounts and chats, vectors, jobs |

## Running in production

Set these in `.env`, and put a TLS proxy in front of port 3000:

| Setting | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `PUBLIC_URL` | The address people open, e.g. `https://rag.example.com` |
| `COOKIE_SECURE` | `true` |
| `TRUSTED_PROXY_COUNT` | `2` (your proxy and the bundled nginx), or rate limits treat everyone as one client |
| `SMTP_*`, then `REQUIRE_EMAIL_VERIFICATION` | `true` once mail works |

Your proxy must not buffer responses, or answers arrive all at once. Back up `.env` and the volumes `openrag_pgdata`, `openrag_qdrantdata` and `openrag_uploads`. All settings are explained in [`.env.example`](.env.example).

### Upgrading from an earlier version

- Passages are now smaller and carry section and page. Use **Read again** on existing documents to get that.
- Set `QDRANT_API_KEY` (required now); the start script does it for you.
- Remove `CHUNK_SIZE_TOKENS` and `CHUNK_OVERLAP_TOKENS` from an old `.env` to get the new defaults.

## API

Everything the app does is available over HTTP. Create a key under **Settings, API keys**:

```bash
curl -N http://localhost:3000/api/agents/AGENT_ID/chat \
  -H "Authorization: Bearer orag_..." -H "Content-Type: application/json" \
  -d '{"message": "What changed in the travel policy?"}'
```

The answer is a stream of server-sent events: `{"step": …}` while the agent works, `{"token": …}` for text, then `{"done": true, "citations": […]}` or `{"error": …}`. In development the full reference is at <http://localhost:8000/docs>.

## Development

```bash
# UI with hot reload on :3001, using the API of the running stack
cd frontend && npm ci && npm run dev -- --port 3001

npm run lint && npm test && npm run build        # frontend checks

# backend: whole suite against throwaway services, no keys needed
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from tests
docker compose -f docker-compose.test.yml down -v
```

## Status

OpenRAG is under active development. Contributions, ideas, and feedback are welcome.
