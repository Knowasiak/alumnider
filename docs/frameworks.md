# Use Alumnider in your own agent

Two parts are enough in any framework:

1. Put the text of `skills/alumnider/SKILL.md` in the agent's instructions.
2. Give the agent a tool that runs the script, next to a web search tool.

The agent also needs a way to edit `alumni.json` and run `render`, for example file and shell tools. Without them it can search and verify, but it cannot save what it verified.

The OpenAI, LangChain and Claude examples were checked up to building the agent, without calling a model. The CrewAI example has not been run yet. [Tell us](https://github.com/Knowasiak/alumnider/issues) if a newer release breaks one.

## The tool

Save this as `alumni_tool.py` in the repository root. The OpenAI, LangChain and CrewAI examples import it.

```python
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = (ROOT / "skills/alumnider/SKILL.md").read_text(encoding="utf-8")
SCRIPT = ROOT / "skills/alumnider/scripts/alumnider.py"


def find_alumni(university: str, location: str = "", limit: int = 25, business_only: bool = False) -> str:
    """Find notable alumni of a university in open data. Roles are unverified and must be checked on the web."""
    command = [sys.executable, str(SCRIPT), "search", university, "--limit", str(limit), "--out", "alumnider-out"]
    if location:
        command += ["--location", location]
    if business_only:
        command += ["--focus", "business"]
    run = subprocess.run(command, capture_output=True, text=True, timeout=300)
    if run.returncode:
        return run.stderr[-2000:]
    people = json.loads(Path("alumnider-out/alumni.json").read_text(encoding="utf-8"))["people"]
    keep = ("name", "description", "current_role", "location", "contacts", "alumni_confidence")
    return json.dumps([{k: p.get(k) for k in keep} for p in people], ensure_ascii=False)
```

## OpenAI Agents SDK

```python
from agents import Agent, Runner, WebSearchTool, function_tool
from alumni_tool import SKILL, find_alumni

agent = Agent(name="Alumnider", instructions=SKILL, tools=[function_tool(find_alumni), WebSearchTool()])
print(Runner.run_sync(agent, "Find 10 founders who studied at IIT Bombay").final_output)
```

## LangChain

```python
from langchain.agents import create_agent
from alumni_tool import SKILL, find_alumni

agent = create_agent("<provider:model>", tools=[find_alumni], system_prompt=SKILL)  # add your web search tool
result = agent.invoke({"messages": [{"role": "user", "content": "Find 10 founders who studied at IIT Bombay"}]})
print(result["messages"][-1].content)
```

## CrewAI

```python
from crewai import Agent, Crew, Task
from crewai.tools import tool
from alumni_tool import SKILL, find_alumni

researcher = Agent(role="Alumni researcher", goal="Build a sourced alumni directory", backstory=SKILL,
                   tools=[tool("find_alumni")(find_alumni)])  # add your web search tool
task = Task(description="Find 10 founders who studied at IIT Bombay", expected_output="A table with sources", agent=researcher)
print(Crew(agents=[researcher], tasks=[task]).kickoff())
```

## Claude Agent SDK

The SDK loads skills from disk, so no extra tool is needed. Copy `skills/alumnider` to `.claude/skills/alumnider` in your project first.

```python
import asyncio
from claude_agent_sdk import ClaudeAgentOptions, query

options = ClaudeAgentOptions(setting_sources=["project"],
                             allowed_tools=["Skill", "Bash", "Read", "Edit", "WebSearch", "WebFetch"])

async def main():
    async for message in query(prompt="Find 10 founders who studied at IIT Bombay", options=options):
        print(message)

asyncio.run(main())
```

## Any other language

Run the script as a subprocess and read `alumnider-out/alumni.json`. The fields are described in [data-format.md](../skills/alumnider/references/data-format.md). Exit code 0 means success. Code 2 means an error, with the reason on standard error.

Run `render` before you show or store results. That step applies the contact rule to anything your agent added.
