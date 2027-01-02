"""Settings page (settings-page.js, form.js)"""

import re
import threading
from collections.abc import Callable
from dataclasses import replace

import pytest
from playwright.sync_api import Dialog, Page, expect

from jl_teacher import create_app
from jl_teacher.catalogue import Text
from jl_teacher.config import DEFAULT_MODEL
from jl_teacher.llm.errors import InvalidKeyError, LLMError
from jl_teacher.llm.schemas.connection_test import TestAnswer
from jl_teacher.llm.transport import NO_API_KEY
from jl_teacher.services.connection_test import IMAGE_TEXT
from jl_teacher.settings_store import LearnerSettings, ReminderSettings
from jl_teacher.web.common import RUNTIME_KEY
from tests.e2e.conftest import answer_question
from tests.fakes import FakeAlerts

pytestmark = pytest.mark.e2e

FORM = "#settings-area form"


@pytest.fixture
def used(app) -> Callable:
    return lambda: app.extensions[RUNTIME_KEY].current().settings


@pytest.fixture
def opened(page: Page, app_url) -> Page:
    page.goto(app_url)
    page.get_by_role("link", name="Settings").click()
    page.wait_for_selector(FORM)
    return page


@pytest.fixture
def without_key(monkeypatch) -> None:
    """The app has no API key. To be requested before `app_url`."""

    def create(settings, *clients):
        return create_app(replace(settings, llm_api_key="", speech_api_key=""), *clients)

    monkeypatch.setattr("tests.conftest.create_app", create)


def _status(page: Page, text: str) -> None:
    expect(page.locator("#settings-status")).to_have_text(text)


def test_page_has_an_address_and_a_title(opened: Page):
    assert opened.url.endswith("#/settings")
    expect(opened).to_have_title("Settings - JL Teacher")
    expect(opened.locator("#start-page")).to_be_hidden()
    expect(opened.get_by_role("link", name="Settings")).to_have_attribute("aria-current", "page")
    opened.locator(".feature-item", has_text="Kanji Renderer").click()
    expect(opened.locator(FORM)).to_be_hidden()
    expect(opened.locator("[data-start=kanji]")).to_be_visible()
    opened.go_back()
    expect(opened.locator(FORM)).to_be_visible()


def test_save_and_reset(opened: Page, used):
    expect(opened.get_by_label("API key", exact=True)).to_have_attribute("type", "password")
    expect(opened.locator(FORM)).to_contain_text("Set in .env.")
    model = opened.get_by_label("Model", exact=True).first
    expect(model).to_have_attribute("placeholder", f"{DEFAULT_MODEL} (default)")
    opened.get_by_label("API key", exact=True).fill("new-key")
    model.fill("all")
    opened.get_by_text("Advanced", exact=True).click()
    chat = opened.get_by_role("group", name="Dictionary and questions in the chat")
    chat.get_by_label("Model").fill("other")
    chat.get_by_label("Reasoning effort").select_option("Off (for models that reject it)")
    opened.get_by_role("button", name="Save").click()
    _status(opened, "Saved.")
    assert (used().llm_api_key, used().models["correction"].model) == ("new-key", "all")
    assert used().models["chat"] == ("other", None)

    opened.reload()
    expect(chat.get_by_label("Model")).to_have_value("other")
    expect(chat.get_by_label("Reasoning effort")).to_have_value("")
    expect(opened.get_by_label("API key", exact=True)).to_have_value("")
    expect(opened.locator(FORM)).to_contain_text("Stored.")

    opened.get_by_role("button", name="Reset").click()
    answer_question(opened)
    _status(opened, "The stored settings were removed.")
    assert (used().llm_api_key, used().models["chat"].model) == ("test-key", DEFAULT_MODEL)


def test_error_is_shown_at_the_field(opened: Page, used):
    opened.get_by_label("API key", exact=True).fill("a b")
    opened.get_by_text("Advanced", exact=True).click()
    opened.get_by_role("group", name="Text correction").get_by_label("Model").fill("m")
    opened.get_by_label("API key", exact=True).press("Enter")
    _status(opened, "The settings are not valid. Nothing was saved.")
    key = opened.get_by_label("API key", exact=True)
    expect(key).to_have_accessible_description(
        "Set in .env. Enter a key to use another one. This is not an API key. Please copy it again."
    )
    expect(key).to_be_focused()
    assert used().models["correction"].model == DEFAULT_MODEL
    key.fill("ab")
    key.press("Enter")
    _status(opened, "Saved.")


