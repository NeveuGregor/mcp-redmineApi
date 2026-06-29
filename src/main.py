import sys
from .server import RedmineMCPServer


def main():
    try:
        server = RedmineMCPServer()
        server.run()
    except KeyboardInterrupt:
        print("\nArrêt du serveur MCP Redmine", file=sys.stderr)
    except Exception as e:
        print(f"Erreur: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
