# Evil Connectors on FastAPI Cloud

## Before staging

- Build the Vue client with an empty `VITE_API_URL` so it uses the same origin as the API. Use the [existing project guide](https://fastapicloud.com/docs/getting-started/existing-project/) to check the deployment directory and dependency installation.
- Use a dedicated application database. Verify network access from the deployed app to a test PostgreSQL source. `localhost` on a cloud worker does not reach your laptop.
- Keep `SECRET_KEY` stable across releases. Losing it prevents decryption of saved passwords. Store a separate `JWT_SECRET_KEY` for signing tokens. Back up secrets separately from the database.
- Before allowing SQLite or DuckDB connections, confirm that `CONNECTOR_FILE_ROOT` points to durable storage. Test file persistence across restarts and redeploys, backup recovery and concurrent access. Until then, use only PostgreSQL sources in a controlled staging environment. The app currently offers all three drivers.
- Leave AI disabled during initial checks. Enabling the assistant requires installing the optional `ai` dependencies and configuring the model and provider credentials.
- Verify `/health`, sign-in and a read-only test query after deployment. Repeat after a redeploy to confirm that saved credentials still work.

## Create the FastAPI Cloud Application

Create an application in FastAPI Cloud and set its [Application Directory](https://fastapicloud.com/docs/builds-and-deployments/application-directory/) to `backend`.

Connect a PostgreSQL database using the [Neon](https://fastapicloud.com/docs/integrations/neon-integration/) or [Supabase](https://fastapicloud.com/docs/integrations/supabase-integration/) integration. Both integrations configure a `DATABASE_URL` secret automatically. You can also configure `DATABASE_URL` manually for another PostgreSQL provider.

## Configure the Application

### Environment Variables

Add these required [environment variables](https://fastapicloud.com/docs/builds-and-deployments/environment-variables/) to the FastAPI Cloud application:

* `PROJECT_NAME`: The name of the project, used in the API documentation and emails.
* `FIRST_SUPERUSER`: The email address of the first superuser.
* `FRONTEND_HOST`: The public URL of the application, such as the generated `https://your-app.fastapicloud.dev` URL or a custom domain.

To enable emails, add these optional environment variables with values from your email provider:

* `SMTP_HOST`
* `SMTP_USER`
* `EMAILS_FROM_EMAIL`

To enable Sentry, configure `SENTRY_DSN`.

### Secrets

Add these required values and mark them as secrets:

* `SECRET_KEY` protects stored connector credentials.
* `JWT_SECRET_KEY` signs login and reset tokens. If omitted, signing falls back to `SECRET_KEY`.
* `FIRST_SUPERUSER_PASSWORD`: The password of the first superuser.
* `DATABASE_URL`: The PostgreSQL connection URL, configured automatically when using a database integration.

To enable emails with an authenticated provider, add `SMTP_PASSWORD` as a secret.

You can generate secure values for `SECRET_KEY` and `FIRST_SUPERUSER_PASSWORD` with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Configure Continuous Deployment

The included `.github/workflows/deploy.yml` targets `master`. Pushes to this repository’s `main` branch do not deploy the app. After staging is configured, trigger the workflow manually from **Actions** and select `main`.

Log in to FastAPI Cloud and configure the [deploy token](https://fastapicloud.com/docs/advanced-features/deploy-tokens/) and application ID as GitHub repository secrets:

```bash
uv run fastapi login
uv run fastapi cloud setup-ci --secrets-only --app-id <your-app-id>
```

If the GitHub CLI is installed and authenticated, the command configures `FASTAPI_CLOUD_TOKEN` and `FASTAPI_CLOUD_APP_ID` automatically. Otherwise, it prints the values so you can add them in your repository under **Settings** > **Secrets and variables** > **Actions**.

The workflow runs database migrations and creates the first superuser before deploying. In the repository's **Settings** > **Secrets and variables** > **Actions** page, add these repository variables:

* `PROJECT_NAME`
* `FIRST_SUPERUSER`

Add these repository secrets:

* `DATABASE_URL`
* `SECRET_KEY`
* `FIRST_SUPERUSER_PASSWORD`

Use the same values configured in FastAPI Cloud. For `DATABASE_URL`, use the connection URL from your database provider. The database must be reachable from GitHub-hosted runners so the preparation step can connect to it.

The deployment workflow performs these steps:

1. Installs and builds the frontend into `backend/app/frontend`.
2. Runs `backend/scripts/prestart.sh` to apply database migrations and create the first superuser.
3. Deploys the project with `uv run fastapi deploy`.

## URLs

Replace `your-app.fastapicloud.dev` with the URL of your FastAPI Cloud application.

Application (frontend and API): `https://your-app.fastapicloud.dev`

Interactive API docs: `https://your-app.fastapicloud.dev/docs`

## Docker Compose

For deployment to your own server, see the [Docker Compose deployment guide](./deployment-docker-compose.md).

## GitHub Repository Automation

Install the following GitHub Apps to enable the included repository automation:

* [Latest Changes](https://github.com/apps/latest-changes) updates `release-notes.md` when a pull request is merged.
* [PR Push](https://github.com/apps/pr-push) lets the pre-commit workflow push automated fixes to pull request branches.
* [PR Submit](https://github.com/apps/pr-submit) lets the **Bump pre-commit hooks** and **Prepare Release** workflows create pull requests.

To publish backend coverage reports for your public repository, [install Artifact Viewer](https://github.com/apps/artifact-viewer/installations/new) and set the Actions repository variable `ARTIFACT_VIEWER_ENABLED` to `true`. This makes reports from pushes and pull requests (including forks) public and adds a coverage status to pull requests.

## k3s staging

See the [application and worker deployment contract](docs/k3s.md) for configuration, probes, storage and recovery checks.