def test_error_in_a_closed_section_opens_it(opened: Page):
    model = opened.get_by_role("group", name="Text correction").get_by_label("Model")
    opened.get_by_text("Advanced", exact=True).click()
    model.fill("m" * 201)
    opened.get_by_text("Advanced", exact=True).click()
    opened.get_by_role("button", name="Save").click()
    expect(model).to_be_focused()


def test_providers_keep_their_values(opened: Page, used):
    opened.get_by_label("API key", exact=True).fill("gemini-key")
    opened.get_by_role("button", name="Save").click()
    _status(opened, "Saved.")

    opened.get_by_label("Provider").select_option("Azure / Microsoft Foundry")
    address = opened.get_by_label("Address", exact=True)
    expect(address).to_have_value("https://{resource}.openai.azure.com/openai/v1/")
    opened.get_by_label("API key", exact=True).fill("azure-key")
    opened.get_by_role("button", name="Save").click()
    expect(address).to_be_focused()
    expect(address).to_have_accessible_description("Please replace the part in braces.")
    opened.get_by_label("Name of the Azure resource").fill("example")
    expect(address).to_have_value("https://example.openai.azure.com/openai/v1/")
    opened.get_by_role("button", name="Save").click()
    expect(opened.get_by_label("Model", exact=True).first).to_be_focused()
    opened.get_by_label("Model", exact=True).first.fill("deployment")
    opened.get_by_role("button", name="Save").click()
    _status(opened, "Saved.")
    assert (used().llm_provider, used().llm_api_key) == ("azure", "azure-key")
    assert used().models["chat"].model == "deployment"

    opened.reload()
    expect(opened.get_by_label("Name of the Azure resource")).to_have_value("example")
    opened.get_by_label("Provider").select_option("Google Gemini")
    expect(opened.locator(FORM)).to_contain_text("Stored.")
    opened.get_by_role("button", name="Save").click()
    _status(opened, "Saved.")
    assert (used().llm_provider, used().llm_api_key) == ("gemini", "gemini-key")


def test_address_can_be_corrected(opened: Page, used):
    opened.get_by_label("Provider").select_option("Other (OpenAI-compatible)")
    expect(opened.locator(FORM)).to_contain_text("It is optional.")
    opened.get_by_label("Address", exact=True).fill("http://localhost:11434/v1/chat/completions")
    opened.get_by_label("Model", exact=True).first.fill("m")
    opened.get_by_role("button", name="Save").click()
    _status(opened, "Saved. The address was changed to http://localhost:11434/v1/")
    expect(opened.get_by_label("Address", exact=True)).to_have_value("http://localhost:11434/v1/")
    assert used().llm_base_url == "http://localhost:11434/v1/"


def test_available_models_are_suggested(opened: Page, monkeypatch):
    results = [LLMError(Text("model.invalid_key", provider="Example")), ["model-a", "model-b"]]

    def list_models(_endpoint):
        result = results.pop(0)
        if isinstance(result, LLMError):
            raise result
        return result

    monkeypatch.setattr("jl_teacher.web.settings.list_models", list_models)
    button = opened.get_by_role("button", name="Load available models")
    button.click()
    expect(opened.locator(".settings-models")).to_contain_text("The Example API key is not valid.")
    button.click()
    expect(opened.locator(".settings-models")).to_contain_text("2 models.")
    expect(opened.locator("#model-list option")).to_have_count(2)
    expect(opened.get_by_label("Model", exact=True).first).to_have_attribute("list", "model-list")
    opened.get_by_label("Provider").select_option("Claude API")
    expect(button).to_be_hidden()


def _section(page: Page):
    return page.get_by_role("group", name="Learning focus", exact=True).last


