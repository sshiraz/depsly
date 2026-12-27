"""PyInstaller entry point for the standalone depsly binary."""

from cli import cli

if __name__ == "__main__":
    cli(prog_name="depsly")
