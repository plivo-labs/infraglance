# Contributing to Infraglance

Thanks for helping. Bug reports, ideas and pull requests are all welcome.

## Set up

Needs [uv](https://docs.astral.sh/uv/) and Node 22.

```sh
make api    # the API on :8000, in demo mode
make ui     # the UI on :5173
```

Open http://localhost:5173. With no config file everything runs on sample data, so you do not need an AWS account.

## Before you open a pull request

```sh
make test   # backend tests (they use moto, so no AWS calls)
make lint   # ruff and the TypeScript type check
```

Keep pull requests small and focused on one change. Never put real account IDs, hostnames or other private
values in code, tests or sample data.

## Adding an AWS service

1. Write a module in [backend/infraglance/collectors/](backend/infraglance/collectors/) with a
   `collect(ctx) -> Collected` function. Return resources and connections in the format in
   [models.py](backend/infraglance/models.py). Only call read-only (`Describe`, `List`, `Get`) APIs.
2. Add it to `COLLECTORS` in [collectors/\_\_init\_\_.py](backend/infraglance/collectors/__init__.py).
3. Add its metrics, if any, to `SPECS` in [metrics.py](backend/infraglance/metrics.py).
4. Add sample resources to [demo.py](backend/infraglance/demo.py) so it shows up in demo mode.
5. Add the new permissions to [docs/iam-policy.json](docs/iam-policy.json) and a test with moto.

## Reporting a bug

Open an issue with what you expected, what happened and the version shown at the bottom of the sidebar. Remove
account IDs and resource names you do not want to share.
