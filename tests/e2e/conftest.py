"""Browser tests: the app runs in a background thread with the fake clients; Playwright drives Chromium.

Every test module sets `pytestmark = pytest.mark.e2e`. Run: uv run pytest -m e2e
(setup once: uv run playwright install chromium).
"""

import base64
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from flask import Flask
from playwright.sync_api import Page, expect
from werkzeug.serving import make_server

from jl_teacher.llm.errors import LLMError
from tests.conftest import FIXTURES
from tests.fakes import UNAVAILABLE_TEXT, FakeLLMClient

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


def answer_question(page: Page, is_confirmed: bool = True) -> str:
    """Answer the open question (confirm.js) and return its text."""
    expect(page.locator("#confirm")).to_be_visible()
    text = page.locator("#confirm-question").inner_text()
    page.click("#confirm-accept" if is_confirmed else "#confirm-cancel")
    return text


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict) -> dict:
    """Chromium with a fake microphone that beeps and is always allowed (headless Chromium cannot ask)."""
    fake_microphone = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]
    return {**browser_type_launch_args, "args": [*browser_type_launch_args.get("args", []), *fake_microphone]}


@pytest.fixture
def always_played(page: Page) -> None:
    """Every answer of the conversation partner is played. To be requested before the page is opened."""
    page.add_init_script("localStorage['jl-teacher-playback'] ??= 'always';")


@pytest.fixture
def app_url(app: Flask) -> Iterator[str]:
    """URL of the app, served on a free port for the duration of one test (fresh database per test)."""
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
        expect(page.locator(selector)).to_be_visible()  # the function is open
        page.evaluate(DISPATCH_FILES, [selector, kind, data])

    return run


@pytest.fixture
def hold(llm: FakeLLMClient, monkeypatch) -> Iterator[Callable[[], threading.Event]]:
    """`release = hold()` holds back the next answer of the model until `release.set()`, a chat answer after one word.

    Each call holds back one more answer. `llm.fail` is checked after the release.
    """
    releases: list[threading.Event] = []
    held: list[threading.Event] = []  # for the next answers
    parse, stream = llm.parse, llm.stream

    def held_parse(*args, **kwargs):
        if held:
            assert held.pop(0).wait(10)
        return parse(*args, **kwargs)

    def held_stream(*args, **kwargs):
        release = held.pop(0) if held else None
        for index, piece in enumerate(stream(*args, **kwargs)):
            if release and index == 1:
                assert release.wait(10)
                if "stream" in llm.fail:
                    raise LLMError(UNAVAILABLE_TEXT)
            yield piece

    def run() -> threading.Event:
        releases.append(threading.Event())
        held.append(releases[-1])
        return releases[-1]

    monkeypatch.setattr(llm, "parse", held_parse)
    monkeypatch.setattr(llm, "stream", held_stream)
    yield run
    for release in releases:
        release.set()
