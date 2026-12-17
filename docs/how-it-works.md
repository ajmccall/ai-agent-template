# How It Works

This repo uses `direnv` to make AI CLI auth and config local to a repository.

## The core idea

Most CLI tools store auth in global locations under your home directory.
That means one login often gets reused everywhere on your machine.

This template redirects each tool to a repo-local directory instead:

```text
your-repo/
├── .envrc
└── .agent-profile/
    ├── gh/
    ├── copilot/
    ├── codex/
    ├── claude/
    ├── gemini/
    ├── pi/
    ├── acli/
    ├── freehand/
    └── gcloud/
```

When you `cd` into the repo, `direnv` loads `.envrc`, and the selected tools pick up config from `.agent-profile/...`.

## Environment variables used

Depending on which agents you select, the installer writes some of these variables to `.envrc`:

```shell
export GH_CONFIG_DIR="${PROFILE_DIR}/gh"
export GH_TOKEN=""
export GITHUB_TOKEN=""
export COPILOT_HOME="${PROFILE_DIR}/copilot"
export CODEX_HOME="${PROFILE_DIR}/codex"
export CLAUDE_CONFIG_DIR="${PROFILE_DIR}/claude"
export GEMINI_CLI_HOME="${PROFILE_DIR}/gemini"
export PI_CODING_AGENT_DIR="${PROFILE_DIR}/pi"
export ACLI_CONFIG_DIR="${PROFILE_DIR}"
export FREEHAND_HOME="${PROFILE_DIR}/freehand"
export CLOUDSDK_CONFIG="${PROFILE_DIR}/gcloud"
```

## Why paths are anchored from `.envrc`

The generated `.envrc` uses:

```shell
REPO_ROOT="$(cd "$(dirname "${DIRENV_FILE}")" && pwd)"
PROFILE_DIR="${REPO_ROOT}/.agent-profile"
```

That matters because it keeps the profile repo-scoped even when commands are run from subdirectories.

Without anchoring to `DIRENV_FILE`, relative paths could depend on the current working directory and become inconsistent.

## Installer behavior

`install.sh` does the following:

1. validates the target directory
2. checks for `direnv`
3. uses `gum` for interactive selection when available and when a TTY exists
4. detects agents already configured in `.envrc`
5. creates `.agent-profile/` and selected subdirectories
6. creates a repo-local Claude statusline script and local project settings for Claude profiles
7. generates or updates the installer-managed `.envrc` section
8. runs `direnv allow` after generating or updating `.envrc`
9. updates `.gitignore` with local-only entries
10. optionally copies `Brewfile`

On reruns, already configured agents are preserved. Setup steps with side effects, such as GitHub CLI, Freehand or Google Cloud CLI authentication, only run when the relevant agent is newly added.

## Why `.gitignore` is updated

These files should stay local:

```gitignore
.envrc
.agent-profile/
.claude/settings.local.json
```

That prevents repo-local auth state from being committed.

## Tool-specific notes

### GitHub CLI
GitHub auth is redirected with:

```shell
export GH_CONFIG_DIR="${PROFILE_DIR}/gh"
```

Authenticate with:

```shell
GH_CONFIG_DIR="$PWD/.agent-profile/gh" gh auth login
```

### Copilot CLI
Copilot CLI is redirected with:

```shell
export COPILOT_HOME="${PROFILE_DIR}/copilot"
```

This scopes Copilot's auth state, MCP server configuration, plugins, sessions, and settings away from the default `~/.copilot` directory.

### Codex
Codex is redirected with:

```shell
export CODEX_HOME="${PROFILE_DIR}/codex"
```

### Claude
Claude is redirected with:

```shell
export CLAUDE_CONFIG_DIR="${PROFILE_DIR}/claude"
```

When Claude is selected, the installer also creates `.agent-profile/claude/statusline.sh` and wires it through `.claude/settings.local.json`. Claude Code reads `statusLine` from its normal settings scopes, so the script lives in the repo-local profile while the setting itself is placed in Claude's project-local settings file.

### Gemini
Gemini is redirected with:

```shell
export GEMINI_CLI_HOME="${PROFILE_DIR}/gemini"
```

### Pi
Pi is redirected with:

```shell
export PI_CODING_AGENT_DIR="${PROFILE_DIR}/pi"
```

This scopes Pi's repo-local `auth.json`, `settings.json`, sessions, and other agent state away from the default `~/.pi/agent` directory.

### Atlassian CLI
Atlassian CLI is redirected with:

```shell
export ACLI_CONFIG_DIR="${PROFILE_DIR}"
```

ACLI treats `ACLI_CONFIG_DIR` as a base config directory and writes its own files under an `acli/` child directory. With this template, ACLI configuration files are stored under `.agent-profile/acli/`.

Credential caveats:

