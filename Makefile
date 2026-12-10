# Local development. Needs uv (https://docs.astral.sh/uv/) and Node 22.
UV = uv run --directory backend

.PHONY: api ui test lint image
api:   ; $(UV) uvicorn infraglance.main:create_app --factory --reload --port 8000
ui:    ; cd frontend && npm install && npm run dev
test:  ; $(UV) pytest -q
lint:  ; $(UV) ruff check . && $(UV) ruff format --check . && cd frontend && npm run typecheck
image: ; docker build -t infraglance:local .
