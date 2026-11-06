import pytest

from devpilot.config import Settings
from devpilot.knowledge import ProjectKnowledge
from devpilot.mcp_server import WorkspaceFiles


def test_configuration_requires_explicit_online_credentials(tmp_path):
    with pytest.raises(ValueError, match="MODEL"):
        Settings(_env_file=None, model_provider="openai", model_id="", model_api_key="")
    assert Settings(_env_file=None).model_provider == "mock"


def test_deepseek_flash_configuration():
    from agno.models.deepseek import DeepSeek

    from devpilot.models import make_model

    settings = Settings(
        _env_file=None,
        model_provider="deepseek",
        model_id="deepseek-flash",
        model_api_key="test-placeholder",
    )
    model = make_model(settings, "Planner")
    assert isinstance(model, DeepSeek)
    assert model.id == "deepseek-flash"
    assert model.base_url == "https://api.deepseek.com"
    assert model.use_thinking is False


def test_files_are_readonly_and_bounded(tmp_path):
    (tmp_path / "guide.md").write_text("retry timeout", encoding="utf-8")
    (tmp_path / ".env").write_text("secret", encoding="utf-8")
    files = WorkspaceFiles(tmp_path, max_bytes=30)
    assert files.read_project_file("guide.md")["content"] == "retry timeout"
    assert files.search_project_files("timeout")["matches"][0]["path"] == "guide.md"
    for path in ["../outside.md", str(tmp_path / "guide.md"), ".env", "missing.md"]:
        assert "error" in files.read_project_file(path)
    (tmp_path / "large.txt").write_text("x" * 31)
    assert "error" in files.read_project_file("large.txt")
    assert files.list_project_files()["files"] == ["guide.md"]


def test_symlink_escape_is_blocked(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("outside")
    try:
        (tmp_path / "link.txt").symlink_to(outside)
    except OSError:
        pytest.skip("Windows symlink privilege unavailable")
    assert "error" in WorkspaceFiles(tmp_path).read_project_file("link.txt")


@pytest.mark.integration
def test_real_knowledge_reindex_and_no_match(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "retry.md").write_text(
        "# Retry timeout\n重试超时：重试最多三次，避免请求雪崩。", encoding="utf-8"
    )
    kb = ProjectKnowledge(docs, tmp_path / "vectors")
    assert kb.reindex() == 1
    hits = kb.search("重试超时 retry timeout")
    assert hits and hits[0]["source"] == "retry.md"
    assert "三次" in hits[0]["content"]
    assert kb.search("zzzzqxv987654") == []
    (docs / "retry.md").unlink()
    assert kb.reindex() == 0
    assert kb.search("retry") == []
