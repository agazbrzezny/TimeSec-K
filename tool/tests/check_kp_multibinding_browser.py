"""Multi-binding UI: Chromium with live local HTTP API and native solver."""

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
                viewport={"width": 1440, "height": 1250}, device_scale_factor=1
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

            def build(preset, previous=None):
                page.locator("[data-tab=model]").click()
                page.locator("#importBtn").click()
                page.locator("#knowledgeMode").select_option("active")
                page.locator(preset).click()
                policy = json.loads(page.locator("#policyText").input_value())
                page.locator("#buildBtn").click()
                page.wait_for_function(
                    "document.querySelector('#modelSelect').value.startsWith('sstis_user_') && document.querySelector('#modelSelect').value!=="
                    + json.dumps(previous)
                    + " && !document.querySelector('#runTop').disabled",
                    timeout=20000,
                )
                page.locator("#engineSelect").select_option("sstiis")
                page.wait_for_function(
                    "!document.querySelector('#runTop').disabled", timeout=10000
                )
                return page.locator("#modelSelect").input_value(), policy

            def run_property(name, expected, filename, depth):
                page.locator("[data-tab=model]").click()
                page.get_by_role("button", name=name, exact=False).first.click()
                page.locator("#withinDepth").uncheck()
                page.locator("#bound").fill(str(depth))
                page.locator("#bound").dispatch_event("change")
                page.wait_for_function(
                    "!document.querySelector('#runTop').disabled", timeout=15000
                )
                page.locator("#runTop").click()
                page.wait_for_function(
                    "document.querySelector('#runStatus').textContent.trim()==="
                    + json.dumps(expected)
                    + " && !document.querySelector('#runTop').disabled",
                    timeout=60000,
                )
                page.locator("#resultDetail").screenshot(path=str(out / filename))

            first, policy = build("#multiShapeExample")
            assert policy["receiver_bindings"] == {"2:2": "Nonce#2"} and policy[
                "binding_relays"
            ] == ["2:3"]
            page.locator("[data-tab=model]").click()
            assert (
                page.locator("#kpDetails")
                .get_by_text("Dynamic binding", exact=True)
                .is_visible()
            )
            assert (
                page.locator("#kpDetails")
                .get_by_text("<KB,Nonce#1>", exact=False)
                .is_visible()
            )
            page.locator("#automatonSelect").select_option("2")
            page.wait_for_function(
                "document.querySelector('#automatonGraph').textContent.includes('Bound delivered')"
            )
            page.locator("#fitBtn").click()
            page.locator("#automatonGraph").screenshot(
                path=str(out / "binding_graph.png")
            )
            page.locator("[data-tab=agents]").click()
            page.locator("#kpLocalStates details").first.locator("summary").click()
            assert (
                page.locator("#kpLocalStates")
                .get_by_text("Own accepted binding", exact=True)
                .first.is_visible()
            )
            page.locator("#kpLocalStates details").first.screenshot(
                path=str(out / "local_binding_states.png")
            )
            run_property(
                "Wrong-binding · step 4 completion", "SAT", "shape_completion.png", 26
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("Accepted bindings and substituted SEND audit", exact=True)
                .is_visible()
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("<KB,Nonce#1>", exact=True)
                .count()
                > 0
                and page.locator("#witnessTable")
                .get_by_text("<KA,Nonce#1>", exact=True)
                .count()
                > 0
            )
            page.locator("#witnessTable").screenshot(
                path=str(out / "binding_witness.png")
            )
            second, policy = build("#multiNonceExample", first)
            assert policy["receiver_checks"] == {"2:2": "session_nonce"}
            assert (
                page.get_by_role(
                    "button", name="Wrong-binding · step 4 completion", exact=False
                ).count()
                == 0
            )
            run_property(
                "S2 / step 2: wrong acceptance <KA,Nonce#1>",
                "UNSAT",
                "nonce_rejects.png",
                18,
            )
            third, policy = build("#multiTimedShapeExample", second)
            assert policy["receiver_deadlines"] == {"2:2": 5} and policy[
                "received_term_max_age"
            ] == {"2:2": 5}
            run_property(
                "Wrong-binding · step 4 completion", "SAT", "timed_completion.png", 26
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("Accepted bindings and substituted SEND audit", exact=True)
                .is_visible()
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("Local timing reports at witness endpoint", exact=True)
                .is_visible()
            )
            page.locator("[data-tab=protocol]").click()
            page.locator("#cloneProject").click()
            assert json.loads(page.locator("#policyText").input_value())[
                "binding_relays"
            ] == ["2:3"]
            page.locator("#importDialog [data-close]").first.click()
            assert len(created) == 3
            browser.close()
            assert not errors, errors
        (out / "browser_report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "checks": [
                        "live local HTTP API and SSTIIS",
                        "three multi-binding presets",
                        "explicit branch continuation in graph",
                        "own accepted binding column",
                        "wrong binding completion SAT",
                        "nonce check wrong acceptance UNSAT",
                        "timed binding completion with audit",
                        "clone preserves binding policy",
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