- `ACLI_CONFIG_DIR` redirects configuration files, not the system keychain. ACLI 1.3.19 on macOS uses the shared `acli` keychain service with product/account identifiers, not a repository-specific credential namespace.
- Profiles using the same product/account identity can therefore share credentials across repositories and global CLI use. Login or logout for that identity can affect other profiles; separate config directories do not guarantee independent tokens.
- The installer does not copy global credentials or change ACLI's keychain behavior. If you require independent credentials for the same identity, use separate OS users or another isolated environment.

Authenticate using the repo-local configuration, for example:

```shell
ACLI_CONFIG_DIR="$PWD/.agent-profile" acli jira auth login --web
```

### Freehand
Freehand is redirected with:

```shell
export FREEHAND_HOME="${PROFILE_DIR}/freehand"
```

This replaces the default `~/.freehand` location for Freehand's own state, including `auth.json`, `config.json`, model cache, history, sessions, snapshots and traces. The installer creates a new profile without copying global credentials. When Freehand is newly selected and its CLI is installed, an interactive confirmation offers to run repo-local `freehand login` (ChatGPT sign-in). Skipped, failed, unavailable, or non-interactive login produces a manual command in the summary rather than failing installation. Rerunning the installer detects `FREEHAND_HOME` in `.envrc` and preserves Freehand alongside other configured tools.

Authenticate with the repo-local profile:

```shell
FREEHAND_HOME="$PWD/.agent-profile/freehand" freehand login
```

The default login uses ChatGPT. After `direnv` loads the repo environment, `freehand login openai` and `freehand login anthropic` save API keys to the local profile instead.

Provider caveats:

- Inherited API-key environment variables can still supply credentials; `FREEHAND_HOME` does not clear them.
- Optional Copilot support uses the official SDK's credential store, not Freehand's `auth.json`. The installed Freehand version gives that SDK a base directory at `$FREEHAND_HOME/copilot-sdk`, but system secure storage and inherited GitHub tokens (`COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN`) can still affect authentication. `COPILOT_HOME` is for the separate Copilot CLI profile, not a substitute for `FREEHAND_HOME`.
- Cloud-backed providers can use external credentials such as Google Cloud sign-in or AWS credentials; these are not redirected by `FREEHAND_HOME`.

### Google Cloud CLI
The Google Cloud CLI is redirected with:

```shell
export CLOUDSDK_CONFIG="${PROFILE_DIR}/gcloud"
unset CLOUDSDK_ACTIVE_CONFIG_NAME CLOUDSDK_CORE_ACCOUNT CLOUDSDK_CORE_PROJECT
unset CLOUDSDK_AUTH_ACCESS_TOKEN_FILE CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE
unset CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT GOOGLE_APPLICATION_CREDENTIALS
```

`CLOUDSDK_CONFIG` replaces the default `~/.config/gcloud` directory. gcloud stores its credential database, named configurations (active account, default project, region and other properties) and Application Default Credentials there, so a repository's Google identity and project are separate from your global gcloud setup. Google client libraries also read ADC from `CLOUDSDK_CONFIG`.

The `unset` lines drop overrides inherited from your shell. Otherwise a global `CLOUDSDK_CORE_PROJECT`, `CLOUDSDK_CORE_ACCOUNT` or `GOOGLE_APPLICATION_CREDENTIALS` would take precedence over the repo-local configuration. `direnv` restores them when you leave the repository.

When gcloud is newly selected and installed, an interactive installer offers `gcloud auth login` for the repo-local profile, then asks for a default project ID and runs `gcloud config set project`. Skipped, failed, unavailable or non-interactive setup prints manual commands instead of failing installation:

```shell
CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud auth login
CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud config set project YOUR_PROJECT_ID
CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud auth application-default login  # optional ADC
```

To pin the account or project in `.envrc` instead of the gcloud configuration, export `CLOUDSDK_CORE_ACCOUNT` or `CLOUDSDK_CORE_PROJECT` **after** the installer-managed block, so the `unset` lines don't clear them.

Caveats:

- `GOOGLE_CLOUD_PROJECT` is left alone because other tools, such as Gemini CLI, use it. Client libraries may prefer it to the gcloud project, so unset or set it per repository if that matters.
- Existing global gcloud credentials are not copied; each repository signs in separately.

## Operational model

A typical workflow looks like this:

1. enter a repository
2. `direnv` loads that repo's `.envrc`
3. CLI config paths point at that repo's `.agent-profile/`
4. the tool uses the repo-local login state
5. leaving the repo removes those environment variables

## When this is most useful

- multi-client consulting
- agencies supporting several orgs
- personal/work separation
- demos, sandboxes, and temporary accounts

## Caveats

- this relies on `direnv` being installed and enabled in your shell
- each CLI must support config redirection through environment variables
- existing global auth is not migrated automatically
- some tools may still read additional global state depending on their implementation

## Related files

- `README.md` — overview and quick start
- `install.sh` — interactive installer
- `.envrc.example` — example repo-local environment file
- `Brewfile` — local tooling dependencies
