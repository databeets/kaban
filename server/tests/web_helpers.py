from pathlib import Path

INDEX = b"<!doctype html><title>kaban-test-index</title>\n"
SECRET = b"kaban-secret-marker"


def make_web_dir(parent: Path) -> Path:
    """`parent/web` with an index, assets, hidden files and links, plus a secret."""
    web = parent / "web"
    (web / "assets" / "fonts").mkdir(parents=True)
    (web / "docs").mkdir()
    (web / ".git").mkdir()
    (parent / "secret.txt").write_bytes(SECRET)
    (web / "index.html").write_bytes(INDEX)
    (web / "favicon.ico").write_bytes(b"ico")
    (web / "docs" / "guide.txt").write_bytes(b"guide")
    (web / "assets" / "app-1a2b3c.js").write_bytes(b"console.log(1)\n")
    (web / "assets" / "fonts" / "body-9f8e.woff2").write_bytes(b"font")
    (web / "assets" / "logo-77aa.png").write_bytes(bytes(range(256)))
    (web / "assets" / "my file.txt").write_bytes(b"spaced")
    (web / "assets" / "café.txt").write_bytes(b"cafe")
    (web / "assets" / ".DS_Store").write_bytes(b"junk")
    (web / ".env").write_bytes(b"kaban-hidden-marker")
    (web / ".git" / "config").write_bytes(b"gitconfig")
    (web / "assets" / "app.js").symlink_to("app-1a2b3c.js")
    (web / "leak.txt").symlink_to(parent / "secret.txt")
    (web / "assets" / "leak.txt").symlink_to(parent / "secret.txt")
    (web / "out").symlink_to(parent, target_is_directory=True)
    return web
