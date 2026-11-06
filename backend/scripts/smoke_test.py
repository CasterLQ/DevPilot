from importlib.metadata import version

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.mcp import MCPTools
from agno.workflow import Workflow
from mcp.server.mcpserver import MCPServer

from devpilot.config import Settings

assert all([Agent, SqliteDb, AgentOS, MCPTools, Workflow, MCPServer])
settings = Settings()
print("Configuration valid; model provider:", settings.model_provider)
for package in ("agno", "mcp", "fastembed", "lancedb", "sqlalchemy", "openai"):
    print(f"{package}=={version(package)}")
