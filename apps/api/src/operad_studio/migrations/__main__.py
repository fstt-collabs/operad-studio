"""Apply database migrations with ``python -m operad_studio.migrations``.

This is an internal hook used by the installers and dev tooling, not an
``operad`` command. End users never need to run it: setup and start apply
migrations automatically.
"""

from operad_studio.migrations.runner import MigrationError, migrate

if __name__ == "__main__":
    try:
        migrate()
    except MigrationError as exc:
        raise SystemExit(f"operad: {exc}") from None