def test_reminders_on_the_desktop(opened: Page, used):
    section = _section(opened)
    toggle = section.get_by_label("Create a summary automatically")
    expect(section.get_by_label("Time of the summary")).to_be_hidden()
    toggle.click()
    assert "Every run costs one request." in answer_question(opened, is_confirmed=False)
    expect(toggle).not_to_be_checked()
    toggle.click()
    answer_question(opened)
    expect(section).to_contain_text("The summary is created when the app is started after this time.")
    section.get_by_label("Time of the summary").fill("05:30")
    section.get_by_label("Sun").uncheck()
    expect(section.get_by_label("Alert", exact=True)).to_have_count(0)
    section.get_by_text("Details of the summary").click()
    expect(section.get_by_label("Punctual alerts")).to_have_count(0)
    section.get_by_label("Period in days").fill("14")
    section.get_by_label("Kanji Renderer").uncheck()
    _save(opened)
    assert used().reminders.is_on
    assert (used().reminders.summary_time, used().reminders.weekdays) == ("05:30", (0, 1, 2, 3, 4, 5))
    assert used().reminders.alert_times == ReminderSettings().alert_times
    assert (used().focus.days, used().focus.kinds) == (14, ("correction", "conversation", "dictionary"))
    opened.reload()
    expect(toggle).to_be_checked()
    expect(section.get_by_label("Time of the summary")).to_have_value("05:30")
    opened.get_by_role("link", name="Learning Focus").click()
    expect(opened.locator("#focus-hint")).to_contain_text("from the last 14 days")


def test_errors_of_the_reminders(opened: Page):
    section = _section(opened)
    section.get_by_label("Create a summary automatically").click()
    answer_question(opened)
    section.get_by_label("Time of the summary").fill("")
    section.get_by_text("Details of the summary").click()
    for name in ("Kanji Renderer", "Text Correction", "Conversation Partner", "Dictionary"):
        section.get_by_label(name).uncheck()
    section.get_by_label("Number of points").fill("11")
    section.get_by_text("Details of the summary").click()
    opened.get_by_role("button", name="Save").click()
    time = section.get_by_label("Time of the summary")
    expect(time).to_be_focused()
    expect(time).to_have_accessible_description(
        "The summary is created when the app is started after this time. Please enter a time."
    )
    section.get_by_text("Details of the summary").click()
    expect(section.get_by_role("group", name="Functions")).to_contain_text("Please select at least one.")
    expect(section.get_by_label("Number of points")).to_have_attribute("aria-invalid", "true")


@pytest.fixture
def platform(monkeypatch) -> FakeAlerts:
    """The app has the alerts of Android. To be requested before `app_url`."""
    alerts = FakeAlerts()
    monkeypatch.setattr(
        "tests.conftest.create_app",
        lambda *clients: create_app(*clients, alerts=alerts),  # type: ignore[misc]
    )
    return alerts


def test_problems_with_alerts(platform, opened: Page):
    section = _section(opened)
    section.get_by_label("Create a summary automatically").click()
    answer_question(opened)
    expect(section.locator(".alert-problems")).to_have_count(0)
    _save(opened)
    allow = section.get_by_role("button", name="Allow notifications")
    expect(allow).to_be_visible()
    assert platform.questions == 1
    expect(section.get_by_role("button", name="Allow punctual alerts")).to_have_count(0)
    allow.click()
    platform.found = ["battery"]
    opened.evaluate("window.jlTeacher.updateAlertProblems()")
    expect(allow).to_have_count(0)
    section.get_by_role("button", name="Open app settings").click()
    platform.found = []
    opened.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(section.locator(".alert-problems")).to_be_empty()
    assert platform.opened == ["notifications", "battery"]


def test_alerts_on_android(platform, opened: Page, used):
    section = _section(opened)
    section.get_by_label("Create a summary automatically").click()
    answer_question(opened)
    expect(section.get_by_label("Alert", exact=True)).to_have_value(ReminderSettings().alert_times[0])
    section.get_by_role("button", name="Add alert").click()
    expect(section.get_by_label("Alert 2", exact=True)).to_be_focused()
    section.get_by_label("Alert 2", exact=True).fill("19:00")
    section.get_by_role("button", name="Add alert").click()
    section.get_by_label("Alert 3", exact=True).fill("21:00")
    section.get_by_role("button", name="Remove alert 1").click()
    section.get_by_text("Details of the summary").click()
    section.get_by_label("Punctual alerts").check()
    section.get_by_label("Show the text on the lock screen").check()
    _save(opened)
    assert used().reminders.alert_times == ("19:00", "21:00")
    assert (used().reminders.is_exact, used().reminders.show_text) == (True, True)


def _save(page: Page) -> None:
    page.get_by_role("button", name="Save").click()
    _status(page, "Saved.")


