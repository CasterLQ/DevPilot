import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from devpilot.config import Settings


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    workspace_root: Path
    knowledge_dir: Path
    vector_dir: Path
    github_repository: str = ""


class ProjectRegistry:
    def __init__(self, settings: Settings):
        self.projects = {
            "default": ProjectConfig(
                project_id="default",
                workspace_root=settings.workspace_root,
                knowledge_dir=settings.knowledge_dir,
                vector_dir=settings.vector_dir,
                github_repository=settings.github_repository,
            )
        }
        if settings.projects_file:
            path = settings.projects_file.resolve()
            for raw in json.loads(path.read_text(encoding="utf-8")):
                for key in ("workspace_root", "knowledge_dir", "vector_dir"):
                    value = Path(raw[key])
                    raw[key] = (
                        value.resolve() if value.is_absolute() else (path.parent / value).resolve()
                    )
                project = ProjectConfig.model_validate(raw)
                if project.project_id in self.projects:
                    raise ValueError("Duplicate project identifier")
                if any(
                    project.vector_dir.is_relative_to(p.vector_dir)
                    or p.vector_dir.is_relative_to(project.vector_dir)
                    for p in self.projects.values()
                ):
                    raise ValueError(
                        "Project vector stores must use separate non-overlapping directories"
                    )
                if any(
                    project.knowledge_dir.is_relative_to(p.knowledge_dir)
                    or p.knowledge_dir.is_relative_to(project.knowledge_dir)
                    for p in self.projects.values()
                ):
                    raise ValueError("Project knowledge directories must not overlap")
                self.projects[project.project_id] = project

    def get(self, project_id: str) -> ProjectConfig:
        if project_id not in self.projects:
            raise ValueError("Unknown project")
        return self.projects[project_id]
