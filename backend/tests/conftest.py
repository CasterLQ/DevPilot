import pytest

from devpilot.config import Settings


@pytest.fixture
def p14_settings(tmp_path):
    return Settings(
        _env_file=None,
        database_url="sqlite:///" + (tmp_path / "p14.db").as_posix(),
        vector_dir=tmp_path / "vectors",
    )


@pytest.fixture
def p14_knowledge():
    class Knowledge:
        def search(self, query):
            return [
                {
                    "source": "guide.md",
                    "evidence_id": "knowledge:default:guide.md:version",
                    "content": "项目重试最多三次；报告事实应有证据。 " + query,
                    "score": 0.9,
                }
            ]

    return Knowledge()
