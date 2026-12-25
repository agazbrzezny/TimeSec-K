"""Optional Playwright test using a bridge to the actual local HTTP backend."""

import os
import sys, threading, urllib.request, urllib.error, re
from pathlib import Path
from http.server import ThreadingHTTPServer

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "tool"))
shots = root / "results" / "authentication_browser"
shots.mkdir(parents=True, exist_ok=True)
from app import Handler
from playwright.sync_api import sync_playwright

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def bridge(path, method, body):
            if not path.startswith("/"):
                raise ValueError("Expected local path")
            url = base + path
            headers = {"Content-Type": "application/json"} if method == "POST" else {}
            try:
                with urllib.request.urlopen(
                    urllib.request.Request(
                        url,
                        data=body.encode() if method == "POST" else None,
                        headers=headers,
                        method=method,
                    ),
                    timeout=100,
                ) as r:
                    return {
                        "status": r.status,
                        "body": r.read().decode(),
                        "type": r.headers.get("Content-Type"),
                    }
            except urllib.error.HTTPError as e:
                return {
                    "status": e.code,
                    "body": e.read().decode(),
                    "type": e.headers.get("Content-Type"),
                }

        page.expose_function("timesecBridge", bridge)
        html = (root / "tool/web/index.html").read_text()
        html = re.sub(r"<script[^>]+src=[^>]+></script>", "", html)
        html = re.sub(r'<link[^>]+href="/style.css"[^>]*>', "", html)
        page.set_content(html)
        page.add_style_tag(content=(root / "tool/web/style.css").read_text())
        page.evaluate(
            "() => {window.fetch=async (path,options={})=>{const r=await window.timesecBridge(String(path),options.method||'GET',options.body||'');return new Response(r.body,{status:r.status,headers:{'Content-Type':r.type}})};}"
        )
        for script in ("automata.js", "knowledge.js", "app.js"):
            page.add_script_tag(content=(root / "tool/web" / script).read_text())
        page.wait_for_function(
            "document.querySelector('#modelSelect option[value=sstis_full_core_age]') !== null && !document.getElementById('modelSelect').disabled"
        )
        page.select_option("#modelSelect", "sstis_full_core_age")
        page.wait_for_function(
            "!document.getElementById('modelSelect').disabled && !document.getElementById('corePanel').hidden"
        )
        assert page.locator("#authProperties button").count() == 10
        page.locator(
            "#authProperties button",
            has_text="A: Injective received-payload nonce agreement violation",
        ).click()
        page.wait_for_function(
            "document.getElementById('formulaPreview').textContent==='EF(bad_payload_injective_A)'"
        )
        assert page.locator("#withinDepth").is_checked()
        assert page.locator("#atomsPanel").is_hidden()
        assert page.locator("#compareMixedBtn").is_hidden()
        page.uncheck("#withinDepth")
        page.fill("#bound", "24")
        page.screenshot(path=str(shots / "model_preview.png"))
        page.locator("#runBtn").click()
        page.wait_for_function(
            "document.getElementById('runStatus').textContent.startsWith('SAT')",
            timeout=30000,
        )
        page.wait_for_selector(
            '#witnessTable h3:has-text("Running / Commit correspondence")'
        )
        assert page.locator("#witnessTable").inner_text().count("Commit #") == 2
        page.screenshot(path=str(shots / "results_preview.png"))
        assert not errors, errors
        print(
            "Browser PASS: actual HTTP bridge, property choice, exact cut, SAT, two Commit rows, no JS errors",
            flush=True,
        )
        browser.close()
finally:
    server.shutdown()