def test_voice_input_can_be_switched_off(opened: Page):
    service = opened.get_by_label("Service")
    expect(service.locator("option").first).to_have_text("Automatic: Gemini Transcribe")
    service.select_option("Off")
    expect(opened.get_by_label("Model for voice input")).to_have_count(0)
    _save(opened)
    opened.locator(".feature-item", has_text="Text Correction").click()
    expect(opened.locator("#correction-start textarea")).to_be_visible()
    expect(opened.get_by_role("button", name="Speak")).to_have_count(0)
    opened.locator(".feature-item", has_text="Conversation Partner").click()
    expect(opened.locator("#conversation-text")).to_be_focused()
    expect(opened.locator("#conversation-form .voice-button")).to_be_hidden()
    expect(opened.locator("#use-voice")).to_be_hidden()

    opened.reload()
    expect(opened.locator("#conversation-text")).to_be_focused()
    opened.get_by_role("link", name="Settings").click()
    expect(service).to_have_value("off")
    service.select_option("Automatic: Gemini Transcribe")
    _save(opened)
    opened.locator(".feature-item", has_text="Conversation Partner").click()
    expect(opened.locator("#conversation-form .voice-button")).to_be_visible()


PLACES_WITH_A_MICROPHONE = ("#/", "#/correction", "#/dictionary", "#/conversation", "#/focus")


def _switch_voice_input(page: Page, choice: str) -> None:
    page.get_by_role("link", name="Settings").click()
    page.get_by_label("Service").select_option(choice)
    _save(page)


@pytest.mark.parametrize("is_reloaded", [False, True])
def test_no_microphone_on_any_page_without_voice_input(opened: Page, is_reloaded):
    opened.locator(".sidebar .brand").click()  # every place is drawn once with a microphone
    cards = opened.locator("#feature-cards")
    described = cards.inner_text()
    expect(opened.locator("#start-capture").get_by_role("button", name="Speak")).to_be_visible()
    _switch_voice_input(opened, "Off")
    for address in PLACES_WITH_A_MICROPHONE:
        opened.evaluate("(address) => { location.hash = address; }", address)
        if is_reloaded:
            opened.reload()
        expect(opened.locator("main textarea:visible").first).to_be_visible()
        expect(opened.get_by_role("button", name="Speak")).to_have_count(0)
        expect(opened.locator(".with-voice:visible, .voice-bar:visible")).to_have_count(0)
        if address in ("#/correction", "#/conversation"):
            expect(opened.locator(".without-voice:visible")).to_have_count(1)
    opened.locator(".sidebar .brand").click()
    expect(cards).to_be_visible()
    assert cards.inner_text() != described
    _switch_voice_input(opened, "Automatic: Gemini Transcribe")
    for address in PLACES_WITH_A_MICROPHONE:
        opened.evaluate("(address) => { location.hash = address; }", address)
        expect(opened.get_by_role("button", name="Speak").first).to_be_visible()


def test_playback_without_voice_input(opened: Page):
    _switch_voice_input(opened, "Off")
    opened.locator(".feature-item", has_text="Conversation Partner").click()
    playback = opened.locator("[data-start=conversation]").get_by_label("Play answers")
    expect(playback).to_have_value("button")
    _switch_voice_input(opened, "Automatic: Gemini Transcribe")
    opened.locator(".feature-item", has_text="Conversation Partner").click()
    expect(playback).to_have_value("spoken")


def test_voice_input_with_another_service(opened: Page, used):
    key = opened.get_by_label("API key for voice input")
    expect(key).to_be_hidden()
    expect(opened.locator(FORM)).to_contain_text("Uses the API key of the language model.")
    opened.get_by_label("Service").select_option("OpenAI-compatible")
    expect(opened.locator(FORM)).to_contain_text("may correct mistakes of the speaker silently")
    key.fill("speech-key")
    address = opened.get_by_label("Address for voice input")
    address.fill("http://example.com")
    opened.get_by_role("button", name="Save").click()
    expect(address).to_be_focused()
    address.fill("https://speech.example.com/v1")
    opened.get_by_label("Model for voice input").fill("whisper")
    _save(opened)
    assert (used().speech_api_key, used().llm_api_key) == ("speech-key", "test-key")
    assert (used().speech_base_url, used().model_transcription) == ("https://speech.example.com/v1/", "whisper")
    opened.get_by_label("Provider").select_option("Claude API")
    expect(opened.get_by_label("Service")).to_have_value("openai")
    expect(opened.get_by_label("Service").locator("option").first).to_have_text("Automatic: Off")


