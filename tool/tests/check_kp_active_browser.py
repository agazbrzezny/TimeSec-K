"""Chromium with live loopback HTTP bridge; no simulated solver responses."""

import os
import argparse, json, subprocess, sys, time, urllib.request, urllib.error, shutil, socket
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "sstis_library/user_projects"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    a = p.parse_args()
    out = Path(a.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log = (out / "server.log").open("w")
    server = subprocess.Popen(
        [sys.executable, str(ROOT / "app.py"), "--port", str(port)],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    created = []
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "/api/config", timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Actual local server unavailable")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(
                viewport={"width": 1440, "height": 1000}, device_scale_factor=1
            )
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def local_api(path, body):
                if not path.startswith("/api/"):
                    raise ValueError("Only actual local API calls supported")
                try:
                    q = urllib.request.Request(
                        url + path,
                        method="POST" if body is not None else "GET",
                        data=body.encode() if body is not None else None,
                        headers={"Content-Type": "application/json"},
                    )
                    res = urllib.request.urlopen(q, timeout=120)
                except urllib.error.HTTPError as e:
                    res = e
                status = res.status
                raw = res.read().decode("utf-8")
                res.close()
                if path == "/api/import" and status == 201:
                    created.append(json.loads(raw)["model"])
                return {"status": status, "body": raw}

            page.expose_function("localApi", local_api)
            html = (
                (ROOT / "web/index.html")
                .read_text()
                .replace(
                    '<link rel="stylesheet" href="/style.css">',
                    "<style>" + (ROOT / "web/style.css").read_text() + "</style>",
                )
                .replace('<script src="/app.js"></script>', "")
            )
            page.set_content(html, wait_until="domcontentloaded", timeout=15000)
            page.evaluate(
                """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body),text:async()=>r.body};};}"""
            )
            page.add_script_tag(content=(ROOT / "web/app.js").read_text())
            page.wait_for_function(
                "!document.querySelector('#runTop').disabled", timeout=15000
            )
            page.locator("#importBtn").click()
            page.locator("#knowledgeMode").select_option("active")
            page.locator("#policyExample").click()
            assert page.locator("#activePolicyHelp").is_visible()
            assert page.locator("#lifeInput").is_disabled()
            assert page.locator("#delayInput").is_disabled()
            page.screenshot(path=str(out / "import_dialog.png"))
            original = page.locator("#policyText").input_value()
            bad = json.loads(original)
            bad["delivery_choices"]["1:1"]["inject"].append("A")
            page.locator("#policyText").fill(json.dumps(bad))
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.querySelector('#importFeedback').textContent.includes('duplicate candidate')",
                timeout=20000,
            )
            assert not created
            page.locator("#policyText").fill(original)
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.querySelector('#modelSelect').value.startsWith('sstis_user_') && !document.querySelector('#runTop').disabled",
                timeout=20000,
            )
            first = page.locator("#modelSelect").input_value()
            assert page.locator("#profile").input_value() == "kp_message"
            assert (
                page.locator("#automatonGraph svg")
                .get_attribute("aria-label")
                .startswith("Active delivery automaton")
            )
            page.locator("#automatonGraph").scroll_into_view_if_needed()
            page.locator("#automatonGraph").screenshot(
                path=str(out / "active_graph.png")
            )
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=str(out / "active_model.png"))
            page.locator("#engineSelect").select_option("sstiis")
            page.wait_for_function(
                "!document.querySelector('#runTop').disabled", timeout=10000
            )

            def run_property(name, bound, expected, filename):
                page.get_by_role("button", name=name, exact=False).click()
                page.locator("#withinDepth").uncheck()
                page.locator("#bound").fill(str(bound))
                page.locator("#runTop").click()
                page.wait_for_function(
                    "document.querySelector('#runStatus').textContent.trim()==="
                    + json.dumps(expected)
                    + " && !document.querySelector('#runTop').disabled",
                    timeout=30000,
                )
                page.screenshot(path=str(out / filename), full_page=True)

            run_property("I sends <KI,Nonce#1>", 4, "UNSAT", "protected_result.png")
            page.locator("[data-tab=model]").click()
            run_property("suppressed", 4, "SAT", "drop_result.png")
            page.locator("[data-tab=protocol]").click()
            page.locator("#cloneProject").click()
            assert page.locator("#knowledgeMode").input_value() == "active"
            assert page.locator("#policyText").input_value() == original
            compromised = json.loads(original)
            compromised["initial"]["I"].append("KB-")
            page.locator("#projectNameInput").fill(
                "Active delivery · disclosed private key"
            )
            page.locator("#policyText").fill(json.dumps(compromised))
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.querySelector('#modelSelect').value.startsWith('sstis_user_') && document.querySelector('#modelSelect').value!=="
                + json.dumps(first)
                + " && !document.querySelector('#runTop').disabled",
                timeout=20000,
            )
            run_property("I sends <KI,Nonce#1>", 4, "SAT", "disclosed_result.png")
            assert len(created) == 2
            browser.close()
            assert not errors, errors
        (out / "browser_report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "checks": [
                        "live HTTP API",
                        "active mode UI and example",
                        "invalid duplicate candidate rejected",
                        "reference plus branch graph",
                        "protected new ciphertext UNSAT",
                        "suppression SAT",
                        "clone preserves exact policy",
                        "disclosed key new ciphertext SAT",
                    ],
                    "created_projects_removed": True,
                    "browser_errors": errors,
                    "note": "Chromium via real HTTP bridge on Linux; not macOS/Safari.",
                },
                indent=2,
            )
            + "\n"
        )
        print("Browser checks passed")
    finally:
        server.terminate()
        try:
            server.wait(5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()
        for k in created:
            shutil.rmtree(PROJECTS / k, ignore_errors=True)


if __name__ == "__main__":
    main()
