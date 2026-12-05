"""Run the built browser test app against an isolated SQLite database."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn


def main() -> None:
    with TemporaryDirectory(prefix="operad-browser-", ignore_cleanup_errors=True) as directory:
        app_home = Path(directory) / "home"
        os.environ["OPERAD_STUDIO_HOME"] = str(app_home)
        os.environ["DATABASE_URL"] = "sqlite:///" + (app_home / "data" / "app.db").as_posix()
        os.environ["OPERAD_STUDIO_STATIC_DIR"] = str(Path(__file__).resolve().parents[2] / "dist")
        os.environ["APP_ENV"] = "test"

        from operad_studio.migrations.runner import migrate

        migrate()
        uvicorn.run(
            "operad_studio.api.main:app",
            host="127.0.0.1",
            port=int(os.environ["OPERAD_BROWSER_TEST_PORT"]),
        )


if __name__ == "__main__":
    main()