@pytest.fixture
def tested(monkeypatch, llm, transcriber):
    """The connection test uses the fake clients."""
    llm.responses[TestAnswer] = lambda: TestAnswer(answer="OK")
    monkeypatch.setattr("jl_teacher.web.settings.OpenAICompatibleClient", lambda _endpoint, memory: llm)
    monkeypatch.setattr("jl_teacher.web.settings.create_transcriber", lambda _settings: transcriber)
    return llm


def test_connection_test(tested, opened: Page, used):
    opened.get_by_label("API key", exact=True).fill("other-key")
    opened.get_by_role("button", name="Test connection").click()
    area = opened.locator(".settings-test")
    expect(area).to_contain_text("The test found problems.")
    expect(area.locator("li")).to_have_text(
        [
            "OK Dictionary and questions in the chat",
            "OK Text correction",
            "OK Conversation partner",
            "OK Learning focus",
            "Warning Recognition of images: The model did not read the Kanji in the test image.",
            "OK Voice input",
        ]
    )
    expect(opened.get_by_label("API key", exact=True)).to_have_value("other-key")
    assert used().llm_api_key == "test-key"
    tested.responses[TestAnswer] = lambda: TestAnswer(answer=IMAGE_TEXT)
    opened.get_by_role("button", name="Test connection").click()
    expect(area).to_contain_text("The connection works.")


def test_cancel_connection_test(tested, opened: Page):
    released = threading.Event()
    tested.responses[TestAnswer] = lambda: (released.wait(10), TestAnswer(answer="OK"))[1]
    opened.get_by_role("button", name="Test connection").click()
    opened.locator(".settings-test").get_by_role("button", name="Cancel").click()
    expect(opened.locator(".settings-test")).to_contain_text("The test was cancelled.")
    released.set()
    expect(opened.get_by_role("button", name="Test connection")).to_be_visible()


def _leave(page: Page, way: str) -> None:
    if way == "link":
        page.locator(".feature-item", has_text="Kanji Renderer").click()
    elif way == "phone":
        assert page.evaluate("window.jlTeacher.back()")
    else:
        page.go_back()


@pytest.mark.parametrize("way", ["link", "phone", "browser"])
def test_unsaved_values_are_not_lost_without_a_question(opened: Page, way):
    key = opened.get_by_label("API key", exact=True)
    key.fill("new-key")
    _leave(opened, way)
    expect(opened.get_by_role("button", name="Continue editing")).to_be_visible()
    answer_question(opened, is_confirmed=False)
    expect(key).to_have_value("new-key")
    expect(opened).to_have_url(re.compile("#/settings$"))
    opened.go_back()
    answer_question(opened)
    expect(opened.locator("#start-page")).to_be_visible()


def test_profile_of_the_learner(opened: Page, used):
    section = opened.get_by_role("group", name="About you", exact=True)
    section.get_by_label("Your name").fill("Ana")
    section.get_by_label("Your profession or studies").fill("nurse")
    section.get_by_label("Your learning goal").fill("JLPT N4")
    _save(opened)
    assert used().learner == LearnerSettings(name="Ana", profession="nurse", goal="JLPT N4")
    opened.reload()
    expect(section.get_by_label("Your name")).to_have_value("Ana")
    section.get_by_label("Your name").fill("")
    _save(opened)
    assert used().learner == LearnerSettings(profession="nurse", goal="JLPT N4")


def test_changed_goal_is_not_lost_without_a_question(opened: Page):
    opened.get_by_label("Your learning goal").fill("JLPT")
    _leave(opened, "link")
    answer_question(opened)
    expect(opened.locator("[data-start=kanji]")).to_be_visible()


def test_second_address_during_the_question_keeps_the_values(opened: Page):
    key = opened.get_by_label("API key", exact=True)
    key.fill("new-key")
    _leave(opened, "link")
    expect(opened.locator("#confirm")).to_be_visible()
    opened.evaluate("location.hash = '#/focus'")
    expect(opened.locator("#confirm")).to_be_hidden()
    expect(key).to_be_visible()
    expect(key).to_have_value("new-key")
    expect(opened).to_have_url(re.compile("#/settings$"))


