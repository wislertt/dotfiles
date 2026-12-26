import typer
from bake import command
from bakelib import FnoxSpace

from src.python.core import bws


class BwsMixin(FnoxSpace):
    @command(
        help="List Bitwarden Secrets Manager secrets: name, project and last change, never a value or note"
    )
    def list_bws(self) -> None:
        token = self.get_seed_secrets().get("FNOX_BWS_ACCESS_TOKEN")
        if not token:
            raise SystemExit("No Bitwarden access token: run `bake -g setup-fnox`")
        try:
            rows = bws.list_names(token)
        except bws.BwsError as error:
            raise SystemExit(str(error)) from None
        typer.echo(bws.table(rows))
