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
            page.locator("#knowledgeMode").select_option("singleton")
            page.locator("#policyExample").click()
            assert page.locator("#policyText").is_visible()
            assert page.locator("#staleInput").is_disabled()
            page.screenshot(path=str(out / "import_dialog.png"))
            original = page.locator("#policyText").input_value()
            bad = json.loads(original)
            bad["timed_generation"] = {}
            page.locator("#policyText").fill(json.dumps(bad))
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "/timed_generation (does not match|disagrees)/.test(document.querySelector('#importFeedback').textContent)",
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
            assert page.locator(f"#modelSelect option[value={first}]").count() == 1
            assert page.locator("#profile").input_value() == "kp_message"
            assert page.locator("#rootAtom").input_value() == "p23"
            assert len(page.locator("#groupSelect option").all()) == 15
            assert (
                page.get_by_role(
                    "button", name="Session 1: normal completion", exact=False
                ).count()
                == 1
            )
            page.locator("#engineSelect").select_option("sstiis")
            page.wait_for_function(
                "!document.querySelector('#runTop').disabled", timeout=10000
            )
            page.locator("#withinDepth").uncheck()
            page.locator("#bound").fill("2")
            page.locator("#runTop").click()
            page.wait_for_function(
                "document.querySelector('#runStatus').textContent.trim()==='UNSAT' && !document.querySelector('#runTop').disabled",
                timeout=30000,
            )
            page.screenshot(path=str(out / "protected_result.png"))
            # Clone the imported source, modify only the explicit intruder inventory.
            page.locator("[data-tab=protocol]").click()
            page.locator("#cloneProject").click()
            assert page.locator("#knowledgeMode").input_value() == "singleton"
            assert page.locator("#policyText").input_value() == original
            compromised = json.loads(original)
            compromised["initial"]["I"] = ["KAS"]
            page.locator("#projectNameInput").fill("WMF disclosed custom copy")
            page.locator("#policyText").fill(json.dumps(compromised))
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.querySelector('#modelSelect').value.startsWith('sstis_user_') && document.querySelector('#modelSelect').value!=="
                + json.dumps(first)
                + " && !document.querySelector('#runTop').disabled",
                timeout=20000,
            )
            page.locator("#withinDepth").uncheck()
            page.locator("#bound").fill("2")
            page.locator("#runTop").click()
            page.wait_for_function(
                "document.querySelector('#runStatus').textContent.trim()==='SAT' && !document.querySelector('#runTop').disabled",
                timeout=30000,
            )
            page.screenshot(path=str(out / "disclosed_result.png"))
            page.locator("#importBtn").click()
            page.locator("#knowledgeMode").select_option("joint")
            page.locator("#policyExample").click()
            page.locator("#sessionsInput").fill("2")
            joint = json.loads(original)
            joint["extra_generation"]["2:1"] = ["KAB#2"]
            joint["timed_generation"].update({"2:1": ["Ta#2"], "2:2": ["Ts#2"]})
            page.locator("#policyText").fill(json.dumps(joint))
            page.locator("#buildBtn").click()
            page.wait_for_function(
                "document.querySelector('#engineSelect option[value=sstiis]').disabled && !document.querySelector('#runTop').disabled",
                timeout=25000,
            )
            assert page.locator("#engineSelect").input_value() == "sstis"
            assert page.locator("#engineSelect option[value=tiis]").is_disabled()
            assert len(created) == 3
            page.screenshot(path=str(out / "joint_model.png"))
            browser.close()
            assert not errors, errors
        (out / "browser_report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "checks": [
                        "live HTTP API",
                        "finite mode UI",
                        "invalid timed generation rejected",
                        "singleton import",
                        "15 groups",
                        "no duplicate catalog entry",
                        "protected key UNSAT",
                        "clone preserves exact policy",
                        "disclosed key SAT",
                        "joint import excludes TIIS/SSTIIS",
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