def test_no_question_without_unsaved_values(opened: Page):
    provider = opened.get_by_label("Provider")
    provider.select_option("OpenAI")
    provider.select_option("Google Gemini")
    _leave(opened, "link")
    expect(opened.locator("[data-start=kanji]")).to_be_visible()
    opened.get_by_role("link", name="Settings").click()
    opened.get_by_label("API key", exact=True).fill("new-key")
    _save(opened)
    _leave(opened, "link")
    expect(opened.locator("[data-start=kanji]")).to_be_visible()


def test_closed_tab_asks_for_unsaved_values(opened: Page):
    questions: list[str] = []

    def leave(dialog: Dialog) -> None:
        questions.append(dialog.type)
        dialog.accept()

    opened.on("dialog", leave)
    opened.reload()
    assert not questions
    opened.wait_for_selector(FORM)
    opened.get_by_label("API key", exact=True).fill("new-key")
    opened.reload()
    assert questions == ["beforeunload"]


def test_keyboard(opened: Page, used):
    opened.get_by_label("API key", exact=True).focus()
    opened.keyboard.type("typed-key")
    opened.keyboard.press("Tab")
    opened.keyboard.type("typed-model")
    opened.keyboard.press("Tab")
    expect(opened.get_by_role("button", name="Load available models")).to_be_focused()
    opened.keyboard.press("Tab")
    opened.keyboard.press("Enter")  # opens the section
    opened.keyboard.press("Tab")
    expect(opened.get_by_role("group", name="Recognition of images").get_by_label("Model")).to_be_focused()
    opened.keyboard.press("Enter")
    _status(opened, "Saved.")
    assert (used().llm_api_key, used().models["chat"].model) == ("typed-key", "typed-model")
    expect(opened.locator("#settings-status")).to_be_in_viewport()
    expect(opened.get_by_role("button", name="Save")).to_be_focused()
    expect(opened.locator("details").first).to_have_attribute("open", "")


@pytest.fixture
def refusals(monkeypatch) -> list[LLMError]:
    """The errors of the next checks of a key. Without one the key works."""
    errors: list[LLMError] = []

    def list_models(_endpoint):
        if errors:
            raise errors.pop()
        return ["model"]

    monkeypatch.setattr("jl_teacher.web.settings.list_models", list_models)
    return errors


def test_first_start_leads_to_a_key(without_key, refusals, page: Page, app_url, used):
    refusals.append(InvalidKeyError(Text("model.invalid_key", provider="Google Gemini")))
    page.goto(app_url)
    expect(page.get_by_role("link", name="Open Google AI Studio")).to_have_attribute("target", "_blank")
    key = page.get_by_label("API key", exact=True)
    check = page.get_by_role("button", name="Check and save")
    check.click()
    expect(key).to_have_accessible_description("No key is set. Paste the key here first.")
    key.fill("first-key")
    check.click()
    expect(key).to_have_accessible_description(re.compile("Google Gemini does not accept this key"))
    expect(key).to_be_focused()
    assert used().llm_api_key == ""
    check.click()
    expect(page.locator("#start-page")).to_be_visible()
    expect(page.locator("#setup-done")).to_have_text("The key works. Choose a function to start.")
    expect(page.locator("#setup-done")).to_be_focused()
    assert used().llm_api_key == "first-key"
    page.locator(".feature-item", has_text="Text Correction").click()
    expect(page.locator("#correction-start").get_by_role("button", name="Speak")).to_be_visible()
    page.go_back()
    expect(page.locator("#start-page")).to_be_visible()
    expect(page.locator("#setup-done")).to_be_empty()
    page.goto(app_url)
    expect(page.locator("#start-page")).to_be_visible()


def test_setup_leads_to_other_providers_and_back(without_key, page: Page, app_url):
    page.goto(app_url)
    page.get_by_role("link", name="Use another provider").click()
    page.wait_for_selector(FORM)
    page.get_by_role("link", name="Set up step by step").click()
    expect(page.get_by_role("button", name="Check and save")).to_be_visible()


def test_setup_with_damaged_settings_opens_the_settings(page: Page, app_url, settings):
    (settings.db_path.parent / "settings.json").write_text("{", encoding="utf-8")
    page.goto(f"{app_url}/#/setup")
    expect(page.get_by_role("button", name="Start with empty settings")).to_be_visible()


