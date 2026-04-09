import threading
import time
import requests
import pytest
from playwright.sync_api import sync_playwright, Page, ConsoleMessage
from werkzeug.serving import make_server


def purge_inbox(address, mailsac_api_key):
    url = f"https://mailsac.com/api/addresses/{address}/messages"
    resp = requests.delete(
        url,
        headers={
            "Content-Type": "application/json",
            "Mailsac-Key": mailsac_api_key,
        },
        timeout=10,
    )
    resp.raise_for_status()


def setup_environment(app):
    app.config["FORCE_EMAIL_SENDING"] = True
    purge_inbox(app.config["CONTACT_EMAIL"], app.config["MAILSAC_API_KEY"])


@pytest.fixture
def live_server(app):
    setup_environment(app)

    server = make_server("127.0.0.1", 0, app)
    port = server.socket.getsockname()[1]

    thread = threading.Thread(target=server.serve_forever)
    thread.daemon = True
    thread.start()

    yield f"http://127.0.0.1:{port}"

    server.shutdown()


@pytest.fixture(scope="session")
def playwright():
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def chromium(playwright):
    browser = playwright.chromium.launch(headless=True)
    yield browser
    browser.close()


@pytest.fixture
def page(chromium):
    page = chromium.new_page()
    yield page
    page.close()


@pytest.fixture()
def wait_for_email(app):
    def _wait(inbox: str, timeout=30, subject=None) -> list[dict]:
        url = f"https://mailsac.com/api/addresses/{inbox}/messages"
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            resp = requests.get(
                url,
                headers={
                    "Content-Type": "application/json",
                    "Mailsac-Key": app.config["MAILSAC_API_KEY"],
                },
                timeout=10,
            )
            resp.raise_for_status()
            messages = resp.json()
            if messages:
                if subject:
                    for email in messages:
                        valid_subject = email["subject"] == subject
                        valid_from = email["from"][0]["address"] == "contact@georgiarose.art"
                        if valid_subject and valid_from:
                            return email
                else:
                    return messages
            time.sleep(2)  # Polling interval

        raise TimeoutError(f"No email arrived in {inbox} within {timeout}s")

    return _wait


@pytest.fixture(autouse=True)
def fail_on_console_errors(page: Page):
    errors: list[str] = []

    def handle_console(msg: ConsoleMessage):
        if msg.type == "error":
            errors.append(msg.text)

    page.on("console", handle_console)
    yield
    assert not errors, f"Console errors detected:\n" + "\n".join(f"  - {e}" for e in errors)
