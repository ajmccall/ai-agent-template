# Per-Repo AI Agent Profiles

Keep GitHub, Copilot, Codex, Claude, Gemini, Pi, Atlassian CLI, Freehand and Google Cloud CLI state scoped to a single repository.

This template uses `direnv` to make CLI profile directories repo-local under `.agent-profile/` instead of reusing their default home-directory locations. Credential isolation depends on the tool: system keychains, inherited tokens, and external provider credentials can still be shared.

**Good for:** consultants, agencies, multi-org teams, and anyone separating personal/work AI accounts.

## Supported tools and account scopes

| Tool | Repo-local scope | Account/provider model |
|---|---|---|
| GitHub CLI | GitHub CLI profile | GitHub |
| Copilot CLI | Copilot CLI profile (`COPILOT_HOME`) | GitHub, MCP servers, plugins, sessions |
| Codex | Codex CLI profile | OpenAI / ChatGPT |
| Claude CLI | Claude CLI profile plus repo-local statusline bootstrap | Anthropic |
| Gemini CLI | Gemini CLI profile | Google |
| Pi TUI | Pi agent directory (`auth.json`, settings, sessions) | Multi-provider: GitHub Copilot, OpenAI Codex, Claude, Gemini, and API-key providers |
| Freehand | Freehand home (`FREEHAND_HOME`): auth, config, sessions and other local state | ChatGPT sign-in and multi-provider API keys; optional Copilot SDK |
| Atlassian CLI | ACLI config files (`ACLI_CONFIG_DIR`); system keychain credentials may be shared | Atlassian / Jira / Confluence / Rovo Dev / Admin |
| Google Cloud CLI | gcloud config (`CLOUDSDK_CONFIG`): credentials, active account, default project, Application Default Credentials | Google Cloud |

## Sections