def test_setup_with_another_address_opens_the_settings(opened: Page, app_url):
    opened.get_by_label("Address", exact=True).fill("https://proxy.example.com/v1")
    _save(opened)
    opened.goto(f"{app_url}/#/setup")
    opened.wait_for_selector(FORM)
    assert opened.url.endswith("#/settings")


def test_error_without_a_key_leads_to_the_setup(without_key, page: Page, app_url, llm, monkeypatch):
    monkeypatch.setattr("tests.fakes.UNAVAILABLE_TEXT", NO_API_KEY)
    llm.fail = {"Lookup"}
    page.goto(f"{app_url}/#/dictionary")
    page.locator("#dictionary-start textarea").fill("to come")
    page.keyboard.press("Enter")
    alert = page.get_by_role("alert").filter(has_text=str(NO_API_KEY))
    alert.get_by_role("link", name="Set up step by step").click()
    expect(page.get_by_role("button", name="Check and save")).to_be_visible()


def test_toast_with_a_link_stays_until_it_is_closed(without_key, page: Page, app_url, llm, monkeypatch):
    monkeypatch.setattr("tests.fakes.UNAVAILABLE_TEXT", NO_API_KEY)
    llm.fail = {"ConversationTurn"}
    page.clock.install()
    page.goto(f"{app_url}/#/conversation")
    page.get_by_role("button", name="Type instead").click()
    toast = page.locator("#toast")
    for _ in range(2):
        page.locator("#conversation-text").fill("コーヒーをください。")
        page.locator("#conversation-send").click()
        expect(toast).to_contain_text(str(NO_API_KEY))
        page.clock.run_for(10_000)
        expect(toast).to_be_visible()
        toast.get_by_role("button", name="Close").click()
        expect(toast).to_be_hidden()
    page.locator("#conversation-send").click()
    toast.get_by_role("link", name="Set up step by step").click()
    expect(toast).to_be_hidden()
    expect(page.get_by_role("button", name="Check and save")).to_be_visible()


def test_hint_on_the_start_page_until_a_key_is_stored(without_key, refusals, page: Page, app_url):
    page.goto(app_url)
    page.locator(".sidebar .brand").click()
    hint = page.locator("#setup-hint")
    hint.get_by_role("link", name="Set up step by step").click()
    page.get_by_role("link", name="Use another provider").click()
    page.get_by_label("Provider").select_option("OpenAI")
    _save(page)
    page.locator(".sidebar .brand").click()
    hint.get_by_role("link", name="Settings").click()
    page.locator(FORM).get_by_role("link", name="Set up step by step").click()
    page.locator("#setup-area").get_by_label("API key", exact=True).fill("first-key")
    page.get_by_role("button", name="Check and save").click()
    expect(page.locator("#setup-done")).to_be_focused()
    expect(hint).to_be_hidden()


def test_start_page_is_available_without_a_key(without_key, page: Page, app_url):
    page.goto(app_url)
    expect(page.get_by_role("button", name="Check and save")).to_be_visible()
    page.locator(".sidebar .brand").click()
    expect(page.locator("#start-page")).to_be_visible()


def test_unusable_file(page: Page, app_url, settings):
    path = settings.db_path.parent / "settings.json"
    path.write_text("{", encoding="utf-8")
    page.goto(f"{app_url}/#/settings")
    expect(page.locator("#settings-area")).to_contain_text("are damaged. They are not used")
    page.get_by_role("button", name="Start with empty settings").click()
    expect(page.locator(FORM)).to_be_visible()
    assert not path.exists()


def test_phone_layout(page: Page, app_url):
    page.set_viewport_size({"width": 360, "height": 700})
    page.goto(app_url)
    page.locator("#drawer-toggle").click()
    page.get_by_role("link", name="Settings").click()
    page.wait_for_selector(FORM)
    expect(page.locator("body")).not_to_have_class("drawer-open")
    page.get_by_text("Advanced", exact=True).click()
    assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0
    page.get_by_role("button", name="Save").scroll_into_view_if_needed()
    expect(page.get_by_role("button", name="Save")).to_be_in_viewport()
    assert page.evaluate("window.jlTeacher.back()")
    expect(page.locator("#start-page")).to_be_visible()
