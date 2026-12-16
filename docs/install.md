# Install Alumnider

You need Python 3.9 or later and an agent that can run commands and search the web. Check with `python3 --version`.

## Any agent, one command

```bash
npx skills add Knowasiak/alumnider
```

The installer finds your agents and asks where to put the skill. Useful options:

```bash
npx skills add Knowasiak/alumnider -g                # for all your projects
npx skills add Knowasiak/alumnider -a claude-code    # for one agent
npx skills update alumnider                          # update later
```

## Native plugins

| Agent | Steps |
|---|---|
| Claude Code | `/plugin marketplace add Knowasiak/alumnider`, then `/plugin install alumnider@alumnider` |
| Gemini CLI | `gemini extensions install https://github.com/Knowasiak/alumnider` |
| Claude app | Upload `alumnider.skill` from the [latest release](https://github.com/Knowasiak/alumnider/releases/latest) where you manage your skills |

The repository also includes manifests for Codex and Cursor plugins. Until Alumnider is listed in their marketplaces, use `npx skills add` for those two.

## By hand

Copy the folder `skills/alumnider` into your agent's skills folder:

```bash
git clone https://github.com/Knowasiak/alumnider
mkdir -p ~/.claude/skills
cp -R alumnider/skills/alumnider ~/.claude/skills/
```

| Agent | Folder for all projects | Folder for one project |
|---|---|---|
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| Codex | `~/.agents/skills/` | `.agents/skills/` |
| Cursor | `~/.cursor/skills/` | `.agents/skills/` |
| Gemini CLI | `~/.gemini/skills/` | `.agents/skills/` |
| GitHub Copilot | `~/.copilot/skills/` | `.agents/skills/` |
| OpenCode | `~/.config/opencode/skills/` | `.agents/skills/` |
| Windsurf | `~/.codeium/windsurf/skills/` | `.windsurf/skills/` |
| Cline, Warp, Zed | `~/.agents/skills/` | `.agents/skills/` |
| Roo Code | `~/.roo/skills/` | `.roo/skills/` |
| Kilo Code | `~/.kilo/skills/` | `.agents/skills/` |
| Goose | `~/.config/goose/skills/` | `.agents/skills/` |
| Qwen Code | `~/.qwen/skills/` | `.qwen/skills/` |
| Grok Build | `~/.grok/skills/` | `.grok/skills/` |
| OpenHands | `~/.openhands/skills/` | `.openhands/skills/` |
| OpenClaw | `~/.openclaw/skills/` | `skills/` |
| Hermes Agent | `~/.hermes/skills/` | `.hermes/skills/` |

These paths come from the [vercel-labs/skills list](https://github.com/vercel-labs/skills/blob/main/docs/agents.md), which covers more agents and stays current.

## Agents without skills support

Give the agent this instruction, with the real path:

```text
Read /path/to/alumnider/skills/alumnider/SKILL.md and follow it to find the notable alumni of <university>.
```

A chatbot that cannot run commands can still follow `SKILL.md` with web search. It will miss the open-data list and the automatic contact checks.

## Check that it works

Ask your agent: `Use alumnider to list 5 notable alumni of the University of Lagos.`

Or test the script alone:

```bash
python3 skills/alumnider/scripts/alumnider.py search "University of Lagos" --limit 5
```

## Problems

| You see | Do this |
|---|---|
| `the name is ambiguous` | Add `--location`, or copy a code from the list into `--qid` |
| `no university found` | Use the full official name |
| `request to query.wikidata.org failed` | Check your network or sandbox settings. If Wikidata is busy, wait a minute and try again |
| The agent ignores the skill | Say "use alumnider", or restart the agent so that it loads new skills |

## Remove it

```bash
npx skills remove alumnider
```

Lists you made stay in the folders where you saved them. Delete the ones you no longer need.
