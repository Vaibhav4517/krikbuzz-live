"""Optional UI smoke test. Requires Playwright and Chromium."""
import os
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as directory, sync_playwright() as p:
    proc=subprocess.Popen([sys.executable,"-m","backend.server"],env=dict(os.environ,
        DATABASE=directory+"/match.sqlite",HOST="127.0.0.1",PORT="9123",MONGODB_URI="",
        GEMINI_API_KEY="",LLM_API_KEY="",REDIS_URL="",VAPID_PRIVATE_KEY=""))
    try:
        os.makedirs("data",exist_ok=True)
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        page=browser.new_page(viewport={"width":1280,"height":940})
        errors=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        time.sleep(1)
        page.goto("http://127.0.0.1:9123")
        page.set_default_timeout(5000)
        page.wait_for_selector(".live")
        page.screenshot(path="data/desktop.png")
        for w in [320,375,768,820]:
            page.set_viewport_size(dict(width=w,height=844))
            for view in ["card","overs","recap","feed"]:
                page.click("[data-tab="+view+"]")
                assert page.evaluate("document.body.scrollWidth<=innerWidth"),(w,view)
        assert "Bowler" in page.inner_text("#players")
        page.select_option("#filter","wicket")
        assert not page.locator("#timeline .delivery:not(:has(.dW))").count()
        page.select_option("#filter","all")
        page.set_viewport_size(dict(width=375,height=844))
        page.screenshot(path="data/phone.png")
        page.click("#account")
        page.click("#toggle")
        page.fill("[name=name]","Fan")
        page.fill("[name=email]","fan@example.org")
        page.fill("[name=password]","password01")
        page.click("#login button")
        page.wait_for_selector("#modal",state="hidden")
        page.click(".choices button")
        page.wait_for_selector(".picked")
        page.click("#ranking")
        page.wait_for_selector("#content h3")
        page.click("#close")
        page.fill("#message","Go India!")
        page.click("[aria-label=Send]")
        page.wait_for_selector("#chat article")
        page.click("[data-tab=ask]")
        page.click("#ask button")
        page.wait_for_function("document.querySelector('#answer').textContent.includes('Delivery')")
        page.evaluate("navigator.serviceWorker.ready")
        page.context.set_offline(True)
        page.reload()
        page.click("[data-tab=card]")
        assert "Extras" in page.inner_text("#card")
        assert "Bowler" in page.inner_text("#card")
        page.context.set_offline(False)
        page.wait_for_selector(".live")
        assert not errors,errors
        print("UI and offline smoke test passed")
        browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
