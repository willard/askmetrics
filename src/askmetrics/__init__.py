"""Analytics agent that answers data questions through safe, tested tools."""

from importlib.metadata import version

__version__ = version("askmetrics")


def main() -> None:
    print(f"askmetrics {__version__}")
