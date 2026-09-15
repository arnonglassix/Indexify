# Indexify (PGVector + Glassix MCP Server)

Enterprise platform for web crawling vendor catalogs, hybrid semantic vector search using **PostgreSQL + PGVector (HNSW & GIN)**, and native **Model Context Protocol (MCP) Server** integration for **Glassix AI Agents**.

---

## 🚀 Architecture Overview

```
                        ┌──────────────────────────────────────────────┐
                        │              Glassix AI Agent                │
                        └──────────────────────┬───────────────────────┘
                                               │ (Model Context Protocol - JSON-RPC / SSE)
                                               ▼
┌──────────────────────┐         ┌─────────────────────────────────────┐
│  Scraped Catalogs    │ ──────> │      Indexify MCP Server            │
│  (out_catalogs/)     │         │   (FastAPI Backend :8777/mcp)       │
└──────────────────────┘         └──────────────────┬──────────────────┘
                                                    │
                                                    ▼
                                 ┌─────────────────────────────────────┐
                                 │     PostgreSQL 16 + PGVector        │
                                 │   - 384-dim HNSW Vector Index       │
                                 │   - GIN Full-Text Search (English)  │
                                 │   - Reciprocal Rank Fusion (RRF)    │
                                 └─────────────────────────────────────┘
```

---

## ⚡ Key Features

1. **🤖 Native Glassix AI MCP Server**:
   - Implements the official [Glassix MCP Tools Standard](https://docs.glassix.com/docs/add-mcp-tools).
   - Exposes tools: `holycow_hybrid_search`, `holycow_get_product_details`, `holycow_recommend_alternatives`, `holycow_compare_products`.
   - Endpoint: `POST /mcp` (or `POST /api/v1/mcp`) with optional `x-api-key` auth.

2. **🐘 PostgreSQL + PGVector 16**:
   - Dense vector embeddings (384-dim, unit-normalized) for semantic similarity.
   - Fast **HNSW Index** (`vector_cosine_ops`) for real-time nearest-neighbor retrieval.
   - **GIN Index** for fast full-text match & SKU exact lookups.
   - **Hybrid RRF (Reciprocal Rank Fusion)**: seamlessly merges semantic scores and text ranks.

3. **🕸️ High-Performance Crawler & PDF Parser**:
   - BFS crawl engine with Playwright context recycling for heavy JS pages.
   - `pipeline/crawler/pdf_extractor.py`: extracts structured tables, technical specs, and safety certifications (ANSI, EN388, CE, OSHA) from PDF brochures.

4. **💻 Modern React Admin Portal**:
   - Multi-tenant Company Workspaces with strict catalog isolation.
   - **Vector Search Sandbox** with live cosine similarity sliders and spec viewers.
   - **Glassix MCP Connector** guide with 1-click URL & Token copy.

---

## 📦 One-Click Installation & Deployment

Indexify includes automated installer and uninstaller scripts for **Windows** and **Linux / Servers**:

### 🪟 Windows (Server / Desktop)

* **Install**: Double-click `install.bat` (or run `powershell -ExecutionPolicy Bypass -File .\install.ps1`)
  * Automatically sets up Python 3.10+, environment variables (`.env`), builds the React UI, initializes PGVector, and creates a desktop launcher.
* **Launch**: Double-click `start_holycow.bat`
* **Uninstall**: Double-click `uninstall.bat` (or run `powershell -File .\uninstall.ps1`)
  * Gives you the choice to keep your catalog data or purge everything cleanly.

### 🐧 Linux / Cloud Servers (Ubuntu / Debian / RHEL)

* **Install**:
  ```bash
  chmod +x install.sh && ./install.sh
  ```
  *(If run as `root`/`sudo`, it automatically creates and enables the `holycow.service` systemd daemon for automatic restarts on boot).*
* **Launch**: `./start_holycow.sh`
* **Uninstall**:
  ```bash
  chmod +x uninstall.sh && ./uninstall.sh
  ```

---

## 🛠️ Quick Start (Docker)

Start PostgreSQL+PGVector, the Indexify backend (portal + MCP + automation), and the admin UI:

```bash
docker compose up -d --build
```

Services:
- 🐮 **Backend, portal, MCP**: `http://127.0.0.1:8777/portal/` and `http://127.0.0.1:8777/mcp`
- 🖥️ **Admin UI (proxies API)**: `http://127.0.0.1:3000`
- 🐘 **PGVector**: `localhost:5432` (`holycow_index` / `holycow` / `holycow_secret`)

Health: `http://127.0.0.1:8777/health` — `pgvector_connected` should be `true`.

Crawled catalogs and runtime state live in the Docker volumes `holycow_out` and `holycow_state` (set `CATALOG_OUT_HOST` / `STATE_ROOT_HOST` to mount folders instead). An older install that kept them in `out_catalogs/` and `state/` moves them in once with `powershell -File scripts/docker/migrate-data-to-volumes.ps1`; the folders are left in place as a backup.

One-off crawler job (same image):

```bash
docker compose --profile crawl run --rm pipeline --mode crawl-sync --out /app/out_catalogs
```

---

## 🤖 Connecting to Glassix AI (MCP Guide)

Follow these 3 simple steps to connect Glassix AI to Indexify:

1. **Open Glassix MCP Settings**:
   - In Glassix, navigate to **Settings > AI Agents > MCP**.
   - Click **Add Connection**.

2. **Enter Connection Details**:
   - **Name**: `Indexify`
   - **MCP Server URL**: `http://<YOUR_SERVER_HOST>:8777/mcp`
   - **Token / API Key**: Your configured `x-api-key` (or company endpoint key).
   - Click **Test Connection** -> **Save**.

3. **Assign Tools to your AI Agent**:
   - Open your Agent in Glassix -> click **Tools**.
   - Click **Add MCP Tools** and enable:
     - `holycow_hybrid_search`
     - `holycow_get_product_details`
     - `holycow_recommend_alternatives`
     - `holycow_compare_products`
   - Click **Save**. Your Glassix AI bot can now search and recommend products from your catalog!

---

## 💻 CLI Commands

### 1. Ingest Scraped Catalogs to PGVector
```bash
py -3.12 holycow_index.py ingest --out-root out_catalogs
```

### 2. Test Vector Search from Terminal
```bash
py -3.12 holycow_index.py search "anti-cut nitrile safety glove"
```

### 3. Run Standalone MCP Server
```bash
py -3.12 holycow_mcp.py --mode http --port 8777
```

### 4. Run Pytest Suite
```bash
py -3.12 -m pytest
```
