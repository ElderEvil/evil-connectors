from app.modules.mcp.client import Config
from app.modules.mcp.server import create_server


def main() -> None:
    try:
        config = Config.from_env()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    create_server(config).run(transport="stdio")


if __name__ == "__main__":
    main()
