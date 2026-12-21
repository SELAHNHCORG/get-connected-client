import pytest
import inspect
import os
import sys
from importlib.metadata import distributions
from packaging.version import parse as parse_version


BASE = "https://api.test/api"

#: Public methods on resource classes that are not API operations: ``url``
#: builds paths, ``to_request`` translates a model, the others compose
#: existing endpoints (see ``resources/base.py`` and ``resources/hours.py``).
#: The ``*_covers_every_spec_operation`` tests exclude them so their
#: operation counts stay honest.
NOT_ENDPOINTS = frozenset(
    {"url", "to_request", "prepare_patch", "patch", "plan_copy", "copy"}
)


def pytest_addoption(parser):
    parser.addoption(
        "--log-env",
        action="store_true",
        default=False,
        help="Log python environment information (pip freeze)",
    )


def pytest_sessionstart(session: pytest.Session) -> None:

    if os.getenv("GITHUB_ACTIONS") == "true" or session.config.getoption("--log-env"):

        def freeze():
            lines = []
            for dist in distributions():
                name = dist.metadata["Name"]
                version = dist.version

                direct_url = dist.read_text("direct_url.json")
                if direct_url:
                    # Editable or VCS install
                    import json

                    data = json.loads(direct_url)
                    if "url" in data:
                        lines.append(f"{name} @ {data['url']}")
                        continue

                lines.append(f"{name}=={version}")

            return sorted(lines)

        def write_reqs(number: int) -> bool:
            try:
                with open(
                    f"requirements-test-{number}.txt", "x", encoding="utf-8"
                ) as f:
                    f.write("\n".join(freeze()) + "\n")
                return True
            except FileExistsError:
                return False

        run = 0
        while not write_reqs(run):
            run += 1


def first_breakable_line(obj) -> tuple[str, int]:
    """
    Return the absolute line number of the first executable statement
    in a function or bound method.
    """
    import ast
    import textwrap

    func = obj.__func__ if inspect.ismethod(obj) else obj

    source = inspect.getsource(func)
    source = textwrap.dedent(source)
    filename = inspect.getsourcefile(func)
    assert filename
    _, start_lineno = inspect.getsourcelines(func)

    tree = ast.parse(source)

    for node in tree.body[0].body:
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            continue

        return filename, start_lineno + node.lineno - 1

    # fallback: just return the line after the def
    return filename, start_lineno + 1


def pytest_runtest_call(item):
    # --trace cli option does not work for unittest style tests so we implement it here
    test = getattr(item, "obj", None)
    if item.config.option.trace and inspect.ismethod(test):
        from IPython.terminal.debugger import TerminalPdb

        try:
            file = inspect.getsourcefile(test)
            assert file
            dbg = TerminalPdb()
            dbg.set_break(*first_breakable_line(test))
            dbg.cmdqueue.append("continue")
            dbg.set_trace()
        except (OSError, AssertionError):
            pass


def pytest_configure(config: pytest.Config) -> None:
    if os.getenv("GITHUB_ACTIONS") == "true":
        # verify that the environment is set up correctly - this is used in CI to make
        # sure we're testing against the dependencies we think we are
        expected_python = os.getenv("TEST_PYTHON_VERSION")

        if expected_python:
            expected_python = parse_version(expected_python)
            if sys.version_info[:2] != (expected_python.major, expected_python.minor):
                raise pytest.UsageError(
                    f"Python Version Mismatch: {sys.version_info[:2]} != "
                    f"{expected_python}"
                )


@pytest.fixture
def client():
    from get_connected_client.client import GalaxyClient

    with GalaxyClient(api_key="test-key", base_url=BASE) as c:
        yield c


@pytest.fixture
def api(client):
    # Depends on `client` purely for ordering: the client (and its httpx
    # transport) must be constructed before respx starts intercepting.
    import respx

    with respx.mock(base_url=BASE) as router:
        yield router


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    monkeypatch.delenv("GALAXY_READ_ONLY", raising=False)
    monkeypatch.delenv("GALAXY_API_URL", raising=False)
    # No session token by default: the mocked suite authenticates with the
    # site key, and a real GALAXY_API_TOKEN in the developer's environment
    # must never leak into a test's Authorization header.
    monkeypatch.delenv("GALAXY_API_TOKEN", raising=False)
    # A developer who exports GALAXY_FORMAT=json for daily use must not
    # flip every table-rendering assertion in the suite.
    monkeypatch.delenv("GALAXY_FORMAT", raising=False)
    monkeypatch.setenv("GALAXY_API_KEY", "test-key")
    # typer/rich force ANSI escapes into --help output when GITHUB_ACTIONS or
    # FORCE_COLOR are set, breaking plain-text assertions in CI.
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
