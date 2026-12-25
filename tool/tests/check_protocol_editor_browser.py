"""Chromium smoke test of actual Workbench HTTP, including import and DBM.

If the browser sandbox cannot reach loopback, use the same local HTTP bridge
as previous Workbench tests; the bridge does not fabricate responses.
"""

import os
import argparse, hashlib, json, subprocess, sys, time, urllib.request, urllib.error, shutil, socket
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "sstis_library/user_projects"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True)
    p.add_argument("--bridge", action="store_true")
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
    errors = []
    results = {}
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
                viewport={"width": 1500, "height": 1150},
                device_scale_factor=1,
                accept_downloads=True,
            )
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
                    res = urllib.request.urlopen(q, timeout=60)
                except urllib.error.HTTPError as e:
                    res = e
                status = res.status
                raw = res.read().decode()
                res.close()
                if path == "/api/import" and status == 201:
                    created.append(json.loads(raw)["model"])
                if path == "/api/dbm":
                    results[str(len(results) + 1)] = dict(
                        request=json.loads(body),
                        response=json.loads(raw),
                        http_status=status,
                    )
                return {"status": status, "body": raw}

            if a.bridge:
                page.expose_function("localApi", local_api)
                html = (
                    (ROOT / "web/index.html")
                    .read_text()
                    .replace(
                        '<link rel="stylesheet" href="/style.css">',
                        "<style>" + (ROOT / "web/style.css").read_text() + "</style>",
                    )
                )
                for name in (
                    "formula_builder",
                    "dbm",
                    "app",
                    "automata",
                    "knowledge",
                    "protocol_editor",
                ):
                    html = html.replace(f'<script src="/{name}.js"></script>', "")
                page.set_content(html, wait_until="domcontentloaded", timeout=15000)
                page.evaluate(
                    """() => {window.fetch=async (path,options={})=>{const r=await window.localApi(path,options.body??null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body),text:async()=>r.body};};}"""
                )
                for name in ("formula_builder", "dbm", "app", "protocol_editor"):
                    page.add_script_tag(
                        content=(ROOT / "web" / f"{name}.js").read_text()
                    )
            else:

                def capture(r):
                    if r.url.endswith("/api/import") and r.status == 201:
                        created.append(r.json()["model"])
                    if r.url.endswith("/api/dbm"):
                        results[str(len(results) + 1)] = dict(
                            request=r.request.post_data_json,
                            response=r.json(),
                            http_status=r.status,
                        )

                page.on("response", capture)
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_function(
                "!document.getElementById('importBtn').disabled", timeout=15000
            )
            checks = []

            def passed(name):
                checks.append(name)
                print("PASS " + name, flush=True)

            def preset():
                page.locator("#importBtn").click()
                page.locator("#knowledgeMode").select_option("active")
                page.locator("#threeTimedShapeExample").click()

            def designer():
                page.locator("#visualEditorBtn").click()
                assert page.locator("#visualEditorDialog").is_visible()

            def apply():
                page.locator("#veApply").click()
                assert page.locator("#visualEditorDialog").is_hidden(), page.locator(
                    "#veError"
                ).inner_text()

            def build():
                # Wait for a model other than the one selected before the click;
                # otherwise a second build can return the previous identifier.
                previous = page.locator("#modelSelect").input_value()
                page.locator("#buildBtn").click()
                page.wait_for_function(
                    "previous => { const v = document.getElementById('modelSelect').value; return v.startsWith('sstis_user_') && v !== previous && !document.getElementById('importBtn').disabled && !document.getElementById('importDialog').open; }",
                    arg=previous,
                    timeout=30000,
                )
                return page.locator("#modelSelect").input_value()

            def dbm(formula, expected):
                page.locator("[data-tab=dbm]").click()
                page.locator("#dbmDepthMode").select_option("all")
                page.locator("#dbmFormula").fill(formula)
                page.locator("#dbmRun").click()
                page.wait_for_function(
                    "!document.getElementById('dbmRun').disabled && document.getElementById('dbmFeedback').textContent.includes('complete')",
                    timeout=60000,
                )
                assert page.locator("#dbmStatus").inner_text() == expected

            def hashcheck(model, ref):
                actual = (PROJECTS / model / "model.nta").read_bytes()
                expected = (
                    ROOT.parent
                    / "evidence/kp_live_clocks_2026-12-05"
                    / ref
                    / "model.nta"
                ).read_bytes()
                assert actual == expected
                return hashlib.sha256(actual).hexdigest()

            preset()
            ab = page.locator("#abText").input_value()
            raw = page.locator("#policyText").input_value()
            designer()
            assert page.locator(".ve-message").count() == 4
            assert page.locator(".ve-slot").count() == 1
            page.locator("#visualEditorDialog").screenshot(
                path=str(out / "designer_messages.png")
            )
            apply()
            assert (
                page.locator("#abText").input_value() == ab
                and page.locator("#policyText").input_value() == raw
            )
            passed("no-op preserves source and policy bytes")
            designer()
            page.locator("#veSequence summary").click()
            page.wait_for_function(
                "document.querySelectorAll('[data-sequence-edge]').length === 4"
            )
            page.locator("#veSequenceGraph").screenshot(
                path=str(out / "designer_sequence.png")
            )
            page.locator("#veCancel").click()
            passed("reference sequence diagram has four message arrows")
            designer()
            page.locator(".ve-slot select").select_option("session_nonce")
            page.locator("#veCancel").click()
            assert page.locator("#policyText").input_value() == raw
            passed("cancel leaves original unchanged")
            designer()
            page.locator(".ve-message").last.get_by_role(
                "button", name="Remove"
            ).click()
            page.locator(".ve-message").last.get_by_role(
                "button", name="Remove"
            ).click()
            page.locator("#veApply").click()
            assert page.locator("#visualEditorDialog").is_visible()
            assert "outside the schedule" in page.locator("#veError").inner_text()
            page.locator("#veCancel").click()
            passed("out-of-range binding relay rejected")
            designer()
            page.locator("#vePreview summary").click()
            page.wait_for_function(
                "document.getElementById('veJSONPreview').textContent.length > 10"
            )
            assert page.locator("#veJSONPreview").inner_text() == raw
            page.locator("#veCancel").click()
            passed("preview does not modify source")
            shape = build()
            sha_shape = hashcheck(shape, "large_shape")
            passed("shape model byte-identical to reference")
            dbm("EF(E[A,B](p76) & ~C[A,B](p76))", "SAT")
            assert page.locator(".dbm-world").count() == 3
            assert (
                page.locator("#dbmMetrics").get_by_text("162", exact=True).is_visible()
            )
            passed("shape common-knowledge experiment SAT")
            preset()
            designer()
            page.locator(".ve-slot select").select_option("session_nonce")
            page.locator(".ve-slot").scroll_into_view_if_needed()
            page.locator(".ve-slot").screenshot(path=str(out / "designer_receiver.png"))
            apply()
            expected = json.loads(raw)
            expected["receiver_checks"]["3:2"] = "session_nonce"
            assert json.loads(page.locator("#policyText").input_value()) == expected
            passed("visual rule edit changes only selected policy field")
            nonce = build()
            sha_nonce = hashcheck(nonce, "large_nonce")
            passed("protected model byte-identical to reference")
            dbm("EF(p36)", "UNSAT")
            dbm("EF(p37)", "SAT")
            dbm("EF(p26)", "SAT")
            passed("protected replay rejection and normal completion reachable")
            page.locator("#importBtn").click()
            page.locator("#knowledgeMode").select_option("active")
            page.locator("#projectNameInput").fill(
                "Visual editor custom two-step protocol"
            )
            page.locator("#sessionsInput").fill("1")
            page.locator("#boundInput").fill("10")
            designer()
            page.locator(".ve-message [data-role=message]").fill("{Nonce}KB")
            page.locator("#veAddMessage").click()
            last = page.locator(".ve-message").last
            last.locator("[data-role=sender]").fill("B")
            last.locator("[data-role=receiver]").fill("A")
            last.locator("[data-role=message]").fill("{Nonce}KA")
            page.locator("#veVars").fill("Nonce")
            base = page.locator("#vePolicy details").nth(0)
            base.get_by_label("Public atomic terms").fill("A; B; I; KA; KB")
            base.get_by_label("Target atomic term").fill("Nonce#1")
            maps = base.locator(".ve-map")
            inv = maps.nth(0)
            for k, v in [("KA", "KA-"), ("KA-", "KA"), ("KB", "KB-"), ("KB-", "KB")]:
                inv.get_by_role("button", name="Add row").click()
                r = inv.locator(".ve-map-row").last
                r.locator("input").nth(0).fill(k)
                r.locator("input").nth(1).fill(v)
            init = maps.nth(1).locator(".ve-map-row")
            init.nth(0).locator("input").nth(1).fill("KA-")
            init.nth(1).locator("input").nth(1).fill("KB-")
            page.locator("#vePolicy details").nth(1).locator("summary").click()
            gen = page.locator("#vePolicy details").nth(1).locator(".ve-map").nth(0)
            gen.get_by_role("button", name="Add row").click()
            r = gen.locator(".ve-map-row").last
            r.locator("input").nth(0).fill("1:1")
            r.locator("input").nth(1).fill("Nonce#1")
            page.get_by_role("button", name="Add delivery slot").click()
            slot = page.locator(".ve-slot")
            slot.get_by_label("Session:step").fill("1:2")
            slot.get_by_label("Allow suppression").check()
            slot.get_by_label("Injected terms").fill("<KA,Nonce#1>\nA")
            slot.get_by_label("Receiver check").select_option("session_nonce")
            apply()
            custom = build()
            passed("custom protocol built from empty visual draft")
            meta = json.loads(
                (PROJECTS / custom / "observer_metadata.json").read_text()
            )
            assert len(meta["active_delivery"]["decisions"]) >= 2
            assert (
                json.loads((PROJECTS / custom / "local_audit.json").read_text())[
                    "status"
                ]
                == "validated"
            )
            assert not errors, errors
            passed("custom model independently audited")
            page.locator("#importBtn").click()
            page.locator("#knowledgeMode").select_option("active")
            page.locator("#policyText").fill('{"agents":[],"agents":[]}')
            page.locator("#visualEditorBtn").click()
            assert page.locator("#visualEditorDialog").is_hidden()
            assert (
                "Duplicate JSON member" in page.locator("#importFeedback").inner_text()
            )
            passed("duplicate JSON rejected without opening designer")
            browser.close()
        (out / "browser_report.json").write_text(
            json.dumps(
                {
                    "status": "passed",
                    "mode": (
                        "Chromium via real HTTP bridge"
                        if a.bridge
                        else "Chromium direct loopback HTTP"
                    ),
                    "checks": checks,
                    "browser_errors": errors,
                    "model_sha256": {"shape": sha_shape, "nonce": sha_nonce},
                    "projects_removed": True,
                },
                indent=2,
            )
            + "\n"
        )
        (out / "browser_results.json").write_text(json.dumps(results, indent=2) + "\n")
        print("Browser checks passed", flush=True)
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
