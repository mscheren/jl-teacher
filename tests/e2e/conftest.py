"""Browser tests: the app runs in a background thread with the fake clients; Playwright drives Chromium.

Every test module sets `pytestmark = pytest.mark.e2e`. Run: uv run pytest -m e2e
(setup once: uv run playwright install chromium).
"""

import base64
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Page
from werkzeug.serving import make_server

from jl_teacher import create_app
from jl_teacher.config import Settings
from tests.conftest import FIXTURES
from tests.fakes import FakeDictionary, FakeLLMClient, FakeSynthesizer

KANJI_IMAGE = FIXTURES / "kanji.png"
RENDERED = ".kanji-box, .no-kanji"

# Builds image files in the page and fires a paste or drop event with them (no OS clipboard or real drag needed)
DISPATCH_FILES = """([selector, kind, data]) => {
  const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
  const transfer = new DataTransfer();
  transfer.items.add(new File([bytes], "kanji.png", { type: "image/png" }));
  const target = document.querySelector(selector);
  const event = kind === "paste"
    ? new ClipboardEvent("paste", { clipboardData: transfer, bubbles: true, cancelable: true })
    : new DragEvent("drop", { dataTransfer: transfer, bubbles: true, cancelable: true });
  target.dispatchEvent(event);
}"""


@pytest.fixture
def app_url(
    settings: Settings, llm: FakeLLMClient, dictionary: FakeDictionary, synthesizer: FakeSynthesizer
) -> Iterator[str]:
    """URL of the app, served on a free port for the duration of one test (fresh database per test)."""
    app = create_app(settings, llm, dictionary, synthesizer)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join()


@pytest.fixture
def kanji_url(app_url: str) -> str:
    """Address of the Kanji Renderer in the app."""
    return f"{app_url}/#/kanji"


@pytest.fixture
def upload(page: Page) -> Callable[[Path], None]:
    """Upload an image as the render through the file picker of the Kanji start page and wait for the result."""

    def run(image: Path = KANJI_IMAGE) -> None:
        with page.expect_file_chooser() as chooser:
            page.click("#kanji-dropzone")
        chooser.value.set_files(image)
        page.wait_for_selector(RENDERED)

    return run


@pytest.fixture
def dispatch_files(page: Page) -> Callable[[str, str], None]:
    """Fire a "paste" or "drop" event with the sample Kanji image on the element matching the selector."""
    data = base64.b64encode(KANJI_IMAGE.read_bytes()).decode("ascii")

    def run(selector: str, kind: str) -> None:
        page.evaluate(DISPATCH_FILES, [selector, kind, data])

    return run
