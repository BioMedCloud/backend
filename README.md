# BioMedCloud backend

The API server of BioMedCloud, a cloud computing platform for biomedical image analysis. It is built with FastAPI and uses MySQL, Redis, and AWS (S3, SES, Lambda, Batch). See [BioMedCloud](https://github.com/BioMedCloud) for an overview of all components.

Related repositories: [`BioMedCloud-frontend`](https://github.com/BioMedCloud/BioMedCloud-frontend) (website), [`BioMedCloud-lambda-infra`](https://github.com/BioMedCloud/BioMedCloud-lambda-infra) (Lambda functions that submit, describe and terminate jobs), [`BioMedCloud-batch-infra`](https://github.com/BioMedCloud/BioMedCloud-batch-infra) (job queues and compute environments).

## Installation

### Install Miniconda

Install Miniconda from [its official website](https://www.anaconda.com/docs/getting-started/miniconda/main). Note that we use Miniconda instead of Anaconda Distribution, allowing for a smaller disk footprint.

Miniconda includes the CLI tool called "conda".

### Create a conda environment

Create a conda environment from the `environment.yml` file:

```shell
$ conda env create -f environment.yml
```

This creates a conda environment with Python and Poetry installed.

To verify that the new environment was installed, use

```shell
$ conda env list
```

Activate the environment:

```shell
$ conda activate back
```

### Install packages

Install the packages including those in the group "dev":

```shell
(back) $ poetry install --with dev
```

### Install git hooks

Use the tool `pre-commit` to install a git hook that checks git commit messages:

```shell
(back) $ pre-commit install --hook-type commit-msg
```

### Create the .env file

Create a file named `.env` in the root directory of this repo with the variables of the next section. Never commit it.

## Environment variables

Every variable without a default value is required, unless it is marked as optional. Generate each secret with `openssl rand -hex 32`.

### General

| Variable | Default | Description |
| --- | --- | --- |
| `ENV` | | `DEV` for development. Any other value, such as `PROD`, means production. |
| `HOST`, `PORT` | `127.0.0.1`, `8090` | Address the server listens on. Use `0.0.0.0` in a container. |
| `COOKIE_SECURE` | on, unless `ENV=DEV` | Whether browsers send the login cookies only over HTTPS. Set it to `false` only to test another `ENV` over plain HTTP. |
| `TEST_ACCOUNT_PASSWORD` | not set | Optional. If it is set and `ENV=DEV`, test accounts, including an admin, are created on startup. |

### Database and cache

| Variable | Default | Description |
| --- | --- | --- |
| `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USERNAME`, `MYSQL_PASSWORD` | | MySQL connection. The tables are created on startup if they don't exist. |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`, `REDIS_DB` | | Redis connection. Verification codes and login tickets are stored in Redis. |

### AWS

| Variable | Default | Description |
| --- | --- | --- |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | | Credentials for S3, SES and Lambda. |
| `AWS_REGION_NAME` | | Region of the resources above. |
| `AWS_REGION` | `us-east-2` | Region of the upload bucket. |
| `BUCKET` | | Bucket for the output of tasks. |
| `NANORESCLOUD_DATASET_BUCKET` | `nanorescloud-dataset` | Bucket for uploaded files. Set it to a bucket of your own. |
| `NANORESCLOUD_DATASET_PREFIX` | `uploads/` | Folder for uploaded files. |
| `LAMBDA_TRIGGER`, `LAMBDA_DESCRIBER`, `LAMBDA_TERMINATOR` | | Names or ARNs of the functions deployed from [`BioMedCloud-lambda-infra`](https://github.com/BioMedCloud/BioMedCloud-lambda-infra), by default `SMLMBatchTrigger`, `SMLMBatchDescriber`, `SMLMBatchTerminator`. |
| `TASK_OUTPUT_FILE_PRESIGNED_URL_EXPIRE_MINUTES` | `2` | Lifetime of the download links of results. |

### Login and email

| Variable | Default | Description |
| --- | --- | --- |
| `JWT_ACCESS_TOKEN_SECRET`, `JWT_RESET_PWD_TOKEN_SECRET` | | Two different secrets for signing tokens. |
| `JWT_ALGORITHM` | `HS256` | |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Lifetime of a login. |
| `JWT_RESET_PWD_TOKEN_EXPIRE_HOURS` | `2` | Lifetime of a link for resetting the password. |
| `SENDER_NAME`, `SENDER_EMAIL` | | Sender of emails. The address must be verified in SES. |
| `EMAIL_VERIFICATION_CODE_EXPIRE_MINUTES` | `5` | |
| `FRONTEND_SCHEME`, `FRONTEND_HOST`, `FRONTEND_PORT`, `FRONTEND_RESET_PWD_PATH` | | Parts of the link for resetting the password, such as `https`, `cloud.example.com`, `443`, `/user/reset-password`. |

### Google and GitHub login

These are needed only if the login of that provider is used.

| Variable | Default | Description |
| --- | --- | --- |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | | OAuth client created in the Google Cloud console. |
| `GOOGLE_REDIRECT_URI` | | `https://<frontend host>/api/auth/google/callback` |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | | OAuth app created in the GitHub settings. |
| `GITHUB_REDIRECT_URI` | | `https://<frontend host>/api/auth/github/callback` |
| `FRONTEND_REDIRECT_URL` | `http://localhost:8000/user/login` | Page of the frontend that completes the login, `https://<frontend host>/user/login`. |

The redirect URIs must have the same host as the frontend and be registered at the provider, because the login uses cookies that belong to that host. In development, `localhost` with any port works. The steps of the login are described in `src/api/oauth.py`.

### Cloud drives

| Variable | Default | Description |
| --- | --- | --- |
| `GOOGLE_DRIVE_SERVICE_ACCOUNT_INFO` | | Key of a Google service account with access to the Drive API, as JSON in one line. |
| `DROPBOX_ACCESS_TOKEN` | | Access token of a Dropbox app. |
| `DROPBOX_APP_KEY`, `DROPBOX_APP_SECRET`, `DROPBOX_REFRESH_TOKEN` | not set | Not used at the moment. They are meant for refreshing the access token, see `get_client` in `src/api/drives/dropbox.py`. |
| `GOOGLE_DRIVE_TEST_FILE_URL`, `ONEDRIVE_TEST_FILE_URL`, `SHAREPOINT_TEST_FILE_URL`, `DROPBOX_TEST_FILE_URL` | | Shared links used only by the tests, but the server doesn't start without them. Any valid URL works. |

## Run the server

Activate the environment:

```shell
$ conda activate back
```

Run the server:

```shell
(back) $ python main.py
```

## Deployment

1. Deploy [`BioMedCloud-batch-infra`](https://github.com/BioMedCloud/BioMedCloud-batch-infra), then [`BioMedCloud-lambda-infra`](https://github.com/BioMedCloud/BioMedCloud-lambda-infra). Create the two S3 buckets and verify the sender address in SES.
2. Allow the site to upload to and download from the buckets in their CORS configuration (`PUT` for uploads with `ETag` in `ExposeHeaders`, `GET` for results).
3. Provide MySQL and Redis, and set the environment variables. `ENV` must not be `DEV`.
4. Install the packages with `poetry install` and start the server with `python main.py`.
5. Serve the frontend over HTTPS and forward `/api/` of the same host to this server. If the frontend has another host than `cloud.nanorescloud.com` and calls the API directly, add the host to `allow_origins` in `src/main.py`.

Deploy matching versions of the backend and frontend together. The Google and GitHub logins don't work if only one of them has the exchange of login tickets (`POST /api/auth/oauth/token`).

## Testing

The tests need MySQL with an empty database named `temp_test_db`, whose tables are deleted after each test, and Redis. The other required environment variables can have any valid value.

To run all the Pytest tests:

```shell
(back) $ pytest
```

Tests that use real cloud drives or run real jobs on AWS are marked with `external` and skipped by default. They need real credentials and the four `*_TEST_FILE_URL` variables. The tests of tasks start jobs that cost money. To run them:

```shell
(back) $ pytest -m external
```

## Package management

To add a new package to `pyproject.toml` and install it:

```shell
(back) $ poetry add [NAME_OF_PACKAGE]
```

If the package is only needed in development (e.g., only needed to test the project or to build the documentation), add the package as development dependency:

```shell
(back) $ poetry add --group dev [NAME_OF_PACKAGE]
```

## Uninstallation

To remove the environment:

```shell
$ conda remove --name back --all
```

## License

Licensed under the [Apache License 2.0](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for code adapted from other projects.
