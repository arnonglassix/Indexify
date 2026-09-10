# Indexify product branding — 2026-09-09

The user explicitly named the product **Indexify**, clarifying that this is the product name, not just the video title.

Updated the Hebrew/English portal brand and welcome text, company-user header, AI simulator fallback/status text, MCP connection explanation, vector sandbox and crawler headings. Updated the browser title, application-name metadata and replaced the Vite favicon with an Indexify SVG. Updated README product references, API title/service display text, MCP server display name/descriptions and launcher messages.

Compatibility identifiers remain unchanged: `holycow_*` MCP tools, browser storage keys, HTTP headers, environment variables, database names, Docker service/image names, and `start_holycow_docker.ps1`. These are integration/storage identifiers, not the public brand. Do not globally replace lowercase names or migrate/delete state as part of branding.

Added desktop **Indexify.lnk**, copied from the verified launcher settings for this project. It runs the same hidden PowerShell launcher with the existing arguments and directory. The original HOLYCOW Docker shortcut and unrelated HOLYCOW HUB shortcut remain available.

Verification: portal production build passed; six existing desktop/mobile browser tests passed with a clean exit, including fresh and stale local credentials, reload and crawl failure/catalog preservation. The standard Windows launcher rebuilt and started the final image, waited for database/portal readiness and verified authenticated company access. Live HTTP checks confirmed the Indexify portal title, API title and service name. No authentication rules, tenant data, keys, storage locations or persistent volumes were changed.

Marketing uses the new brand and actual updated portal screens with isolated illustrative data. See `marketing-video.md`.

MCP compatibility validation: all 12 existing Glassix MCP / tenant-isolation cases passed in a focused `--no-cov` run; the initialization assertion now expects `Indexify MCP Server`, while the assertions for existing `holycow_*` tool IDs remain unchanged. The initial focused run passed its cases but triggered the whole-project 60% coverage gate (29% when running only these two test files); no coverage configuration or threshold was changed. This was not a full backend-suite run.
