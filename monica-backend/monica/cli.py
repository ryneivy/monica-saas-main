"""Monica CLI — web server, debug, reset, and invite commands."""

from __future__ import annotations

import asyncio
import sys

import typer
from loguru import logger
from rich.console import Console

app = typer.Typer(help="Monica — character chat system")
console = Console()


def _setup_logging(verbose: bool = False, data_dir=None) -> None:
    from pathlib import Path
    from .log import setup_logging

    if data_dir is None:
        data_dir = Path.home() / ".monica"
    setup_logging(data_dir, verbose)


@app.command()
def serve(
    config_path: str = typer.Option(None, "--config", "-c", help="Config file path"),
    host: str = typer.Option(None, "--host", help="Override host"),
    port: int = typer.Option(None, "--port", "-p", help="Override port"),
    model: str = typer.Option(None, "--model", "-m", help="Override model"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show detailed logs"),
) -> None:
    """Start Monica web frontend."""
    from .config import MonicaConfig

    config = MonicaConfig.load(config_path)
    _setup_logging(verbose, data_dir=config.resolve_data_dir())
    if model:
        config.model = model
    if host:
        config.web.host = host
    if port:
        config.web.port = port

    if not config.api_key:
        print("Error: api_key is required in config.json")
        print('Example: {"model": "anthropic/claude-sonnet-4-20250514", "api_key": "sk-xxx"}')
        raise typer.Exit(1)

    from .llm.provider import set_max_concurrent_llm_calls
    set_max_concurrent_llm_calls(config.max_concurrent_llm)

    from .web.app import create_app

    app_instance = create_app(config)

    import uvicorn

    print(f"\n  Monica — http://{config.web.host}:{config.web.port}")
    print(f"  Model: {config.model}\n")

    uvicorn.run(app_instance, host=config.web.host, port=config.web.port)


@app.command()
def invite(
    config_path: str = typer.Option("config.json", "--config", "-c"),
    count: int = typer.Option(10, "--count", "-n"),
):
    """Generate invite codes."""
    from .config import MonicaConfig
    from .db.master import MasterRepository, init_master_db

    config = MonicaConfig.load(config_path)
    master_path = config.resolve_master_db_path()

    async def _gen():
        await init_master_db(str(master_path))
        master = MasterRepository(str(master_path))
        codes = await master.generate_invite_codes(count, "admin")
        console.print(f"\n[bold green]Generated {count} invite codes:[/bold green]\n")
        for c in codes:
            console.print(f"  {c}")
        console.print()

    asyncio.run(_gen())


@app.command()
def debug(
    config_path: str = typer.Option(None, "--config", "-c", help="Config file path"),
    user_id: str = typer.Option("", "--user", "-u", help="User ID to debug"),
) -> None:
    """Show current Monica state."""
    asyncio.run(_debug_async(config_path, user_id))


async def _debug_async(config_path: str | None, user_id: str = "") -> None:
    from .config import MonicaConfig
    from .db.repository import Repository

    config = MonicaConfig.load(config_path)

    if user_id:
        db_path = config.resolve_user_db_path(user_id)
        repo = Repository(db_path=db_path)
    else:
        from .db.connection import init_db, set_db_path

        set_db_path(config.resolve_db_path())
        await init_db()
        repo = Repository()

    mood = await repo.get_mood()
    rel = await repo.get_relationship()
    events = await repo.get_active_events()
    memories = await repo.get_recent_memories(limit=10)

    print(f"\n  Mood: {mood.describe()}")
    print(f"\n  Relationship: {rel.describe()}")
    print(f"\n  Active Events ({len(events)}):")
    for e in events:
        print(f"    [{e.event_type.value}] {e.summary}")
    print(f"\n  Recent Memories ({len(memories)}):")
    for m in memories:
        print(f"    [{m.category.value}] {m.content}")
    print()


@app.command()
def reset(
    config_path: str = typer.Option(None, "--config", "-c", help="Config file path"),
    confirm: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation"),
    user_id: str = typer.Option("", "--user", "-u", help="User ID to reset"),
    reset_all: bool = typer.Option(False, "--all", help="Reset all databases"),
) -> None:
    """Reset Monica state."""
    if not user_id and not reset_all:
        console.print("[bold red]请指定 --user <id> 或 --all[/bold red]")
        raise typer.Exit(1)

    if not confirm:
        if reset_all:
            response = input("Reset ALL databases (master + all users)? (y/N) ")
        else:
            response = input(f"Reset state for user '{user_id}'? (y/N) ")
        if response.lower() != "y":
            print("Cancelled.")
            return

    asyncio.run(_reset_async(config_path, user_id, reset_all))


async def _reset_async(
    config_path: str | None, user_id: str = "", reset_all: bool = False
) -> None:
    from pathlib import Path

    from .config import MonicaConfig

    config = MonicaConfig.load(config_path)

    if reset_all:
        # Delete master.db and all user .db files
        master_path = config.resolve_master_db_path()
        if master_path.exists():
            master_path.unlink()
            console.print(f"  Deleted {master_path}")

        users_dir = config.resolve_data_dir() / "users"
        if users_dir.exists():
            for db_file in users_dir.glob("*.db"):
                db_file.unlink()
                console.print(f"  Deleted {db_file}")

        console.print("[bold green]All databases have been reset.[/bold green]")
    elif user_id:
        # Reset only that user's database file
        user_db = config.resolve_user_db_path(user_id)
        if user_db.exists():
            user_db.unlink()
            console.print(f"  Deleted {user_db}")

        # Recreate with schema
        from .db.connection import init_db_at

        await init_db_at(user_db)
        console.print(f"[bold green]User '{user_id}' database has been reset.[/bold green]")


if __name__ == "__main__":
    app()
