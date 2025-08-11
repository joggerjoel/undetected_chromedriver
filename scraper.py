import asyncio

import requests
from rebrowser_playwright.async_api import Playwright, async_playwright

# Use static proxy for better performance
PROXY_HOST = ""
PROXY_PORT = ""
PROXY_USER = ""
PROXY_PASS = ""

CHROME_ARGS = [
    "--no-sandbox",
    "--no-first-run",
    "--disable-webrtc",
    "--disable-setuid-sandbox",
    "--disable-features=WebRtcHideLocalIpsWithMdns",
    "--disable-blink-features=AutomationControlled",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
]

IGNORE_ARGS = ["--enable-automation"]


def get_location(proxy):
    url = "https://ipinfo.io/json"
    response = requests.get(url, proxies=proxy)
    json_data = response.json()
    lat_long = json_data["loc"]
    latitude, longitude = lat_long.split(",")
    timezone = json_data["timezone"]
    return {
        "timezone": timezone,
        "geolocation": {"latitude": float(latitude), "longitude": float(longitude)},
    }


def get_proxy_and_location():
    full_proxy = f"http://{PROXY_USER}:{PROXY_PASS}@{PROXY_HOST}:{PROXY_PORT}"
    full_proxy = {"http": full_proxy, "https": full_proxy}
    geolocation = get_location(full_proxy)
    return {
        "proxy": {
            "server": f"http://{PROXY_HOST}:{PROXY_PORT}",
            "username": PROXY_USER,
            "password": PROXY_PASS,
        },
        **geolocation,
    }


async def bypass_webrtc(context):
    await context.add_init_script(
        """
        Object.defineProperty(window, 'RTCPeerConnection', { value: undefined });
        Object.defineProperty(window, 'webkitRTCPeerConnection', { value: undefined });
        """
    )


async def run(playwright: Playwright) -> None:
    # Extracting the proxy with it's location
    proxy_with_location = get_proxy_and_location()

    browser = await playwright.chromium.launch(
        headless=False,
        args=CHROME_ARGS,
        ignore_default_args=IGNORE_ARGS,
        proxy=proxy_with_location["proxy"]
    )

    context = await browser.new_context(
        locale="en-US",
        permissions=["geolocation"],
        timezone_id=proxy_with_location["timezone"],
        geolocation=proxy_with_location["geolocation"],
    )
    await bypass_webrtc(context)

    page = await context.new_page()
    await page.goto("https://iphey.com/")
    await asyncio.sleep(25)
    await page.screenshot(path="screenshot.png")

    await context.close()
    await browser.close()


async def main() -> None:
    async with async_playwright() as playwright:
        await run(playwright)


asyncio.run(main())
