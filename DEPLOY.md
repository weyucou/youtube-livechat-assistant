# jawed (youtube-livechat-assistant) — deploy & smoke runbook

Deploy procedure for the jawed Flask API (flask-smorest) to AWS Lambda via Zappa,
plus the deployed-environment smoke test. Addresses #18.

> ## ⚠️ Deploy blocker — read first
>
> jawed persists state in **SQLite files under a relative `data/` directory**
> (`jawed/definitions.py`: `DATA_DIR = "data"`, `MASTER_DB_NAME = "master.db"`;
> `jawed/database.py`: `sqlite3.connect(...)`). **This does not work on Lambda:**
> the deployment package is a **read-only** filesystem. The tracked `data/master.db`
> ships inside the package, so the app starts and reads succeed, but every write
> (`POST /auth/register`, `POST /channels/`) returns 500 with
> `attempt to write a readonly database`.
>
> **A real deployment is blocked until the code moves state off local SQLite.** #17
> provisions the `jawed-state` / `jawed-events` S3 buckets for this; the application
> does not use them yet. The smoke test is read-only and **passes against this
> broken build**, so a green run says nothing about persistence.

## Region & account note

`zappa_settings.json` targets **`ap-northeast-1`** (both `dev` and `prod`). Deploy with
credentials for the AWS account named in #18, and confirm it with
`aws sts get-caller-identity` first.

## Prerequisites

- AWS credentials for the target account/region (`ap-northeast-1`), a role with the Zappa
  permissions (Lambda, API Gateway, IAM, S3, CloudFormation) — see #18.
- The Zappa deploy bucket `youtube-livechat-assistant-zappa` (Zappa creates it on first
  deploy if the caller has `s3:CreateBucket`).
- `uv` and Python 3.14.
- Runtime configuration (set as Lambda env via Zappa `environment_variables` or
  `aws lambda update-function-configuration`; **never commit real values**):

  | Variable | Purpose |
  |----------|---------|
  | `JWT_SECRET` | Signs/verifies the JWT the API issues (`@jwt_required`); the app cannot authenticate anyone without it |
  | `LOG_LEVEL` | `INFO` (dev) / `WARNING` (prod) — already set in `zappa_settings.json` |
  | `REGION` | AWS region for runtime SDK calls |

  Channel OAuth tokens are stored per channel through the API (see `docs/onboarding.md`).

## Deploy

#18 is scoped to the `prod` stage (512 MB). `dev` is configured with 256 MB.

```bash
STAGE=prod
uv sync --no-dev                        # keeps dev tools out of the Lambda package
uv run --no-dev zappa deploy "$STAGE"   # first deploy for the stage
uv run --no-dev zappa update "$STAGE"   # subsequent deploys
```

Pass `--no-dev` to every `uv run` here: a plain `uv run` reinstalls the dev
dependencies into the environment Zappa packages.

Set the runtime secrets (not tracked in `zappa_settings.json`). This command replaces
the function's whole variable set; later `zappa update` runs keep variables set this way.

```bash
aws lambda update-function-configuration \
  --region ap-northeast-1 \
  --function-name "youtube-livechat-assistant-$STAGE" \
  --environment "Variables={JWT_SECRET=<secret>,REGION=ap-northeast-1,LOG_LEVEL=WARNING}"
```

Zappa prints the API Gateway invoke URL on success; capture it for the smoke test.
`GET /openapi/spec/yaml/` serves the live OpenAPI spec once deployed.

## Verify (smoke test)

```bash
API_URL=$(uv run --no-dev zappa status "$STAGE" --json | python -c "import sys,json;print(json.load(sys.stdin)['API Gateway URL'])")
python validation/smoke_test.py --api-url "$API_URL"
```

Checks DNS/TLS, `GET /health`, the anonymous `401` boundary on `GET /channels/`, and
`GET /channels/<unknown>/accepting-requests` → `404` (master-DB read). All checks are
read-only. Verify writes by hand (register, then log in) once persistence is fixed.

## Rollback / teardown

```bash
uv run --no-dev zappa rollback "$STAGE" -n 1   # revert to the previous deployed version
uv run --no-dev zappa undeploy "$STAGE"        # remove the Lambda + API Gateway for the stage
```

The Zappa deploy bucket and any state buckets (#17) are not removed by `undeploy` —
empty and delete them separately if tearing the stage down completely.