[Why this exists](#why-this-exists) · [Quick start](#quick-start) · [Common use cases](#common-use-cases) · [How it works](docs/how-it-works.md)

## Why this exists

Most AI CLIs store auth and config globally in `~/.config`, `~/.copilot`, `~/.claude`, or other home-directory locations.

That becomes painful when you:
- work across multiple clients
- switch between personal and work accounts
- need different GitHub identities in different repos
- want to avoid accidental cross-client auth reuse

This template makes auth local and explicit:
- one repo = one local profile directory
- fast switching with `direnv`
- safer account separation
- easy to inspect, back up, or remove

### Before
- one global login shared across repos
- easy to authenticate the wrong client/account
- CLI state spread across your home directory

### After
- repo-local auth where supported, with tool-specific credential caveats
- account switching tied to `cd` + `direnv`
- repo-local config under `.agent-profile/`

## Common use cases

### Consultant or freelancer
Use different GitHub / Claude / Codex / Gemini / Atlassian / Google Cloud accounts for different client repositories.

### Agency or studio
Keep customer AI credentials isolated per project instead of sharing one global machine-wide login.

### Personal + work separation
Use one identity for company repos and another for side projects.

### Testing and demos
Create temporary or sandboxed agent profiles without disturbing your normal setup.

## 🚧 See it in action

## Quick start

### Automated installation

The installer requires Bash 4+ (the macOS system Bash 3.2 is too old; use a Homebrew-installed Bash).

Run the interactive installer from your target repository:

```shell
cd /path/to/your/project
bash /path/to/ai-agent-profile-template/install.sh
```

Or provide the target directory as an argument:

```shell
/path/to/ai-agent-profile-template/install.sh /path/to/your/project
```

### What the installer does

- checks for `direnv`
- downloads `gum` for interactive selection when possible
- detects agents already configured in `.envrc`
- lets you choose which additional agents to configure
- preserves existing agents without re-running their auth setup
- creates `.agent-profile/` directories for selected agents, including Copilot, Pi, Atlassian CLI, Freehand and Google Cloud CLI if selected
- creates a repo-local Claude statusline script and wires it through `.claude/settings.local.json`
- generates or updates the installer-managed `.envrc` section
- runs `direnv allow` after generating or updating `.envrc`
- updates `.gitignore`
- optionally copies `Brewfile`
- if GitHub CLI is installed and you selected GitHub CLI, can optionally run repo-local `gh auth login`
- if Freehand is installed and newly selected, offers repo-local `freehand login` (ChatGPT sign-in)
- if Google Cloud CLI is installed and newly selected, offers repo-local `gcloud auth login` and asks for a default project ID
- prints any remaining post-install steps

### After install

If the installer generated or updated `.envrc`, it runs `direnv allow` automatically.
If that fails, the installer will tell you to run it manually.

Then use your normal AI CLIs as usual.

Most tools will prompt you to authenticate on first run.

#### GitHub CLI Additional Steps

GitHub CLI and Freehand can also be authenticated during installation: when GitHub CLI is newly added, the installer can run repo-local auth or tell you to run this one-time setup step:

```shell
GH_CONFIG_DIR="$PWD/.agent-profile/gh" gh auth login
```

Copilot CLI uses `COPILOT_HOME`, so its MCP servers, plugins, sessions, and auth state are stored under `.agent-profile/copilot` when that agent is selected. It will prompt for authentication on first use if the local profile is empty.

#### Atlassian CLI

Select **Atlassian CLI** to keep its configuration files under `.agent-profile/acli/`. This does **not** isolate its system keychain credentials: profiles using the same product/account identity can share stored credentials across repositories and global CLI use. See [Atlassian CLI credential caveats](docs/how-it-works.md#atlassian-cli) before relying on it for account separation.

#### Freehand

Select **Freehand** in the installer to store its local state under `.agent-profile/freehand` using `FREEHAND_HOME`. When Freehand is newly added and its CLI is installed, the interactive installer offers to run repo-local `freehand login` (ChatGPT sign-in). It does not repeat login on reruns for an already configured Freehand profile.

If you skip login, it fails, the CLI is missing, or the installer is non-interactive, the summary prints this manual step. Install the Freehand CLI separately if needed, then run:

```shell
FREEHAND_HOME="$PWD/.agent-profile/freehand" freehand login
```

This uses ChatGPT sign-in. For an API key, use `freehand login openai` or `freehand login anthropic` after `direnv` has loaded the repo environment. Existing global Freehand credentials are not copied.

`FREEHAND_HOME` scopes Freehand's own state, not every provider's credential sources. Environment API keys and external provider credentials can still be used; see [Freehand provider caveats](docs/how-it-works.md#freehand).

#### Google Cloud CLI

Select **Google Cloud CLI** to point `CLOUDSDK_CONFIG` at `.agent-profile/gcloud`. gcloud keeps its credentials, active account, default project and Application Default Credentials (ADC) in that directory, so each repository has its own Google login and project. Once `direnv` loads the repo, plain `gcloud` commands use them.

When gcloud is newly added and installed, the interactive installer offers to run repo-local `gcloud auth login` and asks for a default project ID. To do it yourself, or to change them later:

```shell
CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud auth login
CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud config set project YOUR_PROJECT_ID
# Optional: ADC for Terraform, client libraries and SDKs
CLOUDSDK_CONFIG="$PWD/.agent-profile/gcloud" gcloud auth application-default login
```

Check what the repo is using with `gcloud config list`. The generated `.envrc` also unsets inherited gcloud account and project overrides and `GOOGLE_APPLICATION_CREDENTIALS`, so global settings can't pick the account or project. See [Google Cloud CLI notes](docs/how-it-works.md#google-cloud-cli).

## Manual setup

<details>
<summary>Show manual setup steps</summary>

Install local tooling:

```shell
brew bundle
```

Enable `direnv` in your shell (one-time setup):

```shell
# zsh
echo 'eval "$(direnv hook zsh)"' >> ~/.zshrc
```

Open a new shell after adding the hook.

Configure repo-local environment:

```shell
cp .envrc.example .envrc
mkdir -p .agent-profile/{gh,copilot,codex,claude,gemini,pi,acli,freehand,gcloud}
direnv allow
```

Then use your normal AI CLIs as usual.

Most tools will prompt you to authenticate on first run.

If you want GitHub CLI in this repo-local profile, run:

```shell
GH_CONFIG_DIR="$PWD/.agent-profile/gh" gh auth login
```

</details>

## How it works

Short version:
- `direnv` loads `.envrc` when you enter the repo
- `.envrc` points each CLI at `.agent-profile/...`
- each repository gets its own local auth/config state

For the implementation details, see [docs/how-it-works.md](docs/how-it-works.md).

## How to uninstall

Remove the repo-local files and stop loading them with `direnv`:

```shell
rm -rf .agent-profile .envrc
```

Optionally remove the ignore entries from `.gitignore` if you no longer want them:

```gitignore
.envrc
.agent-profile/
.claude/settings.local.json
```

## FAQ

### Is `.agent-profile/` committed?
No. The installer adds `.envrc`, `.agent-profile/`, and `.claude/settings.local.json` to `.gitignore`.

### Do I need every tool?
No. The installer generates directories and env vars only for the agents you select.

### Can I keep using global auth elsewhere?
Yes. This setup only affects repositories where you enable it.

### Does this work from subdirectories?
Yes. Paths are anchored from the `.envrc` location so the profile stays repo-scoped.

## Running installer tests

The tests use temporary repositories and stubbed `gum` / `direnv` commands; they do not log in or change your real profiles. Use Python 3 and Bash 4+:

```shell
python3 -m unittest discover -s tests -v
# macOS, if the default bash is still 3.2:
BASH_BIN="$(brew --prefix)/bin/bash" python3 -m unittest discover -s tests -v
```

## Suggested future improvements

- add a GIF showing switching between two GitHub accounts across repos
- add screenshots of the installer flow
- add a troubleshooting doc for shell / `direnv` issues
- add example team workflows for agencies and consultancies

## License

See [LICENSE](LICENSE).
