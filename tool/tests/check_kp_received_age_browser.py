"""Actual-payload age UI: Chromium with live local HTTP API and native solver."""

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

            first, policy = build("#ageOnlyExample")
            assert (
                policy["received_term_max_age"] == {"1:2": 3}
                and "receiver_deadlines" not in policy
            )
            page.locator("[data-tab=model]").click()
            assert (
                page.locator("#kpDetails")
                .get_by_text("Actual-payload age limits", exact=True)
                .is_visible()
            )
            assert (
                page.locator("#automatonGraph")
                .get_by_text("Payload age rejection", exact=True)
                .count()
                == 2
            )
            run_property(
                "S1 / step 2: payload age rejection <KA,Nonce#1>",
                "SAT",
                "age_only_result.png",
                10,
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("Exact-rational actual-payload age audit", exact=True)
                .is_visible()
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("REJECT · age", exact=True)
                .is_visible()
            )
            second, policy = build("#shapeAgeExample", first)
            assert (
                policy["receiver_checks"] == {"2:2": "ciphertext_shape"}
                and policy["received_term_max_age"] == {"2:2": 5}
                and policy["receiver_deadlines"] == {"2:2": 5}
            )
            # Select session 2 (session 1 has no active delivery branch).
            page.locator("#automatonSelect").select_option("2")
            page.locator("#fitBtn").click()
            assert (
                page.locator("#automatonGraph")
                .get_by_text("Payload age rejection", exact=True)
                .count()
                == 3
            )
            svg = page.locator("#automatonGraph svg").evaluate("(g) => g.outerHTML")
            diagram = browser.new_page(viewport={"width": 1440, "height": 1400})
            diagram.set_content(
                '<body style="margin:12px;background:#fff">' + svg + "</body>"
            )
            diagram.locator("svg").evaluate(
                '(g) => {const v=g.viewBox.baseVal;g.setAttribute("width",v.width);g.setAttribute("height",v.height)}'
            )
            diagram.locator("svg").screenshot(path=str(out / "age_graph.png"))
            diagram.close()
            run_property(
                "S2 / step 2: wrong acceptance <KA,Nonce#1>",
                "SAT",
                "fresh_replay.png",
                18,
            )
            run_property(
                "S2 / step 2: payload age rejection <KA,Nonce#1>",
                "SAT",
                "expired_replay.png",
                18,
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("Exact-rational actual-payload age audit", exact=True)
                .is_visible()
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("Nonce#1", exact=True)
                .first.is_visible()
            )
            assert (
                page.locator("#witnessTable")
                .get_by_text("REJECT · age", exact=True)
                .last.is_visible()
            )
            page.locator("#witnessTable").screenshot(path=str(out / "age_witness.png"))
            third, policy = build("#nonceAgeExample", second)
            assert policy["receiver_checks"] == {"2:2": "session_nonce"} and policy[
                "received_term_max_age"
            ] == {"2:2": 5}
            run_property(
                "S2 / step 2: wrong acceptance <KA,Nonce#1>",
                "UNSAT",
                "nonce_replay.png",
                18,
            )
            page.locator("[data-tab=protocol]").click()
            page.locator("#cloneProject").click()
            assert json.loads(page.locator("#policyText").input_value())[
                "received_term_max_age"
            ] == {"2:2": 5}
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
                        "three actual-payload age presets",
                        "age graph and rational generation-time audit",
                        "fresh replay SAT",
                        "expired replay rejection SAT",
                        "nonce-bound replay acceptance UNSAT",
                        "clone preserves actual age policy",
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
