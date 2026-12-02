from app.core.utils import generate_github_link


def test_github_citation_uses_the_indexed_commit_and_encodes_file_paths():
    revision = "a" * 40
    assert generate_github_link(
        "https://github.com/Example/CodeRAG.git",
        "src/a file.py",
        10,
        13,
        revision,
    ) == (f"https://github.com/Example/CodeRAG/blob/{revision}/src/a%20file.py#L10-L13")


def test_github_citation_is_omitted_without_a_trusted_commit_or_path():
    assert (
        generate_github_link("https://github.com/example/repo", "src/main.py", 1, 1)
        == ""
    )
    assert (
        generate_github_link(
            "https://github.com.example.invalid/example/repo",
            "src/main.py",
            1,
            1,
            "a" * 40,
        )
        == ""
    )
    assert (
        generate_github_link(
            "https://github.com/example/repo",
            "../secrets.txt",
            1,
            1,
            "a" * 40,
        )
        == ""
    )
