#! /usr/bin/env bash

set -e
set -x

cd backend
FASTAPI_ENV=development uv run python -c "import app.main; import json; print(json.dumps(app.main.app.openapi()))" > ../openapi.json
FASTAPI_ENV=development uv run python -m scripts.generate_drivers
cd ..
pnpm exec vp fmt frontend/src/features/connections/drivers.gen.ts
mv openapi.json frontend/
pnpm --filter frontend generate-client
# Normalize blank lines emitted by the SDK generator.
node -e 'const fs = require("node:fs"); const file = "frontend/src/client/sdk.gen.ts"; fs.writeFileSync(file, fs.readFileSync(file, "utf8").replace(/^[ \t]+$/gm, ""))'
pnpm run lint
