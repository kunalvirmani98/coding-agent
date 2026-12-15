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

From the repository root, with Python 3.11 or newer:

```bash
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

No third-party packages.
