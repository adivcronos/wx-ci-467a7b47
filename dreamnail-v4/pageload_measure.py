#!/usr/bin/env python3
"""One headless-Chrome pass over image-heavy sites; appends one JSON line per
page to $DN_PAGELOAD_OUT. Run by the stress harness's `pageload` mode while
stealth is connected (see tools/dev/pageload.py).

Each site is visited twice in the same browser: the first visit teaches Chrome
which hosts speak QUIC (Alt-Svc), like a real everyday browser; the second
visit, with the HTTP cache off, is the one measured.

Usage: pageload_measure.py <mode-label>
"""

import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

SITES = [
    "https://www.youtube.com/",
    "https://www.google.com/search?q=puppies&udm=2",
    "https://unsplash.com/",
    "https://www.bbc.com/news",
    "https://www.cloudflare.com/",
    "https://www.reddit.com/r/pics/",
    "https://www.instagram.com/natgeo/",
    "https://www.wikipedia.org/",
]


def visit(page, cdp, url, measure):
    protos, imgs = {}, [0, 0]  # images done, image bytes

    def on_resp(ev):
        r = ev["response"]
        p = r.get("protocol", "?")
        protos[p] = protos.get(p, 0) + 1
        if ev.get("type") == "Image":
            imgs[0] += 1
            imgs[1] += int(r.get("encodedDataLength") or 0)

    cdp.on("Network.responseReceived", on_resp)
    t = time.time()
    err = ""
    try:
        page.goto(url, wait_until="load", timeout=45000)
        load = time.time() - t
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        idle = time.time() - t
    except Exception as e:  # noqa: BLE001
        load = idle = time.time() - t
        err = str(e).splitlines()[0][:120]
    cdp.remove_listener("Network.responseReceived", on_resp)
    if measure:
        return {"url": url, "load_ms": int(load * 1000), "idle_ms": int(idle * 1000),
                "images": imgs[0], "protos": protos, "err": err}
    return None


def main():
    mode = sys.argv[1]
    out = open(os.environ["DN_PAGELOAD_OUT"], "a")
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--no-sandbox", "--enable-quic"])
        ctx = b.new_context(locale="en-AU", viewport={"width": 1366, "height": 900})
        page = ctx.new_page()
        cdp = ctx.new_cdp_session(page)
        cdp.send("Network.enable")
        for url in SITES:
            visit(page, cdp, url, False)
        cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
        for url in SITES:
            r = visit(page, cdp, url, True)
            r["mode"] = mode
            out.write(json.dumps(r) + "\n")
            out.flush()
            print(mode, r["url"], r["load_ms"], r["idle_ms"], r["protos"], r["err"], flush=True)
        b.close()


if __name__ == "__main__":
    main()
