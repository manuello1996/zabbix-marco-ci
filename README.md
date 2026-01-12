# Zabbix 7.0 Global Macro CI/CD

Python CLI tool to export Zabbix global macros into a Git repository, track deletions, and keep history in Git.

## Project structure
```
macro_ci.py
macroci/
  __init__.py
  cli.py
  commands.py
  config.py
  git_repo.py
  macros.py
  reporting.py
  zabbix_api.py
```

Modules:
- `macro_ci.py`: CLI entrypoint.
- `macroci/cli.py`: argument parsing and command dispatch.
- `macroci/commands.py`: export/import/list/diff command handlers.
- `macroci/config.py`: settings loading and validation.
- `macroci/git_repo.py`: git operations and repo management.
- `macroci/macros.py`: macro normalization, filters, and file helpers.
- `macroci/reporting.py`: JSON/YAML report rendering and output.
- `macroci/zabbix_api.py`: Zabbix API interactions.

## Requirements
- Python 3.9+
- Git
- Zabbix API access

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

## Configuration
Copy `settings.example.yaml` to `settings.yaml` and edit:

- `zabbix`: URL and auth (token preferred, otherwise username/password).
- `git`: repository URL, branch, local path for the working copy, commit identity.
- `export`: where macro files and deletions are stored inside the repo.
If using a PAT over HTTPS, set `git.auth.method: https_pat` and provide `git.auth.token` (and optional `git.auth.username`).

### Settings file reference
`settings.yaml` controls connectivity, repo settings, and export layout. Use `settings.example.yaml` as a template.

Required keys:
- `zabbix.url`: Zabbix API URL (e.g. `https://zabbix.example.com/api_jsonrpc.php`).
- `zabbix.token` or `zabbix.username`/`zabbix.password`: authentication.
- `git.repo_url`: Git remote URL.
- `git.branch`: branch name to use.
- `git.local_path`: local working directory for the repo.
- `export.macros_dir`: folder for macro YAML files inside the repo.
- `export.deleted_dir`: folder for deleted macro archives.
- `export.deleted_log`: CSV path for deletion log.

Optional keys:
- `git.author_name`, `git.author_email`: commit identity.
- `git.commit_message`: default export commit message.
- `git.push`: set `false` to disable push by default.
- `git.auth.method`: `https_pat` to embed a PAT in the URL.
- `git.auth.username`: optional username for PAT URLs.
- `git.auth.token`: the PAT token.
- `export.snapshot_file`: snapshot file name (default `macros_snapshot.yaml`).
- `export.include`, `export.ignore`: regex lists used as default filters.

## Usage
Export macros and push to Git:

```bash
python macro_ci.py export --settings settings.yaml
```

Use `--no-push` to skip the push step, or `--dry-run` to preview changes without writing.
Use `--format json|yaml` to output an export report (default is `json`).
Use `--no-fetch` to skip `git fetch/pull` and use the local repo as-is.
Use `--output <file>` to save the export report.

List macros without writing to Git:

```bash
python macro_ci.py list --settings settings.yaml --format json
```

Formats: `json` (default), `yaml`. Use `--output <file>` to save the report.

Compare Zabbix vs repo:

```bash
python macro_ci.py diff --settings settings.yaml
```

Use `--format json|yaml` to choose the report format (default is `json`).
Use `--output <file>` to save the diff report. Use `--no-fetch` to avoid updating the local repo.

Import macros from the Git repo into Zabbix (skips secret macros):

```bash
python macro_ci.py import --settings settings.yaml
```

Import a single macro:

```bash
python macro_ci.py import --settings settings.yaml --name "{$SNMP_COMMUNITY}"
```

Preview import without writing:

```bash
python macro_ci.py import --settings settings.yaml --dry-run
```

Only update existing macros (do not create missing ones):

```bash
python macro_ci.py import --settings settings.yaml --no-create
```

Use `--no-fetch` to avoid updating the local repo during import.
Use `--create` to create macros that are missing in Zabbix during import.
When using `--name`, you can pass the full macro (e.g. `{$SNMP_COMMUNITY}`) or omit the `{$}` and the tool will add it.

Filter by macro name (regex):

```bash
python macro_ci.py export --settings settings.yaml --include "^\\{\\$APP_"
python macro_ci.py list --settings settings.yaml --ignore "SECRET"
python macro_ci.py import --settings settings.yaml --include "^\\{\\$APP_"
```

## Report formats
All commands emit JSON by default. `export` and `list` also support `--format yaml`.

### Export report (`export --format json|yaml`)
Fields:
- `dry_run`: `true` when `--dry-run` is used.
- `fetched`: number of macros fetched from Zabbix after filters.
- `added`: macro names present in Zabbix but not in the repo.
- `deleted`: macro names present in the repo but not in Zabbix.
- `changed`: macro names that differ between Zabbix and the repo.

### Import report (`import`)
Fields:
- `dry_run`: `true` when `--dry-run` is used.
- `updated`: macro names updated in Zabbix.
- `created`: macro names created in Zabbix.
- `skipped_secrets`: macro names skipped because they are secret (`type: 1` or `HIDDEN_VALUE`).
- `missing`: macro names that could not be processed.
- `passed`: macro names that already match and needed no change.
- `counts`: totals for each section.

`missing` includes cases such as:
- a `--name` macro not found in the repo,
- invalid repo macro files,
- macros without `globalmacroid` in Zabbix,
- `--no-create` with a macro missing in Zabbix.

### Diff report (`diff`)
Fields:
- `added`: list of objects with `{name, new}` for macros only in Zabbix.
- `deleted`: list of objects with `{name, old}` for macros only in the repo.
- `changed`: list of objects with `{name, old, new}` for macros that differ.
- `counts`: totals for each section.

### List report (`list --format json|yaml`)
Output is a list of macro objects:
- `name`, `value`, `description`, `type`

## Notes
- Macro files are stored as YAML; each file includes the macro name and value.
- Deleted macros are moved to the `deleted` folder and logged with a timestamp.
- A full snapshot is written to `export.snapshot_file` on each export.
- Value changes are not tracked separately; Git history handles diffs.
- Export creates separate commits for added/updated/deleted macros and pushes once.
- `git.commit_message` is used as a base prefix for each commit message.
