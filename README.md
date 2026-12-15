# coding-agent

A small multi-agent coding scaffold. A coordinator routes each task to specialist modules and prints their outputs. Slot 8 is reserved and empty.

| Slot | Agent | Role |
| --- | --- | --- |
| 1 | Frontend | UI and UX |
| 2 | Backend | Services and HTTP handlers |
| 3 | Data modelling | Schemas and SQL |
| 4 | Web fetching | Read current API documentation |
| 5 | Product architect and product designer | Problem framing, stories, and acceptance |
| 6 | Refactoring | Structural changes that keep behavior |
| 7 | QA test generation | Test cases from the task and earlier output |
| 8 | empty | Reserved |

Selected agents run in this order: product, web fetching, data modelling, backend, frontend, refactoring, QA. An explicit slot list chooses who runs. It does not change that order.

Keyword matches pick specialists. Frontend, backend, or data modelling also include the product architect and QA. Refactoring also includes QA. A task with no specialist match goes to the product architect.

Data modelling writes SQL. It does not execute SQL and it does not emit application models. QA writes test cases. It does not run them. Web fetching reads an `http` or `https` documentation URL when the task contains one, or when you pass `--docs-url`.

## Run

From the repository root, with Python 3.11 or newer. The frontend agent reads getdesign.md from a git submodule, so initialize it once after clone:

```bash
git submodule update --init vendor/getdesign
python3 -m coding_agent demo
python3 -m coding_agent list
python3 -m coding_agent run "Add a signup form that stores users in Postgres"
python3 -m coding_agent run "Read the API documentation at https://example.com/docs"
python3 -m coding_agent run "Add a form" --agents 1,7
```

`demo` is offline. `run` calls the network only when a documentation URL is present.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The test suite uses the Python standard library. `find` needs the Graphify install above.

## Tools

`read`, `write`, `find`, and `web_search` are available for turning a user's request into a PRD. The orchestrator is a prompt only. The agent loop reads the reconciled PRDs and writes code.

| Tool | Description |
| --- | --- |
| `read` | Read a UTF-8 file in the workspace, including an existing PRD or notes. |
| `write` | Create or replace a UTF-8 file, such as the PRD itself. |
| `find` | Look up a symbol or question in the Graphify knowledge graph. |
| `web_search` | Research current facts with Grok `grok-4.7` through xAI's web search tool. The result includes source URLs. |

`web_search` calls `https://api.x.ai/v1/responses` and reads the API key from `XAI_API_KEY`. It runs only when that tool is called. `find` runs Graphify only when the graph is missing or an indexed file has changed, then queries that graph. With `OPENROUTER_API_KEY` set, that build calls OpenRouter: DeepSeek V4 Pro (`deepseek/deepseek-v4-pro`) extracts, and GLM 5.3 (`z-ai/glm-5.3`) names the communities. Without the key, the build stays local and code-only. Each tool's full description and parameter schema live on the tool object (`coding_agent.tools.tool_schemas`).

## Knowledge graph

[Graphify](https://github.com/Graphify-Labs/graphify) is the `vendor/graphify` submodule. Install it once:

```bash
git submodule update --init vendor/graphify
pip install vendor/graphify
```

`python3 -m coding_agent find FrontendAgent` builds `graphify-out/graph.json` when it is missing. If `OPENROUTER_API_KEY` is set, extraction uses DeepSeek V4 Pro through OpenRouter and community names use GLM 5.3. Otherwise the build is `graphify extract --code-only`. A later find runs `graphify update` only after the indexed files change, then runs Graphify's `def` lookup. A question runs `graphify query`. The graph is not rebuilt when it is already current, and the other commands do not build it.

## getdesign.md

The frontend agent loads a DESIGN.md from [getdesign.md](https://getdesign.md) on every run. The collection is the `vendor/getdesign` submodule, which tracks [VoltAgent/awesome-design-md](https://github.com/VoltAgent/awesome-design-md). Each system lives at `vendor/getdesign/design-md/<slug>/DESIGN.md`.

A task that names a system, such as Stripe or Linear, uses that file. Otherwise a product screen uses `linear.app`, a landing or pricing page uses `stripe`, documentation uses `mintlify`, and a gallery or portfolio uses `apple`. The run lists every system in the submodule.

## Orchestrator and the agent loop

The orchestrator prompt reads every PRD and reconciles contradictions, overlaps, and gaps. It does not write code. Print it with:

```bash
python3 -m coding_agent orchestrator
```

The prompt's file plan is the input to the agent loop. Put reconciled PRDs in `prds/` or `docs/prds/`, then:

```bash
python3 -m coding_agent loop
```

A heading `## File: path/to/module.py` followed by `### function_name(arg: type) -> type` becomes a Python function. The loop builds and updates Python with the AST, and it leaves an existing function in place. Other files are written as text.
